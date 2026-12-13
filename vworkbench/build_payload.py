"""Build the locked part of a vWorkbench payload; never seal an incomplete build."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distributions
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from urllib.parse import quote

from . import deploy_lock
from .bundle import regular, relative, tar_members
from .files import ROOT, sha, write_json
from .target import BUILD_PATH, local_build_state, make_spec, rpm_rows
from .timing import timed

ARTIFACTS = ('aws', 'delta', 'hugo', 'shfmt', 'texidote', 'fnm', 'pandoc', 'mcfly',
             'fabric', 'cloudflare-speed-cli')
PROFILES = {'asciinema': 'asciinema', 'epy-reader': 'epy',
            'ocr': 'imageocr', 'shell-gpt': 'sgpt', 'vim-vint': 'vint', 'yt-dlp': 'yt-dlp'}
LAUNCHER = '''import site
import sys
from importlib.metadata import distribution
from pathlib import Path

root = Path(__file__).resolve().parents[1]
profile, command = sys.argv[1:3]
site.addsitedir(str(root / 'python-tools' / profile))
sys.argv = [command, *sys.argv[3:]]
if profile == 'ocr':
    sys.path.insert(0, str(root / 'libexec'))
    from imageocr import main
    sys.exit(main())
else:
    entry = next(e for e in distribution(profile).entry_points
                 if e.group == 'console_scripts' and e.name == command)
    sys.exit(entry.load()())
'''


class PortableTar(tarfile.TarFile):
    def gettarinfo(self, *args, **kwargs):
        # Files installed from the same wheel cache can share an inode. The
        # deployment reader accepts file content and symlinks, not hardlinks.
        self.inodes.clear()
        entry = super().gettarinfo(*args, **kwargs)
        entry.uid = entry.gid = entry.mtime = 0
        entry.uname = entry.gname = ''
        entry.mode = 0o755 if entry.isdir() or entry.mode & 0o111 else 0o644
        return entry


def offline_prefix():
    # A Docker container started with --network none is already isolated.
    # Docker's default seccomp profile blocks nested user/network namespaces.
    if (Path('/.dockerenv').is_file() and
            {device.name for device in Path('/sys/class/net').iterdir()} == {'lo'}):
        return []
    return ['unshare', '--user', '--map-current-user', '--net', '--']


def invoke(*command, cwd=None, env=None, timeout=180, stdin=None, errors=None):
    # Unless the smoke fixture provides input, don't let tools read from the
    # caller's terminal or consume commands from a piped deployment script.
    source = subprocess.DEVNULL if stdin is None else None
    return subprocess.run(command, cwd=cwd, env=env, timeout=timeout, check=True, stdin=source, input=stdin,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors=errors).stdout


def executable(path, contents):
    if os.path.lexists(path):
        raise ValueError(f'refusing to replace staged launcher: {path}')
    path.write_text(contents)
    path.chmod(0o755)


def write_vim_launcher(path):
    # Vim plugins such as vim-autotag import Python modules from the sealed tree.
    executable(path, '#!/bin/sh\nset -eu\n'
               'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\n'
               'export VIMRUNTIME="$root/libexec/vim/runtime"\n'
               'export PYTHONDONTWRITEBYTECODE=1\n'
               'exec "$root/libexec/vim/vim" "$@"\n')


def extract_tar(path, dest, *, preserve_mtime=False):
    """Extract verified upstream data without following tar member symlinks."""
    dest.mkdir(parents=True)
    with tarfile.open(path) as archive:
        members = tar_members(archive)
        for name, member in members.items():
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if member.isdir():
                target.mkdir(exist_ok=True)
            elif member.isfile():
                with archive.extractfile(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)
        for name, member in members.items():
            if member.issym():
                (dest / name).symlink_to(member.linkname)
        for name, member in members.items():
            if member.issym() and not (dest / name).resolve().is_relative_to(dest.resolve()):
                raise ValueError(f'archive link escapes its root: {name}')
        if preserve_mtime:
            for name, member in members.items():
                os.utime(dest / name, (member.mtime, member.mtime), follow_symlinks=False)


def wheel_version(value):
    if re.fullmatch(r'\d+(?:\.\d+)+', value):
        return '.'.join(str(int(segment)) for segment in value.split('.'))
    return value


def git_path(name, entry):
    target = entry['destination']
    if '/vim/pack/' in target:
        return 'vim/pack/' + target.split('/vim/pack/', 1)[1]
    if target.startswith('~/.oh-my-zsh'):
        return target.removeprefix('~/.')
    if name == 'vim-tmux-navigator':
        return 'tmux/vim-tmux-navigator'
    return f'source/{name}'


class Build:
    def __init__(self, bundle, base, result, *, data=None):
        self.data = deploy_lock.read_lock() if data is None else data
        self.policy = self.data['full_policy']
        self.spec = make_spec(self.data, base, result)
        self.spec['components'] = {}
        self.bundle = bundle.resolve()
        self.bundle.mkdir(parents=True, exist_ok=True)
        if any(os.path.lexists(self.bundle / name) for name in (
                'deployment.json', 'deployment.partial.json', 'payload.tar', 'payload.partial.tar',
                'sbom.cdx.json', 'sbom.partial.cdx.json', 'build-report.json')):
            raise ValueError('refusing to replace an existing release or partial build')
        self.work = self.bundle / '.build-work'
        self.work.mkdir(exist_ok=True)
        if self.work.is_symlink():
            raise ValueError('symlinked build work directory')
        self.home = self.work / 'build-home'
        # Never accept a pre-existing interpreter or tools from a prior HOME.
        self.home.mkdir(mode=0o700)
        self.stage = self.bundle / 'staged'
        self.stage.mkdir(mode=0o700)
        for name in ('bin', 'libexec'):
            (self.stage / name).mkdir()
        self.components = []
        self.dependencies = []
        self.failures = {}
        self.smoke_passes = []
        self.timings = {}
        self.env = {'PATH': BUILD_PATH, 'LC_ALL': 'C.UTF-8', 'HOME': str(self.home),
                    'GIT_TERMINAL_PROMPT': '0', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_NO_REPLACE_OBJECTS': '1',
                    'UV_CACHE_DIR': str(self.work / 'uv-cache')}

    def receipt(self, name, path, version=None, commit=None, **evidence):
        record = {'path': path, 'commit': commit} if commit else {'path': path, 'version': version}
        self.spec['components'][name] = record
        self.components.append({'name': name, 'version': commit or version, 'type': 'application',
                                'bom-ref': name, 'properties': [
                                    {'name': 'vworkbench:path', 'value': path},
                                    *({'name': f'vworkbench:{key}', 'value': str(value)}
                                      for key, value in evidence.items())]})

    def attempt(self, name, action):
        try:
            with timed(name, self.timings):
                action()
            print(f'Built {name}', flush=True)
        except (OSError, ValueError, RuntimeError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
            self.failures[name] = str(exc)
            log = getattr(exc, 'stdout', None)
            if log:
                (self.work / (name.replace('/', '-') + '.log')).write_text(log.decode(errors='replace') if isinstance(log, bytes) else log)
            print(f'Blocked {name}: {exc}', file=sys.stderr, flush=True)

    def prepare_python(self):
        version = self.data['versions']['cpython']
        interpreter = f'bin/python{version.rsplit(".", 1)[0]}.real'
        prefix = self.home / '.local/share/vworkbench/cpython' / version
        with timed('cpython/compile-and-install', self.timings):
            invoke(str(ROOT / 'bin/compile-python-almalinux.sh'), env=self.env, timeout=900)
        shutil.copytree(prefix, self.stage / 'runtime/cpython', symlinks=True)
        self.python = str(self.stage / 'runtime/cpython' / interpreter)
        actual = invoke(self.python, '-IB', '-c', 'import platform; print(platform.python_version())').strip()
        if actual != version:
            raise ValueError(f'wrong staged CPython: {actual}')
        self.python_path = 'runtime/cpython/' + interpreter
        self.receipt('cpython', self.python_path, version,
                     source=self.data['artifacts']['cpython']['sha256'])
        (self.stage / 'libexec/run-python-tool.py').write_text(LAUNCHER)
        shutil.copyfile(ROOT / 'bin/imageocr.py', self.stage / 'libexec/imageocr.py')
        with timed('uv/install', self.timings):
            invoke(str(ROOT / 'bin/install-uv.sh'), env=self.env)
        self.uv = str(self.home / '.local/share/vworkbench/uv' / self.data['versions']['uv'] / 'uv')

    def python_profile(self, profile, command):
        abi = self.data['python'][profile]['abi']
        path = f'python-tools/{profile}'
        target = self.stage / path
        requirements = self.work / f'{profile}.requirements.txt'
        requirements.write_text(invoke(sys.executable, str(ROOT / 'bin/deploy-lock.py'),
                                       'python-requirements', profile))
        interpreter = self.python
        if invoke(interpreter, '-IB', '-c', 'import sys; print(sys.implementation.cache_tag)').strip() != abi:
            raise ValueError(f'wheel profile {profile} needs {abi}')
        target.mkdir(parents=True)
        invoke(self.uv, '--no-config', 'pip', 'install', '--no-python-downloads', '--no-deps',
               '--only-binary', ':all:', '--require-hashes', '--target', str(target),
               '--python', interpreter,
               '-r', str(requirements), timeout=300, env=self.env)
        # uv's generated console scripts contain the builder's interpreter path.
        # The release supplies its own position-independent launchers instead.
        shutil.rmtree(target / 'bin', ignore_errors=True)
        wheels = list(distributions(path=[str(target)]))
        installed = {re.sub(r'[-_.]+', '-', d.metadata['Name']).lower(): d.version for d in wheels}
        expected = dict(re.findall(r'^([a-z0-9_.-]+)==([^ \n]+)', requirements.read_text(), re.M))
        expected = {re.sub(r'[-_.]+', '-', key).lower(): value for key, value in expected.items()}
        if {k: wheel_version(v) for k, v in installed.items()} != {k: wheel_version(v) for k, v in expected.items()}:
            raise ValueError(f'installed wheel metadata disagrees with profile {profile}')
        version = expected['pytesseract' if profile == 'ocr' else profile]
        if profile != 'ocr' and not any(e.group == 'console_scripts' and e.name == command
                                       for d in wheels if re.sub(r'[-_.]+', '-', d.metadata['Name']).lower() == profile
                                       for e in d.entry_points):
            raise ValueError(f'no installed entry point for {command}')
        executable(self.stage / 'bin' / command,
                   '#!/bin/sh\nset -eu\n'
                   'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\n'
                   f'exec "$root/{self.python_path}" -IB "$root/libexec/run-python-tool.py" '
                   f'{shlex.quote(profile)} {shlex.quote(command)} "$@"\n')
        self.receipt(profile, f'bin/{command}', version, profile=profile)
        for name, version in sorted(installed.items()):
            self.components.append({'name': name, 'version': version, 'type': 'library',
                                    'purl': f'pkg:pypi/{quote(name)}@{quote(version)}',
                                    'bom-ref': f'{profile}/{name}',
                                    'properties': [{'name': 'vworkbench:path', 'value': path}]})

    def artifact_source(self, name):
        source = self.work / f'{name}.download'
        art = self.data['artifacts'][name]
        if (art['version'] != deploy_lock.pinned_version(self.data, name)
                or not re.fullmatch(r'[0-9a-f]{64}', art['sha256']) or not art['url'].startswith('https://')):
            raise ValueError(f'invalid locked artifact: {name}')
        cached = self.work / 'download-cache' / name
        if cached.is_file() and not cached.is_symlink() and sha(cached) == art['sha256']:
            source = cached
        else:
            invoke(sys.executable, str(ROOT / 'bin/deploy-lock.py'), 'fetch-artifact', name, str(source),
                   env=self.env, timeout=360)
        return source, art

    def artifact(self, name):
        source, art = self.artifact_source(name)
        if name == 'texidote':
            path = 'libexec/textidote.jar'
            shutil.copyfile(source, self.stage / path)
        elif name == 'shfmt':
            path = 'bin/shfmt'
            shutil.copyfile(source, self.stage / path)
            (self.stage / path).chmod(0o755)
        elif name == 'aws':
            unpack = self.work / 'aws-extracted'
            invoke('unzip', '-q', str(source), '-d', str(unpack), timeout=240)
            shutil.copytree(unpack / 'aws/dist', self.stage / 'libexec/aws', symlinks=True)
            path = 'bin/aws'
            (self.stage / path).symlink_to('../libexec/aws/aws')
        elif art.get('format') == 'zip':
            path = f'bin/{name}'
            with zipfile.ZipFile(source) as archive:
                entry, = [i for i in archive.infolist() if not i.is_dir() and Path(i.filename).name == name]
                with archive.open(entry) as src, (self.stage / path).open('xb') as dest:
                    shutil.copyfileobj(src, dest)
            (self.stage / path).chmod(0o755)
        else:
            dest = self.work / f'{name}-extracted'
            extract_tar(source, dest)
            binaries = [path for path in dest.rglob(name) if path.is_file() and not path.is_symlink()
                        and os.access(path, os.X_OK)]
            if len(binaries) != 1:
                raise ValueError(f'expected one {name} executable in locked release, got {len(binaries)}')
            path = 'bin/' + name
            shutil.copyfile(binaries[0], self.stage / path)
            (self.stage / path).chmod(0o755)
        self.receipt(name, path, art['version'], source=art['sha256'])

    def fetch_git(self, name):
        entry = self.data['git'][name]
        source = self.work / f'checkout-{name}'
        for path in entry.get('observed_paths', []):
            candidate = deploy_lock.expand(path)
            try:
                commit = invoke('git', '-C', str(candidate), 'rev-parse', 'HEAD', env=self.env).strip()
                remote = invoke('git', '-C', str(candidate), 'config', '--local', '--get', 'remote.origin.url',
                                env=self.env).strip()
            except (OSError, subprocess.SubprocessError):
                continue
            if commit == entry['commit'] and deploy_lock.git_identity(remote) == deploy_lock.git_identity(entry['url']):
                source = candidate
                break
        else:
            invoke(sys.executable, str(ROOT / 'bin/deploy-lock.py'), 'checkout', name, str(source), env=self.env)
        archive = self.work / f'{name}.git.tar'
        invoke('git', '-C', str(source), 'archive', '--format=tar', '--output=' + str(archive), entry['commit'], env=self.env)
        extracted = self.work / f'{name}-git-export'
        extract_tar(archive, extracted)
        if name == 'vim-YouCompleteMe':
            self.ycm_submodules = self.export_git_submodules(name, entry, source, extracted)
        return extracted

    def export_git_submodules(self, root_name, entry, repo, dest, parents=()):
        pinned = entry.get('submodules', {})
        tree = invoke('git', '-C', str(repo), 'ls-tree', '-rz', entry['commit'], env=self.env)
        links = {}
        for row in filter(None, tree.split('\0')):
            info, path = row.split('\t', 1)
            mode, kind, commit = info.split()
            if mode == '160000' and kind == 'commit':
                links[path] = commit
        if links != {p: child['commit'] for p, child in pinned.items()}:
            raise ValueError(f'Git submodules disagree with the lock: {root_name}/{"/".join(parents)}')
        if not links:
            return []
        modules = regular(dest, '.gitmodules')
        entries = invoke('git', 'config', '--file', str(modules), '--null', '--get-regexp',
                         r'^submodule\..*\.path$', env=self.env)
        paths = {}
        for row in filter(None, entries.split('\0')):
            key, path = row.split('\n', 1)
            if path in paths:
                raise ValueError(f'duplicate Git module path: {path}')
            paths[path] = key.removesuffix('.path') + '.url'
        if paths.keys() != links.keys():
            raise ValueError('Git submodule declarations do not match the pinned Git tree')
        results = []
        for path, child in sorted(pinned.items()):
            expected_url = child['url']
            url = invoke('git', 'config', '--file', str(modules), '--get', paths[path], env=self.env).strip()
            if not expected_url.startswith('https://') or deploy_lock.git_identity(url) != deploy_lock.git_identity(expected_url):
                raise ValueError(f'Git submodule URL disagrees with the lock: {path}')
            chain = (*parents, path)
            key = hashlib.sha256('/'.join(chain).encode()).hexdigest()[:16]
            checkout = self.work / f'checkout-{root_name}-submodule-{key}'
            tokens = [token for part in chain for token in ('--submodule', part)]
            invoke(sys.executable, str(ROOT / 'bin/deploy-lock.py'), 'checkout', root_name, str(checkout),
                   *tokens, env=self.env, timeout=360)
            archive = self.work / f'{root_name}-submodule-{key}.tar'
            invoke('git', '-C', str(checkout), 'archive', '--format=tar', '--output=' + str(archive),
                   child['commit'], env=self.env)
            local = dest / relative(path)
            if local.is_dir() and not local.is_symlink():
                local.rmdir()  # git archive emits an empty directory for each gitlink
            extract_tar(archive, local)
            results.append(('/'.join(chain), child))
            results.extend(self.export_git_submodules(root_name, child, checkout, local, chain))
        return results

    def git_sources(self):
        names = self.policy['git']
        def fetch(name):
            with timed(f'git-fetch/{name}', self.timings):
                return self.fetch_git(name)

        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = {name: pool.submit(fetch, name) for name in names}
            for name in sorted(jobs, key=lambda n: (n != 'oh-my-zsh', n)):
                def consume(name=name):
                    temp = jobs[name].result()
                    if name == 'fortune-mod':
                        # The upstream source includes quote databases. Build
                        # from the private export, never from a shipped copy.
                        self.fortune_source = temp / 'fortune-mod'
                        return
                    entry = self.data['git'][name]
                    path = git_path(name, entry)
                    dest = self.stage / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if (name in ('zsh-autosuggestions', 'zsh-syntax-highlighting', 'zsh-z')
                            and dest.is_dir() and not dest.is_symlink()):
                        # Replace the framework's bundled version, never merge commits.
                        shutil.rmtree(dest)
                    temp.rename(dest)
                    self.receipt(f'git/{name}', path, commit=entry['commit'], url=entry['url'])
                    if name == 'wikipedia2text':
                        if not os.access(dest / 'wikipedia2text', os.X_OK):
                            raise ValueError('wikipedia2text entry point is not executable')
                        (self.stage / 'bin/wp2t').symlink_to('../' + path + '/wikipedia2text')
                self.attempt(f'git/{name}', consume)

    def go_env(self, name, native_rpms=()):
        for row in [*self.data['go_builds']['fzf']['toolchain_rpms'], *native_rpms]:
            package, _, arch = row.split('\t')
            if rpm_rows('-q', f'{package}.{arch}') != [row]:
                raise ValueError(f'{name} needs the exact build RPM {row}')
        return {**self.env, 'GOENV': 'off', 'GOTOOLCHAIN': 'local', 'GOWORK': 'off',
                'GOPROXY': 'https://proxy.golang.org', 'GOCACHE': str(self.work / 'go-build-cache'),
                'GOMODCACHE': str(self.work / 'go-module-cache'), 'CGO_ENABLED': '0'}

    def build_fzf(self):
        entry = self.data['go_builds']['fzf']
        env = self.go_env('fzf')
        source = self.stage / 'source/fzf'
        for filename, key in (('go.mod', 'go_mod_sha256'), ('go.sum', 'go_sum_sha256')):
            if sha(source / filename) != entry[key]:
                raise ValueError(f'fzf {filename} disagrees with the lock')
        build = self.work / 'fzf-build'
        shutil.copytree(source, build, symlinks=True)
        invoke('go', 'mod', 'download', cwd=build, env=env, timeout=300)
        for filename, key in (('go.mod', 'go_mod_sha256'), ('go.sum', 'go_sum_sha256')):
            if sha(build / filename) != entry[key]:
                raise ValueError(f'Go download changed the locked fzf {filename}')
        invoke('go', 'mod', 'verify', cwd=build, env=env)
        version = deploy_lock.pinned_version(self.data, 'fzf')
        commit = self.data['git']['fzf']['commit']
        output = self.work / 'fzf'
        invoke('go', 'build', '-mod=readonly', '-trimpath', '-buildvcs=false',
               '-ldflags', f'-s -w -X main.version={version} -X main.revision={commit[:8]}',
               '-o', str(output), '.', cwd=build, env={**env, 'GOPROXY': 'off', 'GOSUMDB': 'off'}, timeout=420)
        metadata = invoke('go', 'version', '-m', str(output), env=env)
        modules = sorted(' '.join(line.split()[1:]) for line in metadata.splitlines() if line.lstrip().startswith('dep\t'))
        # The default Unix build does not link the optional tcell backend.
        locked = {row.split()[0]: row for row in entry['modules']}
        linked = sorted(locked[name] for name in entry['linked_modules'])
        if modules != linked:
            raise ValueError(f'fzf binary Go modules disagree with the lock: {modules}')
        if invoke(str(output), '--version', env=env).strip() != f'{version} ({commit[:8]})':
            raise ValueError('fzf binary version disagrees with the lock')
        output.rename(self.stage / 'bin/fzf')
        self.receipt('fzf', 'bin/fzf', version, source=commit)
        for module, release, digest in (row.split() for row in modules):
            self.components.append({'name': module, 'version': release, 'type': 'library',
                                    'purl': f'pkg:golang/{quote(module)}@{quote(release)}',
                                    'bom-ref': f'fzf/{module}',
                                    'properties': [{'name': 'vworkbench:go-sum', 'value': digest}]})

    def build_massren(self):
        entry = self.data['go_builds']['massren']
        env = {**self.go_env('massren', entry['native_rpms']), 'CGO_ENABLED': '1', 'CC': '/usr/bin/gcc'}
        version = deploy_lock.pinned_version(self.data, 'massren')
        locked = {name: (release, digest, mod_digest)
                  for name, release, digest, mod_digest in (row.split() for row in entry['modules'])}
        main = entry['main']
        if locked[main][0] != f'v{version}':
            raise ValueError('massren module version disagrees with the release lock')
        # Build the upstream module from a tiny wrapper module with a fixed graph.
        # This makes the main module version and checksum visible in the binary.
        build = self.work / 'massren-build'
        build.mkdir()
        gomod = build / 'go.mod'
        gosum = build / 'go.sum'
        gomod.write_text('module vworkbench.invalid/massren-build\n\ngo 1.22.0\n\nrequire (\n' +
                         ''.join(f'\t{name} {release}\n' for name, (release, _, _) in sorted(locked.items())) + ')\n')
        gosum.write_text(''.join(f'{name} {release} {digest}\n{name} {release}/go.mod {mod_digest}\n'
                                 for name, (release, digest, mod_digest) in sorted(locked.items())))
        before = (sha(gomod), sha(gosum))
        for name, (release, digest, mod_digest) in locked.items():
            info = json.loads(invoke('go', 'mod', 'download', '-json', f'{name}@{release}', cwd=build, env=env))
            if (info['Path'], info['Version'], info['Sum'], info['GoModSum']) != (name, release, digest, mod_digest):
                raise ValueError(f'massren module checksum or identity mismatch for {name}')
            if name == 'github.com/mattn/go-sqlite3':
                source = (Path(info['Dir']) / 'sqlite3.c').read_text()
                if not re.search(r'^#define SQLITE_VERSION\s+"' + re.escape(entry['sqlite']) + r'"$', source, re.M):
                    raise ValueError('massren bundled SQLite source disagrees with the lock')
        output = self.work / 'massren'
        invoke('go', 'build', '-mod=readonly', '-trimpath', '-buildvcs=false', '-o', str(output), main,
               cwd=build, env={**env, 'GOPROXY': 'off', 'GOSUMDB': 'off'}, timeout=420)
        if (sha(gomod), sha(gosum)) != before:
            raise ValueError('Go changed the locked massren build inputs')
        metadata = invoke('go', 'version', '-m', str(output), env=env)
        actual = {name: (release, digest) for _, name, release, digest in
                  (line.split() for line in metadata.splitlines() if line.lstrip().startswith(('mod\t', 'dep\t')))}
        if actual != {name: (release, digest) for name, (release, digest, _) in locked.items()}:
            raise ValueError(f'massren binary modules disagree with the lock: {actual}')
        if invoke(str(output), '--version', env=env).strip() != version:
            raise ValueError('massren runtime version disagrees with the lock')
        output.rename(self.stage / 'bin/massren')
        self.receipt('massren', 'bin/massren', version, source=locked[main][1])
        for name, (release, digest, _) in locked.items():
            if name != main:
                self.components.append({'name': name, 'version': release, 'type': 'library',
                                        'purl': f'pkg:golang/{quote(name)}@{quote(release)}',
                                        'bom-ref': f'massren/{name}',
                                        'properties': [{'name': 'vworkbench:go-sum', 'value': digest}]})
        self.components.append({'name': 'sqlite', 'version': entry['sqlite'], 'type': 'library',
                                'bom-ref': 'massren/sqlite', 'purl': f'pkg:generic/sqlite@{entry["sqlite"]}'})

    def prepare_node(self):
        source, artifact = self.artifact_source('node-runtime')
        extract = self.work / 'node-extracted'
        extract_tar(source, extract)
        upstream = extract / f'node-v{artifact["version"]}-linux-x64'
        node = upstream / 'bin/node'
        npm = upstream / 'lib/node_modules/npm/bin/npm-cli.js'
        global_config = self.work / 'empty-global.npmrc'
        global_config.touch(exist_ok=False)
        env = {**self.env, 'NPM_CONFIG_USERCONFIG': '/dev/null', 'NPM_CONFIG_GLOBALCONFIG': str(global_config),
               'NPM_CONFIG_CACHE': str(self.work / 'npm-cache'), 'NPM_CONFIG_UPDATE_NOTIFIER': 'false'}
        runtime_versions = json.loads(invoke(str(node), '-p', 'JSON.stringify(process.versions)', env=env))
        config = self.data['node_build']
        if runtime_versions != config['runtime_versions'] or runtime_versions['node'] != artifact['version']:
            raise ValueError('private Node runtime does not match the lock')
        if invoke(str(node), str(npm), '--version', env=env).strip() != config['npm']:
            raise ValueError('npm build tool does not match the lock')
        runtime = self.stage / 'runtime/node'
        (runtime / 'bin').mkdir(parents=True)
        shutil.copy2(node, runtime / 'bin/node')
        shutil.copyfile(upstream / 'LICENSE', runtime / 'LICENSE')
        self.receipt('node-runtime', 'runtime/node/bin/node', runtime_versions['node'], source=artifact['sha256'])
        for dep, release in sorted(runtime_versions.items()):
            if dep not in ('node', 'napi', 'modules'):
                self.components.append({'name': dep, 'version': release, 'type': 'library',
                                        'bom-ref': f'node-runtime/{dep}'})
        self.npm = (str(node), str(npm))
        self.npm_env = env

    def build_npm_app(self, name):
        version = deploy_lock.pinned_version(self.data, name)
        config = self.data['npm_builds'][name]
        command = config.get('command', name)
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', command):
            raise ValueError(f'invalid npm release command: {command}')
        if 'path' in config:
            path = regular(ROOT, config['path'])
            if sha(path) != config['sha256']:
                raise ValueError(f'{name} package-lock SHA-256 mismatch')
            lock = json.loads(path.read_text())
        else:
            lock = config
        root = lock['packages']['']
        if lock['lockfileVersion'] != 3 or root['dependencies'] != {name: version}:
            raise ValueError(f'{name} root dependency does not match the lock')
        packages = {k: row for k, row in lock['packages'].items() if k}
        ident = r'[a-z0-9][a-z0-9_.-]*'
        location = rf'node_modules/(?:@{ident}/)?{ident}'
        for path, row in packages.items():
            if (not re.fullmatch(rf'{location}(?:/{location})*', path)
                    or not re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?', row['version'])
                    or not row['resolved'].startswith('https://registry.npmjs.org/')
                    or not re.fullmatch(r'sha512-[A-Za-z0-9+/]{86}==', row['integrity'])):
                raise ValueError(f'invalid npm lock for {path}')
        build = self.work / f'{name}-build'
        build.mkdir(parents=True)
        (build / 'package.json').write_text(json.dumps({**root, 'private': True}))
        package_lock = build / 'package-lock.json'
        package_lock.write_text(json.dumps(lock))
        invoke(*self.npm, 'ci', '--ignore-scripts', '--no-audit', '--no-fund',
               '--registry=https://registry.npmjs.org', cwd=build, env=self.npm_env, timeout=300)
        if json.loads(package_lock.read_text()) != lock:
            raise ValueError(f'npm changed the {name} lock')
        installed = build / 'node_modules'

        def installed_packages(directory):
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError(f'unsafe npm directory: {directory}')
            wrappers = directory / '.bin'
            if wrappers.is_dir():
                shutil.rmtree(wrappers)
            for child in sorted(directory.iterdir()):
                if child.name.startswith('.'):
                    continue
                if child.is_symlink() or not child.is_dir():
                    raise ValueError(f'unsafe npm package: {child}')
                children = sorted(child.iterdir()) if child.name.startswith('@') else [child]
                for package in children:
                    if package.is_symlink() or not package.is_dir():
                        raise ValueError(f'unsafe npm package: {package}')
                    yield package.relative_to(build).as_posix()
                    nested = package / 'node_modules'
                    if nested.exists():
                        yield from installed_packages(nested)

        if set(installed_packages(installed)) != packages.keys():
            raise ValueError(f'installed {name} package set disagrees with the lock')
        dependencies = []
        for path, row in packages.items():
            dep = path.rsplit('node_modules/', 1)[-1]
            metadata = json.loads((build / path / 'package.json').read_text())
            if (metadata['name'], metadata['version']) != (dep, row['version']):
                raise ValueError(f'installed package metadata disagrees with the lock for {path}')
            if path != f'node_modules/{name}':
                dependencies.append({'name': dep, 'version': row['version'], 'type': 'library',
                                     'purl': f'pkg:npm/{quote(dep)}@{quote(row["version"])}',
                                     'bom-ref': f'{name}/{path.removeprefix("node_modules/")}'})
        assets = {}
        for rel, digest in config.get('assets', {}).items():
            file = regular(installed / name, rel)
            if sha(file) != digest:
                raise ValueError(f'{name} bundled asset SHA-256 mismatch: {rel}')
            assets[f'asset-sha256:{rel}'] = digest
        row = packages[f'node_modules/{name}']
        entry = relative(row['bin'][command])
        if not re.fullmatch(r'[A-Za-z0-9_./-]+', str(entry)) or not (installed / name / entry).is_file():
            raise ValueError(f'{name} is missing its locked executable entry point')
        app = self.stage / 'libexec/npm' / name
        app.mkdir(parents=True)
        installed.rename(app / 'node_modules')
        cli = f'libexec/npm/{name}/node_modules/{name}/{entry}'
        executable(self.stage / 'bin' / command, '#!/bin/sh\nset -eu\n'
                   'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\n'
                   'unset NODE_OPTIONS NODE_PATH\n'
                   f'exec "$root/runtime/node/bin/node" "$root/{cli}" "$@"\n')
        if invoke(str(self.stage / 'bin' / command), '--version', env=self.npm_env).strip() != version:
            raise ValueError(f'{name} installed executable disagrees with the lock')
        self.receipt(name, f'bin/{command}', version, npm_integrity=row['integrity'], **assets)
        self.components.extend(dependencies)

    def build_tmuxinator(self):
        name = 'tmuxinator'
        lock = self.data['gem_builds'][name]
        for row in lock['rpm']:
            package, _, arch = row.split('\t')
            if rpm_rows('-q', f'{package}.{arch}') != [row]:
                raise ValueError(f'{name} needs the exact locked RPM {row}')
        gems = self.stage / 'ruby' / name
        gems.mkdir(parents=True)
        scratch = self.work / 'tmuxinator-gems'
        scratch.mkdir()
        env = {**self.env, 'GEM_HOME': str(gems), 'GEM_PATH': str(gems)}
        versions = {}
        digests = {}
        for gem in lock['gems']:
            artifact, pinned = self.artifact_source(gem)
            package = scratch / f'{gem}-{pinned["version"]}.gem'
            shutil.copyfile(artifact, package)
            invoke('/usr/bin/ruby', '/usr/bin/gem', 'install', '--norc', '--local', '--ignore-dependencies',
                   '--no-document', '--no-wrappers', '--no-user-install', '--install-dir', str(gems),
                   '--bindir', str(scratch), str(package), env=env, timeout=80)
            versions[gem] = pinned['version']
            digests[gem] = pinned['sha256']
        probe = '''
require 'rubygems'
specs = Dir.glob(File.join(ENV.fetch('GEM_HOME'), 'specifications', '*.gemspec')).map { |p| Gem::Specification.load(p) }
by_name = specs.to_h { |s| [s.name, s] }
raise 'duplicate gem specs' unless by_name.size == specs.size
specs.each do |spec|
  spec.runtime_dependencies.each do |dep|
    match = by_name[dep.name]
    raise "unlocked runtime dependency: #{dep}" unless match && dep.requirement.satisfied_by?(match.version)
  end
end
specs.each { |spec| puts "#{spec.name} #{spec.version}" }
'''
        installed = dict(row.split() for row in invoke('/usr/bin/ruby', '-e', probe, env=env).splitlines())
        if installed != versions:
            raise ValueError('installed Ruby gems disagree with the lock')
        shutil.rmtree(gems / 'cache', ignore_errors=True)
        version = versions[name]
        executable(self.stage / 'bin/tmuxinator', '#!/bin/sh\nset -eu\n'
                   'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\n'
                   'unset RUBYLIB RUBYOPT RUBYGEMS_GEMDEPS\n'
                   'export GEM_HOME="$root/ruby/tmuxinator"\nexport GEM_PATH="$GEM_HOME"\n'
                   'exec /usr/bin/ruby -rrubygems -e '
                   + shlex.quote(f'load Gem.bin_path("{name}", "{name}", "{version}")') + ' -- "$@"\n')
        if invoke(str(self.stage / 'bin/tmuxinator'), 'version', env=env).strip() != f'tmuxinator {version}':
            raise ValueError('tmuxinator executable version disagrees with the lock')
        self.receipt(name, 'bin/tmuxinator', version, source=digests[name])
        for gem, release in sorted(versions.items()):
            if gem != name:
                self.components.append({'name': gem, 'version': release, 'type': 'library',
                                        'purl': f'pkg:gem/{quote(gem)}@{quote(release)}',
                                        'bom-ref': f'tmuxinator/{gem}',
                                        'properties': [{'name': 'vworkbench:source', 'value': digests[gem]}]})

    def build_ffmpeg(self):
        config = self.data['ffmpeg_build']
        for row in config['build_rpms'] + config['runtime_rpms']:
            name, _, arch = row.split('\t')
            if rpm_rows('-q', f'{name}.{arch}') != [row]:
                raise ValueError(f'FFmpeg needs the exact locked RPM {row}')
        source = self.work / 'ffmpeg-source'
        shutil.copytree(self.stage / 'source/ffmpeg', source, symlinks=True)
        commit = self.data['git']['ffmpeg']['commit']
        release = (source / 'RELEASE').read_text().strip()
        version = deploy_lock.pinned_version(self.data, 'ffmpeg')
        if release != config['source_release'] or version != f'{release}-{commit[:12]}':
            raise ValueError('FFmpeg snapshot version disagrees with its locked source')
        (source / 'FF_VERSION').write_text(version + '\n')
        prefix = offline_prefix()
        jobs = f'-j{min(len(os.sched_getaffinity(0)), 12)}'
        headers = self.work / 'nv-codec-headers'
        shutil.copytree(self.stage / 'source/nv-codec-headers', headers, symlinks=True)
        headers_install = self.work / 'nv-codec-headers-install'
        with timed('ffmpeg/install-nvidia-headers', self.timings):
            invoke(*prefix, 'make', f'PREFIX={headers_install}', 'install', cwd=headers, env=self.env)
        x264 = self.work / 'x264'
        shutil.copytree(self.stage / 'source/x264', x264, symlinks=True)
        x264_install = self.work / 'x264-install'
        with timed('ffmpeg/build-x264', self.timings):
            invoke(*prefix, './configure', f'--prefix={x264_install}', '--enable-static',
                   '--enable-pic', '--disable-cli', '--disable-opencl', cwd=x264, env=self.env)
            invoke(*prefix, 'make', jobs, cwd=x264, env=self.env, timeout=600)
            invoke(*prefix, 'make', 'install', cwd=x264, env=self.env, timeout=120)
        env = {**self.env, 'PKG_CONFIG_PATH': os.pathsep.join(
            str(path / 'lib/pkgconfig') for path in (headers_install, x264_install))}
        # NVIDIA libraries are loaded by FFmpeg at runtime; don't link a driver
        # or require a CUDA compiler/GPU in the builder or the offline target.
        invoke(*prefix, './configure', '--prefix=/vworkbench-ffmpeg', '--disable-autodetect', '--disable-doc',
               '--disable-ffplay', '--disable-shared', '--enable-static', '--disable-debug', '--enable-gpl',
               '--enable-version3', '--enable-libx264', '--enable-ffnvcodec', '--enable-cuda',
               '--enable-cuvid', '--enable-nvdec', '--enable-nvenc', '--disable-cuda-nvcc', '--disable-cuda-llvm',
               *(f'--enable-{name}' for name in config['libraries']),
               cwd=source, env=env, timeout=360)
        invoke(*prefix, 'make', jobs, 'ffmpeg', 'ffprobe', cwd=source, env=env, timeout=3600)
        for command in ('ffmpeg', 'ffprobe'):
            invoke(*prefix, 'strip', '--strip-unneeded', command, cwd=source, env=self.env, timeout=120)
        self.stage_ffmpeg(source, version, commit)
        executable(self.stage / 'bin/ffmpeg-h264',
                   (ROOT / 'bin/transcode-mkv-to-mp4-high-compatability-mode.sh').read_text())

    def stage_ffmpeg(self, source, version, commit):
        prefix = offline_prefix()
        commands = ('ffmpeg', 'ffprobe')
        linked_rpms = set()
        for command in commands:
            binary = self.stage / 'bin' / command
            shutil.copy2(source / command, binary)
            info = invoke(*prefix, str(binary), '-version', env=self.env)
            if not info.startswith(f'{command} version {version} '):
                raise ValueError(f'{command} executable version disagrees with the lock')
            linked = invoke(*prefix, 'ldd', str(binary), env=self.env)
            if 'not found' in linked:
                raise ValueError(f'unresolved FFmpeg library: {linked}')
            for line in linked.splitlines():
                for word in line.split():
                    if word.startswith('/'):
                        linked_rpms.update(rpm_rows('-qf', str(Path(word).resolve())))
        expected = set(self.data['ffmpeg_build']['runtime_rpms'])
        if linked_rpms != expected:
            raise ValueError(f'FFmpeg native dependencies disagree with the lock: '
                             f'unexpected={sorted(linked_rpms - expected)}, missing={sorted(expected - linked_rpms)}')
        probe = self.stage / 'bin/ffprobe'
        inventory = json.loads(invoke(*prefix, str(probe), '-v', 'error', '-of', 'json',
                                      '-show_library_versions', env=self.env))['library_versions']
        refs = []
        for lib in inventory:
            name = lib['name']
            version_number = '.'.join(str(lib[key]) for key in ('major', 'minor', 'micro'))
            ref = f'ffmpeg/{name}'
            refs.append(ref)
            self.components.append({'name': name, 'version': version_number, 'type': 'library', 'bom-ref': ref,
                                    'properties': [{'name': 'vworkbench:linked_into', 'value': 'bin/ffmpeg,bin/ffprobe'}]})
        if not {'ffmpeg/libavcodec', 'ffmpeg/libavformat', 'ffmpeg/libavfilter'} <= set(refs):
            raise ValueError('incomplete FFmpeg library inventory')
        self.dependencies.append({'ref': 'ffmpeg', 'dependsOn': ['git/ffmpeg', 'git/nv-codec-headers',
                                                                   'git/x264', *sorted(refs)]})
        self.receipt('ffmpeg', 'bin/ffmpeg', version, source_commit=commit,
                     runtime_rpms='; '.join(sorted(linked_rpms)), ffprobe='bin/ffprobe',
                     h264_helper='bin/ffmpeg-h264', nvidia='runtime NVENC/NVDEC with compatible driver')

    def build_elixir(self):
        config = self.data['elixir_build']
        otp = self.spec['components'].get('erlang', {}).get('version')
        if otp != config['otp_version'] or otp != deploy_lock.pinned_version(self.data, 'erlang'):
            raise ValueError('Elixir needs the exact bundled Erlang/OTP runtime')
        archive, art = self.artifact_source('elixir')
        inventory, bom = self.artifact_source('elixir-bom')
        if art['version'] != bom['version'] or not art['url'].endswith(f'/elixir-otp-{otp.split(".")[0]}.zip'):
            raise ValueError('Elixir archive and inventory do not match the locked release and OTP ABI')
        path = 'runtime/elixir'
        runtime = self.stage / path
        runtime.mkdir(parents=True)
        commands = ('elixir', 'elixirc', 'iex', 'mix')
        with zipfile.ZipFile(archive) as contents:
            seen = set()
            for entry in contents.infolist():
                rel = relative(entry.filename)
                if rel in seen:
                    raise ValueError(f'duplicate Elixir ZIP member: {rel}')
                seen.add(rel)
                mode = entry.external_attr >> 16
                if entry.is_dir() and stat.S_IFMT(mode) == stat.S_IFDIR:
                    continue
                if stat.S_IFMT(mode) != stat.S_IFREG:
                    raise ValueError(f'unsupported Elixir ZIP member: {rel}')
                if rel.parts[0] not in ('lib', 'man') and rel.as_posix() not in (
                        'VERSION', 'LICENSE', 'README.md', 'CHANGELOG.md', *(f'bin/{c}' for c in commands)):
                    continue
                target = runtime / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with contents.open(entry) as src, target.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
                target.chmod(0o755 if mode & 0o111 else 0o644)
        if (runtime / 'VERSION').read_text().strip() != art['version']:
            raise ValueError('Elixir ZIP version disagrees with the lock')
        for command in commands:
            if not os.access(runtime / 'bin' / command, os.X_OK):
                raise ValueError(f'missing Elixir command: {command}')
            executable(self.stage / 'bin' / command, '#!/bin/sh\nset -eu\n'
                       'root=$(CDPATH= cd -- "$(dirname -- "$0")/../runtime" && pwd -P)\n'
                       'export ERL_ROOTDIR="$root/erlang"\n'
                       'test -x "$ERL_ROOTDIR/bin/erl"\n'
                       'export PATH="$root/elixir/bin:$ERL_ROOTDIR/bin:$PATH"\n'
                       f'exec "$root/elixir/bin/{command}" "$@"\n')
        upstream = json.loads(inventory.read_text())
        if (upstream['bomFormat'] != 'CycloneDX'
                or upstream['metadata']['component']['version'] != config['source_commit']):
            raise ValueError('unexpected upstream Elixir inventory')
        expected = {}
        for item in upstream['components']:
            name = item['purl'].removeprefix('pkg:otp/')
            if (not re.fullmatch('[a-z_]+', name) or name in expected
                    or item['version'] != f'v{art["version"]}'):
                raise ValueError('unexpected application in the upstream Elixir inventory')
            expected[name] = item['purl']
        actual = {}
        for app in sorted(runtime.glob('lib/*/ebin/*.app')):
            match = re.search(r'\{vsn,\s*"([^"]+)"\}', app.read_text())
            if (not match or app.parents[1].name != app.stem or app.stem in actual
                    or match[1] != art['version']):
                raise ValueError(f'unexpected Elixir application metadata: {app}')
            actual[app.stem] = app.relative_to(self.stage).as_posix()
        if actual.keys() != expected.keys() or not {'elixir', 'mix', 'ex_unit', 'iex'} <= actual.keys():
            raise ValueError('installed Elixir applications disagree with the upstream inventory')
        for name, manifest in actual.items():
            self.components.append({'name': name, 'version': art['version'], 'type': 'library',
                                    'purl': f'{expected[name]}@{art["version"]}', 'bom-ref': f'elixir/{name}',
                                    'properties': [{'name': 'vworkbench:path', 'value': manifest}]})
        self.dependencies.append({'ref': 'elixir', 'dependsOn': ['erlang', *(f'elixir/{name}' for name in actual)]})
        self.receipt('elixir', 'bin/elixir', art['version'], source=art['sha256'],
                     upstream_bom=bom['sha256'], source_commit=config['source_commit'], otp=otp)

    def build_erlang(self):
        pins = self.data['erlang_build']
        for row in pins['rpms'] + pins['runtime_rpms']:
            name, _, arch = row.split('\t')
            if rpm_rows('-q', f'{name}.{arch}') != [row]:
                raise ValueError(f'Erlang/OTP needs the exact locked RPM {row}')
        archive, art = self.artifact_source('erlang')
        dist = self.work / 'erlang-src'
        # OTP ships generated parsers and a bootstrap compiler. Preserve their
        # relative timestamps as unpacked by upstream's documented tar step.
        extract_tar(archive, dist, preserve_mtime=True)
        source = dist / f'otp_src_{art["version"]}'
        if (source / 'OTP_VERSION').read_text().strip() != art['version']:
            raise ValueError('Erlang source version disagrees with the lock')
        prefix = offline_prefix()
        env = {**self.env, 'ERL_FLAGS': '+S 4:4 +SDcpu 2 +SDio 2'}
        install = self.work / 'erlang-install'
        invoke(*prefix, './configure', '--prefix=/vworkbench-erlang', '--with-ssl=/usr',
               '--with-ssl-rpath=no', '--disable-sctp',
               *(f'--without-{app}' for app in pins['excluded_applications']),
               cwd=source, env=env, timeout=360)
        emulator_makefile = (source / 'erts/emulator/x86_64-pc-linux-gnu/Makefile').read_text()
        expected = {'LIBZSTD': '', 'ERTS_USE_BUILTIN_RYU': 'yes', 'Z_LIB': '-lz', 'JIT_ARCH': 'x86'}
        for key, value in expected.items():
            if re.findall(fr'^{key}=(.*)$', emulator_makefile, re.M) != [value]:
                raise ValueError(f'unexpected Erlang dependency configuration: {key}')
        invoke(*prefix, 'make', f'-j{min(len(os.sched_getaffinity(0)), 8)}', cwd=source, env=env, timeout=3600)
        invoke(*prefix, 'make', f'DESTDIR={install}', 'install', cwd=source, env=env, timeout=600)
        self.stage_erlang(install / 'vworkbench-erlang/lib/erlang', art, source)

    def stage_erlang(self, installed, art, source):
        path = 'runtime/erlang'
        runtime = self.stage / path
        runtime.parent.mkdir(exist_ok=True)
        shutil.copytree(installed, runtime, symlinks=True)
        # The installer baked in a nominal prefix. The actual runtime root is
        # computed by these entrypoints, including for tools that launch erl.
        for command in ('erl', 'erlc', 'escript', 'epmd', 'erl_call'):
            if not os.access(runtime / 'bin' / command, os.X_OK):
                raise ValueError(f'missing Erlang command: {command}')
            executable(self.stage / 'bin' / command, '#!/bin/sh\nset -eu\n'
                       'root=$(CDPATH= cd -- "$(dirname -- "$0")/../runtime/erlang" && pwd -P)\n'
                       'export ERL_ROOTDIR="$root"\n'
                       f'exec "$root/bin/{command}" "$@"\n')
        releases = list(runtime.glob('releases/*/OTP_VERSION'))
        if len(releases) != 1 or releases[0].read_text().strip() != art['version']:
            raise ValueError('installed Erlang version disagrees with the lock')
        erts, = runtime.glob('erts-*')
        # ERTS installs small launchers even when their applications were not built.
        for directory in (runtime / 'bin', erts / 'bin'):
            for name in ('ct_run', 'dialyzer', 'typer'):
                (directory / name).unlink(missing_ok=True)
        # A --without-<app> option can disable only the native part and still
        # install a stub Erlang application (odbc does). Remove every excluded
        # application tree so the runtime keeps one exact, reviewable set.
        excluded = set(self.data['erlang_build']['excluded_applications'])
        for directory in sorted(runtime.glob('lib/*')):
            if directory.name.split('-', 1)[0] in excluded:
                shutil.rmtree(directory)
        entries = {}
        for app in sorted(runtime.glob('lib/*/ebin/*.app')):
            match = re.search(r'\{vsn,\s*"([^"]+)"\}', app.read_text())
            if not match or app.parents[1].name != f'{app.stem}-{match[1]}' or app.stem in entries:
                raise ValueError(f'unexpected Erlang application metadata: {app}')
            entries[app.stem] = (match[1], app.relative_to(self.stage))
        expected = set(self.data['erlang_build']['applications'])
        if entries.keys() != expected:
            raise ValueError('wrong Elixir OTP application set: '
                             f'missing={sorted(expected - entries.keys())}, extra={sorted(entries.keys() - expected)}')
        if entries['erts'][0] != erts.name.removeprefix('erts-'):
            raise ValueError('ERTS emulator and application versions disagree')
        for name, (version, target) in sorted(entries.items()):
            paths = [target, erts.relative_to(self.stage)] if name == 'erts' else [target]
            self.components.append({'name': name, 'version': version, 'type': 'library',
                                    'bom-ref': f'erlang/{name}', 'properties': [
                                        {'name': 'vworkbench:path', 'value': p.as_posix()} for p in paths]})
        # Inventory compiled-in dependencies. vendor.info is covered by the source digest.
        vendor_paths = {key: erts.relative_to(self.stage).as_posix() + '/bin/beam.smp'
                        for key in ('asmjit', 'pcre', 'ryu', 'zstd')}
        stdlib = (self.stage / entries['stdlib'][1]).parents[1]
        vendor_paths['stdlib'] = (stdlib / 'ebin/unicode_util.beam').relative_to(self.stage).as_posix()
        metadata = [(f'erts/emulator/{name}/vendor.info', target)
                    for name, target in vendor_paths.items() if name != 'stdlib']
        metadata.append(('lib/stdlib/uc_spec/vendor.info', vendor_paths['stdlib']))
        for info, target in metadata:
            text = (source / info).read_text()
            for entry in json.loads(text[text.index('['):]):
                name = entry['name']
                if name == 'STL':  # Windows-only Ryu implementation
                    continue
                if not (self.stage / target).is_file():
                    raise ValueError(f'missing staged Erlang dependency: {name}')
                purl, sep, subpath = entry['purl'].partition('#')
                version = entry['versionInfo']
                self.components.append({'name': name, 'version': version, 'type': 'library',
                                        'bom-ref': f'erlang/vendor/{name}',
                                        'purl': f'{purl}@{quote(version, safe="")}{sep}{subpath}',
                                        'properties': [{'name': 'vworkbench:path', 'value': target}]})
        self.receipt('erlang', 'bin/erl', art['version'], source=art['sha256'],
                     runtime_rpms='; '.join(self.data['erlang_build']['runtime_rpms']),
                     profile='elixir-development', applications=', '.join(sorted(entries)))

    def build_fortune(self):
        for row in self.data['fortune_build']['rpms']:
            name, _, arch = row.split('\t')
            if rpm_rows('-q', f'{name}.{arch}') != [row]:
                raise ValueError(f'fortune-mod needs the exact locked RPM {row}')
        sources = self.stage / 'source'
        source, build = self.work / 'fortune-source', self.work / 'fortune-build'
        if not hasattr(self, 'fortune_source'):
            raise ValueError('missing locked fortune-mod source export')
        shutil.copytree(self.fortune_source, source, symlinks=True)
        version = deploy_lock.pinned_version(self.data, 'fortune-mod')
        if (source / 'ver.txt').read_text().strip() != version:
            raise ValueError('fortune source version does not match the lock')
        tools = source / 'cmake'
        common = sources / 'fortune-cmake/shlomif-cmake-modules/Shlomif_Common.cmake'
        shutil.copyfile(common, tools / 'Shlomif_Common.cmake')
        # Replace upstream's moving bootstrap fetches with the two locked Git exports.
        (tools / 'shlomif_common_bootstrap.cmake').write_text(
            'set(private_mod_path "${CMAKE_CURRENT_SOURCE_DIR}/cmake")\n'
            'include("${private_mod_path}/Shlomif_Common.cmake")\n')
        headers = sources / 'fortune-rinutils/rinutils/include'
        if not (headers / 'rinutils').is_dir():
            raise ValueError('missing locked rinutils include tree')
        (tools / 'rinutils_bootstrap.cmake').write_text(
            f'macro(RINUTILS_SET_UP_FLAGS)\n  include_directories("{headers}")\nendmacro()\n')
        config = source / 'config.h.in'
        template = config.read_text()
        original = '#define FORTDIR "${COOKIEDIR}"'
        if template.count(original) != 1:
            raise ValueError('fortune-mod data directory patch no longer matches')
        config.write_text(template.replace(original,
            '#define FORTDIR (getenv("VWB_FORTUNE_DATA") ? getenv("VWB_FORTUNE_DATA") : "${COOKIEDIR}")'))
        prefix = offline_prefix()
        invoke(*prefix, 'cmake', '-S', str(source), '-B', str(build), '-G', 'Unix Makefiles',
               '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_INSTALL_PREFIX=/vworkbench-fortune',
               '-DHAVE_RECODE_H=OFF', '-DUSE_PCRE=OFF', '-DWITH_TEST_SUITE=OFF', '-DNO_OFFENSIVE=ON',
               env=self.env, timeout=180)
        invoke(*prefix, 'cmake', '--build', str(build), '--target', 'fortune', 'strfile',
               '--parallel', str(min(os.cpu_count() or 1, 8)), env=self.env, timeout=240)
        share = self.stage / 'share/fortune'
        share.mkdir(parents=True)
        quotes = self.data['fortune_build']['quotes']
        path = regular(ROOT, quotes['archive'])
        if sha(path) != quotes['archive_sha256']:
            raise ValueError('Alan Moore archive SHA-256 mismatch')
        text = share / 'moore'
        with tarfile.open(path) as archive:
            members = tar_members(archive)
            member = relative(quotes['member'])
            if set(members) != {member} or not members[member].isfile():
                raise ValueError('Alan Moore archive must contain only the locked quote file')
            with archive.extractfile(members[member]) as upstream, text.open('xb') as output:
                shutil.copyfileobj(upstream, output)
        if sha(text) != quotes['text_sha256']:
            raise ValueError('Alan Moore quote text SHA-256 mismatch')
        invoke(*prefix, str(build / 'strfile'), str(text), str(share / 'moore.dat'), env=self.env, timeout=45)
        libexec = self.stage / 'libexec/fortune'
        libexec.mkdir()
        shutil.copy2(build / 'fortune', libexec / 'fortune')
        shutil.copy2(build / 'strfile', self.stage / 'bin/strfile')
        shutil.copyfile(source / 'COPYING.txt', libexec / 'COPYING.txt')
        executable(self.stage / 'bin/fortune', '#!/bin/sh\nset -eu\n'
                   'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)\n'
                   'export VWB_FORTUNE_DATA="$root/share/fortune"\n'
                   'if [ "$#" -eq 0 ]; then set -- "$VWB_FORTUNE_DATA/moore"; fi\n'
                   'exec "$root/libexec/fortune/fortune" "$@"\n')
        if invoke(str(self.stage / 'bin/fortune'), '-v', env=self.env).strip() != f'fortune-mod version {version}':
            raise ValueError('fortune executable version disagrees with the lock')
        commit = self.data['git']['fortune-mod']['commit']
        self.receipt('fortune-mod', 'bin/fortune', version, source=commit)
        self.receipt('git/fortune-mod', 'libexec/fortune/fortune', commit=commit,
                     url=self.data['git']['fortune-mod']['url'])
        self.components.append({'name': 'Alan Moore quotes', 'type': 'data', 'bom-ref': 'fortune/alan-moore',
                                'version': quotes['text_sha256'],
                                'hashes': [{'alg': 'SHA-256', 'content': quotes['text_sha256']}],
                                'properties': [{'name': 'vworkbench:path', 'value': 'share/fortune/moore'}]})

    def build_ycm(self):
        config = self.data['ycm_build']
        for row in config['build_rpms'] + config['runtime_rpms']:
            name, _, arch = row.split('\t')
            if rpm_rows('-q', f'{name}.{arch}') != [row]:
                raise ValueError(f'YouCompleteMe needs the exact locked RPM {row}')
        plugin = self.stage / git_path('vim-YouCompleteMe', self.data['git']['vim-YouCompleteMe'])
        ycmd = plugin / 'third_party/ycmd'
        version = self.data['versions']['youcompleteme-build']
        if not re.fullmatch(r'[1-9][0-9]*', version) or (ycmd / 'CORE_VERSION').read_text().strip() != version:
            raise ValueError('ycmd core ABI disagrees with the lock')
        prefix = offline_prefix()
        abi, suffix = invoke(self.python, '-IB', '-c',
                             'import sys, sysconfig; print(sys.implementation.cache_tag); '
                             'print(sysconfig.get_config_var("EXT_SUFFIX"))', env=self.env).splitlines()
        if abi != config['abi'] or not re.fullmatch(r'\.cpython-312-[a-z0-9_-]+\.so', suffix):
            raise ValueError(f'ycmd needs the private Python ABI, not {abi}{suffix}')
        headers = self.stage / 'runtime/cpython/include/python3.12'
        if not (headers / 'Python.h').is_file():
            raise ValueError('missing private CPython headers')
        abseil = self.data['git']['ycm-abseil']
        cmakefile = ycmd / 'cpp/CMakeLists.txt'
        declaration = cmakefile.read_text()
        if re.findall(r'^\s*GIT_TAG\s+(\w+)\s*$', declaration, re.M) != [abseil['commit']]:
            raise ValueError('ycmd Abseil dependency disagrees with the lock')
        absl = ycmd / 'cpp/absl'
        self.fetch_git('ycm-abseil').rename(absl)
        # On Linux a Python extension resolves CPython symbols in the loading
        # interpreter. Use CMake's extension target instead of embedding a
        # second libpython or switching the private interpreter to a shared build.
        for file, before, after in (
                (cmakefile, 'COMPONENTS Interpreter Development )', 'COMPONENTS Interpreter Development.Module )'),
                (ycmd / 'cpp/ycm/CMakeLists.txt', 'PUBLIC ${Python3_LIBRARIES}', 'PUBLIC Python3::Module')):
            text = file.read_text()
            if text.count(before) != 1:
                raise ValueError(f'ycmd Python extension patch no longer matches {file}')
            file.write_text(text.replace(before, after))
        build = self.work / 'ycmd-build'
        result = invoke(*prefix, 'cmake', '-S', str(ycmd / 'cpp'), '-B', str(build), '-G', 'Unix Makefiles',
                        '-DCMAKE_BUILD_TYPE=Release', f'-DPython3_EXECUTABLE={self.python}',
                        f'-DPython3_INCLUDE_DIR={headers}', '-DFETCHCONTENT_FULLY_DISCONNECTED=ON',
                        f'-DFETCHCONTENT_SOURCE_DIR_ABSL={absl}', env=self.env, timeout=180)
        if 'Using Abseil hash tables' not in result:
            raise ValueError('ycmd did not configure the locked Abseil library')
        # Parallel GCC diagnostics for the generated Unicode table can
        # interleave bytes. Preserve the process status even if this log is lossy.
        invoke(*prefix, 'cmake', '--build', str(build), '--target', 'ycm_core', '--parallel',
               str(min(len(os.sched_getaffinity(0)), 8)), env=self.env, timeout=900, errors='replace')
        third = ycmd / 'third_party'
        regex = third / 'mrab-regex-github/regex_3'
        regex_out = third / 'regex-build/regex'
        regex_out.mkdir(parents=True)
        for name in ('__init__.py', 'regex.py', '_regex_core.py'):
            shutil.copy2(regex / name, regex_out)
        regex_module = regex_out / ('_regex' + suffix)
        invoke(*prefix, 'gcc', '-O2', '-fPIC', '-shared', '-I', str(headers), str(regex / '_regex.c'),
               str(regex / '_regex_unicode.c'), '-o', str(regex_module), env=self.env, timeout=240)
        watchdog = third / 'watchdog_deps/watchdog'
        shutil.copytree(watchdog / 'src/watchdog', watchdog / 'build/lib3/watchdog', symlinks=True)
        core = ycmd / ('ycm_core' + suffix)
        found = set()
        for module in (core, regex_module):
            dynamic = invoke(*prefix, 'readelf', '-d', str(module), env=self.env)
            if re.search(r'libpython|\((?:RPATH|RUNPATH)\)', dynamic):
                raise ValueError(f'ycmd extension is not independent of linker paths: {module.name}')
            ldd = invoke(*prefix, 'ldd', str(module), env=self.env)
            if 'not found' in ldd:
                raise ValueError(f'unresolved ycmd native library: {ldd}')
            for word in ldd.split():
                if word.startswith('/'):
                    found.update(rpm_rows('-qf', str(Path(word).resolve())))
        if found != set(config['runtime_rpms']):
            raise ValueError(f'ycmd runtime RPMs disagree with the lock: {sorted(found)}')
        actual = invoke(*prefix, self.python, '-IB', '-c',
                        'import sys; sys.path[:0] = sys.argv[1:]; import ycm_core, regex, watchdog.observers; '
                        'assert regex.fullmatch("a+", "aaa"); print(ycm_core.YcmCoreVersion())',
                        str(ycmd), str(regex_out.parent), str(watchdog / 'build/lib3'), env=self.env)
        if actual.strip() != version:
            raise ValueError('built ycmd core returned the wrong ABI')
        executable(self.stage / 'bin/ycm-python', '#!/bin/sh\nset -eu\n'
                   'root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)\n'
                   'unset PYTHONHOME PYTHONPATH PYTHONUSERBASE LD_LIBRARY_PATH LD_PRELOAD\n'
                   f'exec "$root/{self.python_path}" -EsB "$@"\n')
        refs = ['cpython', 'git/vim-YouCompleteMe', 'ycm/abseil', 'ycm/pybind11', 'ycm/whereami']
        for path, child in self.ycm_submodules:
            ref = f'ycm/{path}'
            refs.append(ref)
            self.components.append({'name': path.rsplit('/', 1)[-1], 'version': child['commit'],
                                    'type': 'library', 'bom-ref': ref, 'properties': [
                                        {'name': 'vworkbench:path', 'value': (plugin / path).relative_to(self.stage).as_posix()},
                                        {'name': 'vworkbench:url', 'value': child['url']}]})
        submodule = self.data['git']['vim-YouCompleteMe']['submodules']['third_party/ycmd']
        for name, path, pinned in (
                ('abseil', absl, abseil['commit']),
                ('pybind11', ycmd / 'cpp/pybind11', submodule['commit']),
                ('whereami', ycmd / 'cpp/whereami', submodule['commit'])):
            self.components.append({'name': name, 'version': pinned, 'type': 'library', 'bom-ref': f'ycm/{name}',
                                    'properties': [{'name': 'vworkbench:path',
                                                    'value': path.relative_to(self.stage).as_posix()}]})
        self.receipt('youcompleteme-build', core.relative_to(self.stage).as_posix(), version,
                     python_abi=abi, source_commit=submodule['commit'],
                     runtime_rpms='; '.join(sorted(found)), profile='python-and-identifier-completion')
        self.dependencies.append({'ref': 'youcompleteme-build', 'dependsOn': refs})

    def build_vim(self):
        version = self.data['versions']['vim']
        source = self.stage / 'source/vim-editor'
        build = self.work / 'vim-build'
        shutil.copytree(source, build, symlinks=True)
        install = self.work / 'vim-install'
        invoke('./configure', '--prefix=/vworkbench-vim', '--disable-gui', '--without-x',
               '--enable-python3interp=yes', '--with-python3-command=/usr/bin/python3',
               cwd=build, env=self.env, timeout=360)
        invoke('make', '-j', str(min(os.cpu_count() or 1, 8)), cwd=build, env=self.env, timeout=720)
        invoke('make', 'install', f'DESTDIR={install}', cwd=build, env=self.env, timeout=240)
        prefix = install / 'vworkbench-vim'
        libexec = self.stage / 'libexec/vim'
        libexec.mkdir()
        shutil.copyfile(prefix / 'bin/vim', libexec / 'vim')
        (libexec / 'vim').chmod(0o755)
        runtime, = (prefix / 'share/vim').glob('vim[0-9]*')
        shutil.copytree(runtime, libexec / 'runtime', symlinks=True)
        write_vim_launcher(self.stage / 'bin/vim')
        info = invoke(str(self.stage / 'bin/vim'), '--version')
        major, minor, patch = version.split('.')
        if (not re.search(rf'Vi IMproved {major}\.{minor}\b', info) or
                f'Included patches: 1-{int(patch)}\n' not in info or '+python3' not in info):
            raise ValueError('built Vim does not match its exact patch version or lacks Python support')
        # Vim's helptags command writes into the doc directory. Do it before
        # packaging, not at login when those files belong to a sealed release.
        docs = sorted(p for p in (self.stage / 'vim').glob('pack/*/start/*/doc') if p.is_dir())
        doc_list = self.work / 'vim-help-dirs'
        doc_list.write_text(''.join(f'{path}\n' for path in docs))
        script = self.work / 'vim-helptags.vim'
        script.write_text('for path in readfile($VWB_VIM_HELP_DIRS)\n'
                          '  execute "helptags " . fnameescape(path)\n'
                          'endfor\nqa!\n')
        invoke(*offline_prefix(), str(self.stage / 'bin/vim'), '-Nu', 'NONE', '-i', 'NONE',
               '-es', '-V1', '-S', str(script), env={**self.env, 'VWB_VIM_HELP_DIRS': str(doc_list)}, timeout=60)
        self.receipt('vim', 'bin/vim', version, source=self.data['git']['vim-editor']['commit'])

    def smoke_massren(self, relocated, prefix, home, env):
        fixture = Path(home) / 'massren-files'
        fixture.mkdir()
        editor = Path(home) / 'massren-editor'
        executable(editor, '#!/bin/sh\nexec sed -i -e s/first\.txt/renamed-first.txt/ '
                   '-e s/second\.txt/renamed-second.txt/ "$1"\n')
        for name in ('first', 'second'):
            (fixture / f'{name}.txt').write_text(name)
        invoke(*prefix, str(relocated / 'bin/massren'), 'first.txt', 'second.txt', cwd=fixture,
               env={**env, 'EDITOR': str(editor)}, timeout=25)
        if {p.name: p.read_text() for p in fixture.iterdir()} != {
                'renamed-first.txt': 'first', 'renamed-second.txt': 'second'}:
            raise ValueError('massren did not rename both files and preserve their contents')

    def smoke_markdownlint(self, relocated, prefix, home, env):
        good = Path(home) / 'markdownlint-clean.md'
        bad = Path(home) / 'markdownlint-bad.md'
        good.write_text('# Heading\n\nA short paragraph.\n')
        bad.write_text('#Broken\n\nA short paragraph.\n')
        command = (*prefix, str(relocated / 'bin/markdownlint'))
        invoke(*command, str(good), cwd=home, env=env, timeout=20)
        try:
            invoke(*command, str(bad), cwd=home, env=env, timeout=20)
        except subprocess.CalledProcessError as exc:
            if exc.returncode == 1 and 'MD018/no-missing-space-atx' in exc.stdout:
                return
            raise
        raise ValueError('markdownlint did not reject the malformed heading')

    def smoke_bash_language_server(self, relocated, prefix, home, env):
        fixture = Path(home) / 'smoke.sh'
        source = '#!/usr/bin/env bash\nworkbench_hello() {\n  echo hello\n}\n'
        fixture.write_text(source)
        command = (*prefix, str(relocated / 'bin/bash-language-server'), 'start')
        with tempfile.TemporaryFile() as errors:
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=errors, cwd=home, env=env) as server:
                buffer = bytearray()
                deadline = time.monotonic() + 25

                def send(method, params=None, request=None):
                    message = {'jsonrpc': '2.0', 'method': method}
                    if request is not None:
                        message['id'] = request
                    if params is not None:
                        message['params'] = params
                    body = json.dumps(message).encode()
                    server.stdin.write(f'Content-Length: {len(body)}\r\n\r\n'.encode() + body)
                    server.stdin.flush()

                def response(request):
                    while True:
                        end = buffer.find(b'\r\n\r\n')
                        if end >= 0:
                            header = re.search(rb'^Content-Length: (\d+)\r?$', buffer[:end], re.I | re.M)
                            if not header or int(header[1]) > 1024 * 1024:
                                raise ValueError('invalid Bash language server message length')
                            start = end + 4
                            stop = start + int(header[1])
                            if len(buffer) >= stop:
                                reply = json.loads(buffer[start:stop])
                                del buffer[:stop]
                                if reply.get('id') == request:
                                    if 'error' in reply:
                                        raise ValueError(f'Bash language server returned {reply["error"]}')
                                    return reply['result']
                                continue
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not select.select([server.stdout], [], [], remaining)[0]:
                            raise ValueError('Bash language server response timed out')
                        chunk = os.read(server.stdout.fileno(), 8192)
                        if not chunk:
                            raise ValueError('Bash language server exited before replying')
                        buffer.extend(chunk)

                try:
                    send('initialize', {'processId': os.getpid(), 'rootUri': Path(home).as_uri(),
                                        'capabilities': {}}, request=1)
                    if not response(1)['capabilities'].get('documentSymbolProvider'):
                        raise ValueError('Bash language server did not advertise document symbols')
                    send('initialized', {})
                    send('textDocument/didOpen', {'textDocument': {'uri': fixture.as_uri(), 'languageId': 'shellscript',
                                                                  'version': 1, 'text': source}})
                    send('textDocument/documentSymbol', {'textDocument': {'uri': fixture.as_uri()}}, request=2)
                    if not any(symbol.get('name') == 'workbench_hello' for symbol in response(2) or []):
                        raise ValueError('Bash language server did not find the fixture function')
                    send('shutdown', request=3)
                    response(3)
                    send('exit')
                    if server.wait(timeout=5) != 0:
                        raise ValueError('Bash language server did not shut down cleanly')
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    errors.seek(0)
                    raise ValueError(f'{exc}; stderr: {errors.read(8192).decode(errors="replace")}') from exc
                finally:
                    if server.poll() is None:
                        server.kill()

    def smoke_tmuxinator(self, relocated, prefix, home, env):
        config_home = Path(home) / '.config'
        configs = config_home / 'tmuxinator'
        configs.mkdir(parents=True)
        project = 'workbench-smoke'
        (configs / f'{project}.yml').write_text(
            f'name: {project}\nroot: {json.dumps(str(home))}\nattach: false\nwindows:\n'
            '  - check: echo workbench-tmuxinator-ok\n')
        output = invoke(*prefix, str(relocated / 'bin/tmuxinator'), 'debug', project,
                        cwd=home, env={**env, 'XDG_CONFIG_HOME': str(config_home)}, timeout=25)
        if not all(value in output for value in ('new-session', project, 'workbench-tmuxinator-ok')):
            raise ValueError('tmuxinator did not render the expected session and window commands')

    def smoke_ffmpeg(self, relocated, prefix, home, env):
        work = Path(home) / 'ffmpeg-smoke'
        work.mkdir()
        ffmpeg = (*prefix, str(relocated / 'bin/ffmpeg'), '-hide_banner', '-nostdin', '-v', 'error',
                  '-filter_threads', '1')
        probe = (*prefix, str(relocated / 'bin/ffprobe'), '-v', 'error', '-of', 'json')
        encoders = invoke(*ffmpeg, '-encoders', cwd=work, env=env, timeout=30)
        hwaccels = invoke(*ffmpeg, '-hwaccels', cwd=work, env=env, timeout=30)
        if not re.search(r'\bh264_nvenc\b', encoders) or 'cuda' not in hwaccels.splitlines():
            raise ValueError('FFmpeg lacks compiled NVENC or CUDA support')
        invoke(*ffmpeg, '-f', 'lavfi', '-i', 'testsrc2=size=96x64:rate=8:duration=1',
               '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=1',
               '-c:v', 'libvpx-vp9', '-threads', '1', '-c:a', 'libopus', 'roundtrip.webm',
               cwd=work, env=env, timeout=60)
        streams = json.loads(invoke(*probe, '-show_streams', 'roundtrip.webm', cwd=work, env=env,
                                    timeout=30))['streams']
        video = [(s['codec_name'], s['width'], s['height']) for s in streams if s['codec_type'] == 'video']
        audio = [(s['codec_name'], s['sample_rate']) for s in streams if s['codec_type'] == 'audio']
        if video != [('vp9', 96, 64)] or audio != [('opus', '48000')]:
            raise ValueError(f'unexpected WebM stream metadata: {video!r}, {audio!r}')
        invoke(*ffmpeg, '-threads', '1', '-i', 'roundtrip.webm', '-map', '0:v:0', '-f', 'rawvideo',
               '-pix_fmt', 'yuv420p', '-threads', '1', 'frames.yuv', '-map', '0:a:0', '-f', 's16le',
               'audio.pcm', cwd=work, env=env, timeout=60)
        if (work / 'frames.yuv').stat().st_size != 96 * 64 * 3 // 2 * 8:
            raise ValueError('FFmpeg did not decode all eight video frames')
        pcm = (work / 'audio.pcm').read_bytes()
        if len(pcm) != 48000 * 2 or not any(pcm):
            raise ValueError('FFmpeg did not decode one second of non-silent audio')
        # The same launcher must work with no NVIDIA driver or GPU.
        invoke(*prefix, str(relocated / 'bin/ffmpeg-h264'), 'roundtrip.webm', 'sample.mp4',
               cwd=work, env={**env, 'VWORKBENCH_FFMPEG_HWACCEL': 'off'}, timeout=60)
        streams = json.loads(invoke(*probe, '-show_streams', 'sample.mp4', cwd=work, env=env,
                                    timeout=30))['streams']
        if [s['codec_name'] for s in streams] != ['h264', 'aac']:
            raise ValueError('FFmpeg software fallback did not produce H.264 video and native AAC audio')
        invoke(*ffmpeg, '-i', 'sample.mp4', '-vn', '-c:a', 'libmp3lame', 'extracted.mp3',
               cwd=work, env=env, timeout=60)
        streams = json.loads(invoke(*probe, '-show_streams', 'extracted.mp3', cwd=work, env=env,
                                    timeout=30))['streams']
        if [(s['codec_type'], s['codec_name']) for s in streams] != [('audio', 'mp3')]:
            raise ValueError('FFmpeg did not extract MP3 audio from the MP4 fixture')

    def smoke_elixir(self, relocated, prefix, home, env):
        work = Path(home) / 'elixir-smoke'
        work.mkdir()
        env = {**env, 'MIX_HOME': str(work / 'mix-home'), 'HEX_HOME': str(work / 'hex-home'),
               'ERL_FLAGS': '+S 2:2 +SDcpu 1 +SDio 1'}
        bin_dir = relocated / 'bin'
        expected = str(relocated / 'runtime/erlang')
        version = self.data['versions']['elixir']
        otp = self.data['elixir_build']['otp_version']
        probe = ('IO.puts(System.version()); IO.puts(System.build_info().otp_release); '
                 'root = to_string(:code.root_dir()); IO.puts(root); '
                 'otp = to_string(:erlang.system_info(:otp_release)); '
                 'IO.puts(File.read!(Path.join([root, "releases", otp, "OTP_VERSION"])) |> String.trim())')
        actual = invoke(*prefix, str(bin_dir / 'elixir'), '-e', probe, cwd=work, env=env, timeout=45)
        if actual.splitlines() != [version, otp.split('.')[0], expected, otp]:
            raise ValueError(f'Elixir loaded an unexpected Elixir or Erlang runtime: {actual}')
        mix = (*prefix, str(bin_dir / 'mix'))
        invoke(*mix, 'new', 'vwb_elixir_gate', cwd=work, env=env, timeout=60)
        app = work / 'vwb_elixir_gate'
        (app / 'lib/vwb_elixir_gate.ex').write_text('''defmodule VwbElixirGate do
  require EEx
  EEx.function_from_string(:def, :hello, "Hello, <%= name %>!", [:name])
end
''')
        (app / 'test/vwb_elixir_gate_test.exs').write_text('''defmodule VwbElixirGateTest do
  use ExUnit.Case
  test "renders a compiled EEx template" do
    assert VwbElixirGate.hello("Workbench") == "Hello, Workbench!"
  end
end
''')
        test = invoke(*mix, 'test', '--no-color', cwd=app, env=env, timeout=120)
        actual = invoke(*mix, 'run', '-e', 'IO.puts(VwbElixirGate.hello("Workbench"))',
                        cwd=app, env={**env, 'MIX_ENV': 'test'}, timeout=60)
        if 'Result: 1 passed' not in test.splitlines() or actual.strip() != 'Hello, Workbench!':
            raise ValueError(f'unexpected offline Elixir project output: test={test!r}; run={actual!r}')
        invoke(*prefix, str(bin_dir / 'elixir'), '-e', '{:ok, _} = Application.ensure_all_started(:iex)',
               cwd=work, env=env, timeout=45)
        release_env = {**env, 'MIX_ENV': 'prod', 'RELEASE_DISTRIBUTION': 'none'}
        invoke(*mix, 'release', cwd=app, env=release_env, timeout=120)
        launch = app / '_build/prod/rel/vwb_elixir_gate/bin/vwb_elixir_gate'
        actual = invoke(*prefix, str(launch), 'eval', 'IO.puts(VwbElixirGate.hello("Release"))',
                        cwd=app, env=release_env, timeout=60)
        if actual.strip() != 'Hello, Release!':
            raise ValueError(f'unexpected Elixir release output: {actual!r}')

    def smoke_erlang(self, relocated, prefix, home, env):
        work = Path(home) / 'erlang-smoke'
        work.mkdir()
        (work / 'vwb_gate.erl').write_text('-module(vwb_gate).\n-export([digest/1]).\n'
                                          'digest(Data) -> crypto:hash(sha256, Data).\n')
        env = {**env, 'ERL_FLAGS': '+S 2:2 +SDcpu 1 +SDio 1'}
        actual_root = invoke(*prefix, str(relocated / 'bin/erl'), '-noshell', '-eval',
                             'io:put_chars(code:root_dir()), halt().', cwd=work, env=env, timeout=40)
        if actual_root != str(relocated / 'runtime/erlang'):
            raise ValueError(f'Erlang VM did not discover the relocated runtime: {actual_root}')
        invoke(*prefix, str(relocated / 'bin/erlc'), 'vwb_gate.erl', cwd=work, env=env, timeout=40)
        script = work / 'check.escript'
        script.write_text('''#!/usr/bin/env escript
main([Root, Expected]) ->
    Root = code:root_dir(),
    {ok, _} = application:ensure_all_started(ssl),
    true = lists:member('tlsv1.3', proplists:get_value(supported, ssl:versions())),
    Expected = binary_to_list(binary:encode_hex(vwb_gate:digest(<<"vWorkbench Erlang/OTP">>), lowercase)),
    io:format("erlang crypto and TLS ok~n").
''')
        digest = hashlib.sha256(b'vWorkbench Erlang/OTP').hexdigest()
        actual = invoke(*prefix, str(relocated / 'bin/escript'), str(script), str(relocated / 'runtime/erlang'),
                        digest, cwd=work, env=env, timeout=40)
        if actual.strip() != 'erlang crypto and TLS ok':
            raise ValueError('Erlang offline compile and runtime probe did not complete')

    def smoke_fortune(self, relocated, prefix, home, env):
        fixture = Path(home) / 'fortune-smoke'
        expected = 'The workbench can find its fortune after relocation.'
        fixture.write_text(expected + '\n')
        invoke(*prefix, str(relocated / 'bin/strfile'), str(fixture), cwd=home, env=env, timeout=20)
        fortune = (*prefix, str(relocated / 'bin/fortune'))
        if invoke(*fortune, str(fixture), cwd=home, env=env, timeout=20).strip() != expected:
            raise ValueError('fortune did not retrieve the indexed fixture')
        share = relocated / 'share/fortune'
        if {path.name for path in share.iterdir()} != {'moore', 'moore.dat'}:
            raise ValueError('unexpected bundled fortune database')
        if any((relocated / 'source' / name).exists() for name in ('fortune-mod', 'codelesscode')):
            raise ValueError('excluded upstream quote collections were staged')
        quotes = set(part.strip() for part in re.split(r'^%\r?$', (share / 'moore').read_text(), flags=re.M))
        quotes.discard('')
        if invoke(*fortune, cwd=home, env=env, timeout=20).strip() not in quotes:
            raise ValueError('default fortune did not come from the Alan Moore quotes')

    def smoke_ycm(self, relocated, prefix, home, env):
        work = Path(home) / 'ycm-smoke'
        work.mkdir()
        fixture = work / 'fixture.py'
        fixture.write_text('import pathlib\npathlib.PurePa\n')
        rc = work / 'vimrc'
        rc.write_text('''set nocompatible encoding=utf-8 virtualedit=onemore
filetype plugin on
let g:ycm_server_python_interpreter=$VWB_PYTHON
let g:ycm_use_clangd=0
execute 'set packpath^=' . fnameescape($VWB_PACK)
packadd YouCompleteMe
''')
        check = work / 'check.vim'
        check.write_text('''try
  call youcompleteme#Enable()
  for i in range(150)
    if py3eval('ycm_state.IsServerReady()') | break | endif
    sleep 100m
  endfor
  if !py3eval('ycm_state.IsServerReady()') | throw 'ycmd not ready' | endif
  let pid = py3eval('ycm_state.ServerPid()')
  if resolve('/proc/' .. pid .. '/exe') !=# $VWB_PYTHON_REAL | throw 'wrong ycmd Python' | endif
  call cursor(2, strlen(getline(2))+1)
  py3 ycm_state.SendCompletionRequest(force_semantic=True)
  for i in range(150)
    if py3eval('ycm_state.CompletionRequestReady()') | break | endif
    sleep 100m
  endfor
  if !py3eval('ycm_state.CompletionRequestReady()') | throw 'completion not ready' | endif
  let response = py3eval('ycm_state.GetCompletionResponse()')
  let words = map(copy(response.completions), 'v:val.word')
  call writefile(words, $VWB_OUTPUT)
  if index(words, 'PurePath') < 0 | throw 'no Jedi PurePath completion' | endif
catch
  call writefile([v:exception, v:throwpoint], $VWB_ERROR)
  cquit 1
endtry
qa!
''')
        # ycmd uses authenticated HTTP on loopback. Enable only lo inside an
        # isolated namespace, then drop ambient capabilities before starting Vim.
        loopback = work / 'loopback.py'
        loopback.write_text('''import ctypes, fcntl, os, pathlib, socket, struct, sys
lines = pathlib.Path('/proc/net/dev').read_text().splitlines()[2:]
if {line.split(':', 1)[0].strip() for line in lines} != {'lo'}:
    raise SystemExit('refusing to run ycmd smoke without network isolation')
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    fmt = '16sh22x'
    flags = struct.unpack(fmt, fcntl.ioctl(sock, 0x8913, struct.pack(fmt, b'lo', 0)))[1]
    if not flags & 1:
        fcntl.ioctl(sock, 0x8914, struct.pack(fmt, b'lo', flags | 1))
if ctypes.CDLL(None).prctl(47, 4, 0, 0, 0) != 0:
    raise SystemExit('failed to clear ambient capabilities')
os.execv(sys.argv[1], sys.argv[1:])
''')
        namespace = ['unshare', '--user', '--map-current-user', '--keep-caps', '--net', '--'] if prefix else []
        error = work / 'error'
        output = work / 'completion'
        env = {**env, 'VWB_PYTHON': str(relocated / 'bin/ycm-python'),
               'VWB_PYTHON_REAL': str((relocated / self.python_path).resolve()), 'VWB_PACK': str(relocated / 'vim'),
               'VWB_OUTPUT': str(output), 'VWB_ERROR': str(error), 'PYTHONDONTWRITEBYTECODE': '1'}
        try:
            invoke(*namespace, sys.executable, '-B', str(loopback), str(relocated / 'bin/vim'),
                   '-Nu', str(rc), '-n', '-i', 'NONE', '-es', '-V1', str(fixture), '-S', str(check),
                   cwd=work, env=env, timeout=50)
        except subprocess.CalledProcessError as exc:
            detail = error.read_text() if error.is_file() else exc.stdout
            raise ValueError(f'headless Vim/ycmd completion failed: {detail}') from exc
        if 'PurePath' not in output.read_text().splitlines():
            raise ValueError('headless Vim did not report the expected completion')

    def smoke(self):
        relocated = self.bundle / 'relocation test'
        self.stage.rename(relocated)
        with tempfile.TemporaryDirectory(prefix='vworkbench-smoke-') as home:
            env = {'HOME': home, 'PATH': '/usr/bin:/bin', 'LC_ALL': 'C.UTF-8', 'OPENAI_API_KEY': 'offline-test-placeholder'}
            current = Path(home) / '.local/share/vworkbench/current'
            current.parent.mkdir(parents=True)
            current.symlink_to(relocated, target_is_directory=True)
            prefix = offline_prefix()
            try:
                invoke(*prefix, '/usr/bin/true', cwd=home, env=env)
                for command in [*ARTIFACTS, *PROFILES.values(), 'pi', 'vim']:
                    path = relocated / 'bin' / command
                    if command == 'imageocr' or not path.is_file():
                        continue
                    flags = ['version'] if command == 'hugo' else ['--version']
                    self.attempt(f'smoke/{command}', lambda p=path, f=flags:
                                 invoke(*prefix, str(p), *f, cwd=home, env=env, timeout=40))
                    if f'smoke/{command}' not in self.failures:
                        self.smoke_passes.append(command)
                if 'fzf' in self.spec['components']:
                    def fzf_filter():
                        result = invoke(*prefix, str(relocated / 'bin/fzf'), '--filter', '^chosen$',
                                        cwd=home, env=env, stdin='wrong\nchosen\nother\n', timeout=20)
                        if result.strip() != 'chosen':
                            raise ValueError('fzf returned an unexpected filter result')
                    self.attempt('smoke/fzf', fzf_filter)
                    if 'smoke/fzf' not in self.failures:
                        self.smoke_passes.append('fzf')
                if 'massren' in self.spec['components']:
                    self.attempt('smoke/massren', lambda: self.smoke_massren(relocated, prefix, home, env))
                    if 'smoke/massren' not in self.failures:
                        self.smoke_passes.append('massren')
                if 'write-good' in self.spec['components']:
                    def lint_markdown():
                        fixture = Path(home) / 'write-good.md'
                        fixture.write_text('This is very good.\n')
                        try:
                            invoke(*prefix, str(relocated / 'bin/write-good'), '--parse', str(fixture),
                                   cwd=home, env=env, timeout=20)
                        except subprocess.CalledProcessError as exc:
                            if exc.returncode == 255 and ':1:8:"very" is a weasel word' in exc.stdout:
                                return
                            raise
                        raise ValueError('write-good did not flag the fixture')
                    self.attempt('smoke/write-good', lint_markdown)
                    if 'smoke/write-good' not in self.failures:
                        self.smoke_passes.append('write-good')
                if 'markdownlint-cli' in self.spec['components']:
                    self.attempt('smoke/markdownlint', lambda: self.smoke_markdownlint(relocated, prefix, home, env))
                    if 'smoke/markdownlint' not in self.failures:
                        self.smoke_passes.append('markdownlint')
                if 'bash-language-server' in self.spec['components']:
                    self.attempt('smoke/bash-language-server',
                                 lambda: self.smoke_bash_language_server(relocated, prefix, home, env))
                    if 'smoke/bash-language-server' not in self.failures:
                        self.smoke_passes.append('bash-language-server')
                if 'tmuxinator' in self.spec['components']:
                    self.attempt('smoke/tmuxinator', lambda: self.smoke_tmuxinator(relocated, prefix, home, env))
                    if 'smoke/tmuxinator' not in self.failures:
                        self.smoke_passes.append('tmuxinator')
                if 'ffmpeg' in self.spec['components']:
                    self.attempt('smoke/ffmpeg', lambda: self.smoke_ffmpeg(relocated, prefix, home, env))
                    if 'smoke/ffmpeg' not in self.failures:
                        self.smoke_passes.append('ffmpeg')
                if 'elixir' in self.spec['components']:
                    self.attempt('smoke/elixir', lambda: self.smoke_elixir(relocated, prefix, home, env))
                    if 'smoke/elixir' not in self.failures:
                        self.smoke_passes.append('elixir')
                if 'erlang' in self.spec['components']:
                    self.attempt('smoke/erlang', lambda: self.smoke_erlang(relocated, prefix, home, env))
                    if 'smoke/erlang' not in self.failures:
                        self.smoke_passes.append('erlang')
                if 'fortune-mod' in self.spec['components']:
                    self.attempt('smoke/fortune', lambda: self.smoke_fortune(relocated, prefix, home, env))
                    if 'smoke/fortune' not in self.failures:
                        self.smoke_passes.append('fortune')
                if (relocated / 'bin/imageocr').is_file():
                    # Full OCR also needs the signed Tesseract RPMs on the target.
                    self.attempt('smoke/ocr-imports', lambda: invoke(
                        *prefix, str(relocated / self.python_path), '-IB', '-c',
                        'import site,sys; site.addsitedir(sys.argv[1]); import PIL, pytesseract',
                        str(relocated / 'python-tools/ocr'), cwd=home, env=env, timeout=20))
                    if 'smoke/ocr-imports' not in self.failures:
                        self.smoke_passes.append('ocr-imports')
                if {'vim', 'youcompleteme-build'} <= self.spec['components'].keys():
                    self.attempt('smoke/ycm', lambda: self.smoke_ycm(relocated, prefix, home, env))
                    if 'smoke/ycm' not in self.failures:
                        self.smoke_passes.append('ycm')
            finally:
                relocated.rename(self.stage)

    def finish(self):
        missing = sorted((set(self.policy['components']) | {f'git/{key}' for key in self.policy['git']}) - self.spec['components'].keys())
        commands = [name for name in self.policy['commands'] if not os.access(self.stage / 'bin' / name, os.X_OK)]
        dirs = [name for name in self.policy['payload_dirs'] if not (self.stage / name).is_dir()]
        complete = not (missing or commands or dirs or self.failures)
        suffix = '' if complete else '.partial'
        self.spec['payload'] = f'payload{suffix}.tar'
        self.spec['sbom'] = f'sbom{suffix}.cdx.json'
        with timed('package/payload', self.timings):
            with PortableTar.open(self.bundle / self.spec['payload'], 'x') as archive:
                for path in sorted(self.stage.iterdir()):
                    archive.add(path, arcname=path.name)
        with timed('package/validate-archive', self.timings):
            with tarfile.open(self.bundle / self.spec['payload']) as archive:
                tar_members(archive)
        bom = {'bomFormat': 'CycloneDX', 'specVersion': '1.5', 'version': 1,
               'metadata': {'properties': [{'name': 'vworkbench:coverage', 'value': 'complete' if complete else 'partial'}]},
               'components': sorted(self.components, key=lambda item: item['bom-ref'])}
        if self.dependencies:
            bom['dependencies'] = sorted(self.dependencies, key=lambda item: item['ref'])
        with timed('package/metadata', self.timings):
            write_json(bom, self.bundle / self.spec['sbom'])
            write_json(self.spec, self.bundle / f'deployment{suffix}.json')
        write_json({'complete': complete, 'missing_components': missing, 'missing_commands': commands,
                            'missing_directories': dirs, 'failures': self.failures, 'offline_smoke_passes': self.smoke_passes,
                            'built_receipts': len(self.spec['components']), 'sbom_entries': len(self.components),
                            'timings': self.timings},
                           self.bundle / 'build-report.json')
        print(f'{"Complete" if complete else "Partial"} build: {self.bundle / "build-report.json"}', flush=True)
        if complete:
            media = self.spec['target_media']
            docker, iso = media['docker_base'], media['bare_metal']
            print(f"Docker base ({docker['platform']}): {docker['image']}\n"
                  f"  Platform manifest: {docker['platform_manifest']}\n"
                  f"Bare-metal ISO: {iso['iso_url']}\n"
                  f"  SHA-256: {iso['sha256']}\n"
                  "Provision the bundle's locked host inventory before deploying.", flush=True)
        return 0 if complete else 2


def build_payload(build):
    build.attempt('cpython+uv', build.prepare_python)
    if hasattr(build, 'uv'):
        for name, command in PROFILES.items():
            build.attempt(name, lambda n=name, c=command: build.python_profile(n, c))
    for name in ARTIFACTS:
        if name in build.data['artifacts']:
            build.attempt(name, lambda n=name: build.artifact(n))
    with timed('git-sources', build.timings):
        build.git_sources()
    if 'git/fzf' in build.spec['components']:
        build.attempt('fzf', build.build_fzf)
    if 'massren' in build.data.get('go_builds', {}):
        build.attempt('massren', build.build_massren)
    if build.data.get('npm_builds'):
        build.attempt('node-runtime', build.prepare_node)
        if hasattr(build, 'npm'):
            for name in sorted(build.data['npm_builds']):
                build.attempt(name, lambda n=name: build.build_npm_app(n))
    if 'tmuxinator' in build.data.get('gem_builds', {}):
        build.attempt('tmuxinator', build.build_tmuxinator)
    if 'ffmpeg_build' in build.data:
        build.attempt('ffmpeg', build.build_ffmpeg)
    if 'erlang_build' in build.data:
        build.attempt('erlang', build.build_erlang)
    if 'elixir_build' in build.data:
        build.attempt('elixir', build.build_elixir)
    if 'fortune_build' in build.data:
        build.attempt('fortune-mod', build.build_fortune)
    if 'git/vim-YouCompleteMe' in build.spec['components'] and 'cpython' in build.spec['components']:
        build.attempt('youcompleteme-build', build.build_ycm)
    if 'git/vim-editor' in build.spec['components']:
        build.attempt('vim', build.build_vim)
    build.attempt('offline-smoke', build.smoke)
    return build.finish()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, nargs='?',
                        help='output directory (default: a fresh directory under ./.payload-builds)')
    parser.add_argument('base', nargs='?',
                        help='locked base inventory (default: the current build host)')
    parser.add_argument('result', nargs='?',
                        help='locked result inventory (default: same as base)')
    args = parser.parse_args(argv)
    data = deploy_lock.read_lock()
    base = args.base
    if base is None:
        state = local_build_state(data)
        base = 'local'
        data = {**data, 'platform_bases': {base: state}}
    result = base if args.result is None else args.result
    bundle = args.bundle
    if bundle is None:
        output = Path.cwd() / '.payload-builds'
        output.mkdir(exist_ok=True)
        bundle = Path(tempfile.mkdtemp(prefix='build-', dir=output))
    print(f'Building locked payload at {bundle.resolve()}', flush=True)
    build = Build(bundle, base, result, data=data)
    if args.base is None:
        # Keep the specification sealable without writing a named inventory to the lock.
        build.spec.update(base=state, result=state)
    return build_payload(build)


def cli():
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f'payload builder: {exc}')
