#!/usr/bin/env python3
"""Build a local deployment on demand, or seal and replay a prebuilt release."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'deploy.versions.yaml'
BUILD_PATH = '/usr/bin:/bin'
RPM_FORMAT = '%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n'
IDENT = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*')
DIGEST = re.compile(r'[0-9a-f]{64}')
DOTFILES = {
    '.vimrc': '.vimrc', '.zshrc': '.zshrc', '.zshenv': '.zshenv',
    '.p10k.zsh': '.p10k.zsh', '.tmux.conf': '.tmux.conf',
    '.config/tmuxinator/development.yml': '.tmuxinator.development.yml',
}
PAYLOAD_LINKS = {'.oh-my-zsh': 'oh-my-zsh'}


def run(*args):
    return subprocess.check_output(args, text=True, timeout=90, env=dict(os.environ, LC_ALL='C'))


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate key: {key}')
            result[key] = value
        return result
    return json.loads(path.read_text(), object_pairs_hook=unique)


def write_json(data, target=None):
    content = json.dumps(data, indent=2, sort_keys=True) + '\n'
    if target is None:
        sys.stdout.write(content)
        return
    with tempfile.NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(content)
            f.close()
            temp.chmod(0o644)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)


def platform():
    release = dict(line.rstrip().split('=', 1) for line in Path('/etc/os-release').read_text().splitlines()
                   if '=' in line and not line.startswith('#'))
    return {'os': release['ID'].strip('"'), 'version': release['VERSION_ID'].strip('"'),
            'arch': os.uname().machine}


def rpm_rows(*args):
    return sorted(run('rpm', *args, '--qf', RPM_FORMAT).splitlines())


def baseline():
    state = {'platform': platform(), 'rpm': rpm_rows('-qa'), 'snaps': {}, 'flatpaks': {}}
    if shutil.which('snap'):
        for line in run('snap', 'list').splitlines()[1:]:
            name, version, revision, *_ = line.split()
            state['snaps'][name] = {'version': version, 'revision': revision}
    if shutil.which('flatpak'):
        for ref in run('flatpak', '--system', 'list', '--columns=ref').splitlines():
            if ref:
                canonical = run('flatpak', '--system', 'info', '--show-ref', ref).strip()
                state['flatpaks'][canonical] = run('flatpak', '--system', 'info', '--show-commit', canonical).strip()
    return state


def relative(value):
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or '..' in path.parts or '\\' in value:
        raise ValueError(f'unsafe relative path: {value!r}')
    return path


def regular(root, value):
    path = root / relative(value)
    if path.resolve() != path or not path.is_file():
        raise ValueError(f'missing regular bundle file or symlink in path: {path}')
    return path


def sha(path):
    result = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def tar_members(archive):
    members = {}
    for entry in archive:
        if entry.isdir() and entry.name in ('.', './'):
            continue
        name = relative(entry.name)
        if name in members or not (entry.isfile() or entry.isdir() or entry.issym()):
            raise ValueError(f'unsupported or duplicate tar member: {entry.name}')
        if entry.issym():
            target = PurePosixPath(entry.linkname)
            depth = len(name.parent.parts)
            if target.is_absolute() or not target.parts:
                raise ValueError(f'unsafe tar symlink: {entry.name}')
            for part in target.parts:
                depth += -1 if part == '..' else 1
                if depth < 0:
                    raise ValueError(f'tar link escapes release: {entry.name}')
        members[name] = entry
    for name in members:
        if any(p in members and not members[p].isdir() for p in name.parents):
            raise ValueError(f'tar member beneath a file or symlink: {name}')
    return members


def validate_payload(archive, record, policy, dest=None, links=None):
    links = PAYLOAD_LINKS if links is None else links
    with tarfile.open(archive, 'r:*') as reader:
        members = tar_members(reader)
        if 'fortune-mod' in policy.get('components', ()):
            databases = PurePosixPath('share/fortune')
            expected = {databases / 'moore', databases / 'moore.dat'}
            if ({name for name in members if databases in name.parents} != expected
                    or not all(members[name].isfile() for name in expected)):
                raise ValueError('fortune payload must contain only the Alan Moore quote database and index')
            excluded = {PurePosixPath('source/fortune-mod'), PurePosixPath('source/codelesscode')}
            if any(name in excluded or excluded.intersection(name.parents) for name in members):
                raise ValueError('fortune payload contains excluded upstream quote sources')
        for dirname in set(links.values()).union(policy.get('payload_dirs', ())):
            directory = PurePosixPath(dirname)
            if directory not in members or not members[directory].isdir():
                raise ValueError(f'payload needs directory {dirname}')
        for tool, receipt in record['components'].items():
            path = relative(receipt['path'])
            if path not in members:
                raise ValueError(f'{tool}: receipt path not in archive: {path}')
        for command in policy['commands']:
            path = PurePosixPath('bin', command)
            if path not in members or not (members[path].isreg() and members[path].mode & 0o111 or members[path].issym()):
                raise ValueError(f'payload lacks executable {path}')
        if dest is None:
            return
        dest.mkdir(mode=0o700)
        dest.chmod(0o700)
        directories = {parent for path in members for parent in path.parents if parent != PurePosixPath('.')}
        directories.update(path for path, entry in members.items() if entry.isdir())
        for directory in sorted(directories, key=lambda p: (len(p.parts), p)):
            target = dest / directory
            target.mkdir(mode=0o755)
            # Directory permissions must not depend on Docker's or the caller's umask.
            target.chmod(0o755)
        for path, entry in members.items():
            target = dest / path
            if entry.isreg():
                with target.open('xb') as output, reader.extractfile(entry) as source:
                    shutil.copyfileobj(source, output)
                target.chmod(entry.mode & 0o755)
        for path, entry in members.items():
            if entry.issym():
                (dest / path).symlink_to(entry.linkname)
        for path, entry in members.items():
            if entry.issym() and not (dest / path).resolve().is_relative_to(dest.resolve()):
                raise ValueError(f'tar link chain escapes release: {path}')
        for command in policy['commands']:
            if not (dest / 'bin' / command).is_file() or not os.access(dest / 'bin' / command, os.X_OK):
                raise ValueError(f'invalid or broken executable after extraction: {command}')


def expected_version(data, name):
    if name in data['versions']:
        return data['versions'][name]
    for root in data.get('python', {}).get(name, {}).get('roots', []):
        matched = re.fullmatch(re.escape(name) + r'(?:\[[^]]+\])?==(.+)', root)
        if matched:
            return matched[1]
    return None


def validate_target_states(before, after, data):
    policy = data['full_policy']
    for state in (before, after):
        if not state['rpm'] or state['platform']['os'] != policy['os'] or state['platform']['arch'] != policy['arch']:
            raise ValueError('unsupported or empty platform baseline')
        if any(not DIGEST.fullmatch(commit) for commit in state['flatpaks'].values()):
            raise ValueError('Flatpak baseline must use full OSTree commits')
    for key in ('platform', 'snaps', 'flatpaks'):
        if before[key] != after[key]:
            raise ValueError(f'{key} changes must be provisioned in the sealed base, not by deployment')
    for ref in policy['base_flatpaks']:
        if ref not in before['flatpaks']:
            raise ValueError(f'platform baseline lacks Flatpak {ref}')
    result_names = {row.split('\t', 1)[0] for row in after['rpm']}
    missing_rpm = set(policy.get('base_rpms', ())).difference(result_names)
    if missing_rpm:
        raise ValueError('locked result lacks required RPMs: ' + ', '.join(sorted(missing_rpm)))
    for component, lock_key, label in (('erlang', 'erlang_build', 'Erlang'), ('ffmpeg', 'ffmpeg_build', 'FFmpeg'),
                                       ('youcompleteme-build', 'ycm_build', 'YouCompleteMe')):
        if component in policy.get('components', ()):
            required = set(data.get(lock_key, {}).get('runtime_rpms', ()))
            missing = required.difference(after['rpm'])
            if missing:
                raise ValueError(f'locked result lacks exact {label} runtime RPMs: ' + ', '.join(sorted(missing)))


def validate_build_prerequisites(state, data):
    """Check the local builder's RPM database and tools before staging anything."""
    policy = data['full_policy']
    missing_tools = [name for name in policy.get('build_commands', ())
                     if not shutil.which(name, path=BUILD_PATH)]
    installed = {}
    for row in state['rpm']:
        name, _, arch = row.split('\t')
        installed.setdefault((name, arch), set()).add(row)
    names = {name for name, arch in installed if arch in ('noarch', state['platform']['arch'])}
    missing_names = sorted((set(policy.get('build_rpms', ())) | set(policy.get('base_rpms', ())))
                           - names)

    # Reuse the exact pins that the individual build steps enforce.
    exact = set()
    for key, fields in (
        ('erlang_build', ('rpms', 'runtime_rpms')),
        ('ffmpeg_build', ('build_rpms', 'runtime_rpms')),
        ('ycm_build', ('build_rpms', 'runtime_rpms')),
        ('fortune_build', ('rpms',)),
    ):
        for field in fields:
            exact.update(data.get(key, {}).get(field, ()))
    for config in data.get('go_builds', {}).values():
        exact.update(config.get('toolchain_rpms', ()))
        exact.update(config.get('native_rpms', ()))
    for config in data.get('gem_builds', {}).values():
        exact.update(config.get('rpm', ()))

    mismatches = []
    for row in sorted(exact):
        name, evr, arch = row.split('\t')
        actual = installed.get((name, arch), set())
        if actual != {row}:
            found = ', '.join(item.replace('\t', ' ') for item in sorted(actual)) or 'not installed'
            mismatches.append(f'{name} {evr} {arch} (found: {found})')
    problems = []
    if missing_tools:
        problems.append(f'missing commands in {BUILD_PATH}: ' + ', '.join(sorted(missing_tools)))
    if missing_names:
        problems.append('missing required RPMs: ' + ', '.join(missing_names))
    if mismatches:
        problems.append('exact RPMs missing or mismatched:\n    ' + '\n    '.join(mismatches))
    if problems:
        raise ValueError('local build prerequisites are not met:\n  ' + '\n  '.join(problems) +
                         '\nProvision the required packages from trusted sources, or use the documented Docker build.')


def target_media(data, platform):
    key = '{os}-{version}-{arch}'.format(**platform)
    docker = data.get('docker', {}).get(key)
    iso = data.get('bare_metal', {}).get(key)
    if not docker or not iso:
        raise ValueError(f'no pinned Docker base image and bare-metal ISO for {key}')
    image = {field: docker[field] for field in ('image', 'platform', 'platform_manifest', 'image_id')}
    if (docker['version'] != platform['version']
            or not re.fullmatch(r'[^@]+@sha256:[0-9a-f]{64}', image['image'])
            or any(not re.fullmatch(r'sha256:[0-9a-f]{64}', image[field])
                   for field in ('platform_manifest', 'image_id'))):
        raise ValueError(f'invalid Docker image pin for {key}')
    if not re.fullmatch(r'https://[^?#]+\.iso', iso['iso_url']) or not DIGEST.fullmatch(iso['sha256']):
        raise ValueError(f'invalid bare-metal ISO pin for {key}')
    return {'platform': dict(platform), 'docker_base': image,
            'bare_metal': {field: iso[field] for field in ('iso_url', 'sha256')}}


def validate_record(record, data):
    validate_target_states(record['base'], record['result'], data)
    policy = data['full_policy']
    before, after = record['base'], record['result']
    native = record['rpms']
    if len({row['identity'] for row in native}) != len(native):
        raise ValueError('duplicate RPM identity')
    if not set(after['rpm']).difference(before['rpm']).issubset({row['identity'] for row in native}):
        raise ValueError('result RPMs contain changes not supplied by the bundle')
    if any(row['identity'] not in after['rpm'] for row in native):
        raise ValueError('every RPM payload must appear in the locked result')
    if sorted(before['rpm']) != sorted(after['rpm']) and not native:
        raise ValueError('RPM changes require offline artifacts')
    components = record['components']
    desktop = {name for stage in data.get('desktop_extras', {}).values() for name in stage['apps']}
    if desktop.intersection(components):
        raise ValueError('desktop extras do not belong in the core payload')
    required = set(policy['components']) | {f'git/{name}' for name in policy['git']}
    if required.difference(components):
        raise ValueError('missing full-release component receipts: ' + ', '.join(sorted(required.difference(components))))
    for name, item in components.items():
        relative(item['path'])
        version = item.get('version')
        commit = item.get('commit')
        pinned = expected_version(data, name)
        if pinned is not None and version != pinned:
            raise ValueError(f'{name}: component version disagrees with deploy.versions.yaml')
        if name.startswith('git/') and commit != data['git'][name[4:]]['commit']:
            raise ValueError(f'{name}: component commit disagrees with deploy.versions.yaml')
        if not ((commit and re.fullmatch(r'[0-9a-f]{40}', commit)) or
                (version and re.fullmatch(r'v?\d[0-9A-Za-z.+:_-]*', version) and
                 not version.lower().endswith(('latest', 'stable', 'head', 'main', 'master')))):
            raise ValueError(f'{name}: receipt needs an exact version or commit')


def software_inventory(path):
    bom = read_json(path)
    if bom.get('bomFormat') != 'CycloneDX' or not bom.get('components'):
        raise ValueError('supply a nonempty CycloneDX SBOM for the staged payload')
    if any(item.get('name') == 'vworkbench:coverage' and item.get('value') == 'partial'
           for item in bom.get('metadata', {}).get('properties', [])):
        raise ValueError('cannot seal an SBOM marked as partial')
    rows = []
    pending = list(bom['components'])
    while pending:
        item = pending.pop()
        pending.extend(item.get('components', []))
        version = item.get('version')
        if (not isinstance(version, str) or not re.fullmatch(r'[0-9A-Za-z][0-9A-Za-z._+:-]*', version)
                or version.lower() in ('latest', 'stable', 'head', 'main', 'master', 'unknown', 'none', 'unversioned')):
            raise ValueError(f'SBOM component has no exact version: {item.get("name")}')
        rows.append({'name': item['name'], 'version': version, 'purl': item.get('purl', '')})
    return sorted(rows, key=lambda row: (row['name'], row['version'], row['purl']))


def make_spec(data, base_name, result_name):
    policy = data['full_policy']
    components = {}
    for name in policy['components']:
        components[name] = {'version': expected_version(data, name), 'path': f'components/{name}'}
    for name in policy['git']:
        components[f'git/{name}'] = {'commit': data['git'][name]['commit'], 'path': f'components/git/{name}'}
    for name in (base_name, result_name):
        if name not in data['platform_bases']:
            raise ValueError(f'unknown captured platform baseline: {name}')
    before, after = (data['platform_bases'][name]['platform'] for name in (base_name, result_name))
    if before != after:
        raise ValueError('base and result must use the same target platform')
    return {'base': base_name, 'result': result_name, 'components': components,
            'target_media': target_media(data, after),
            'rpms': [], 'payload': 'payload.tar', 'sbom': 'sbom.cdx.json'}


def stage_rpms(root, before, after):
    """Acquire only the exact added RPMs from the already captured inventories."""
    if before['platform'] != after['platform'] or platform() != after['platform']:
        raise ValueError('stage RPMs on the locked target OS version and architecture')
    wanted = sorted(set(after['rpm']).difference(before['rpm']))
    if not wanted:
        return []
    root.mkdir(parents=True, exist_ok=True)
    destination = root / 'rpms'
    if os.path.lexists(destination):
        raise ValueError(f'RPM staging directory already exists: {destination}')
    with tempfile.TemporaryDirectory(prefix='.rpm-download-', dir=root) as temp:
        staging = Path(temp) / 'rpms'
        staging.mkdir()
        for row in wanted:
            name, version_release, arch = row.split('\t')
            # No --resolve: every transitive addition must be in the captured result.
            subprocess.run(['dnf', 'download', '--destdir', str(staging), '--',
                            f'{name}-{version_release}.{arch}'], check=True)
        found = {}
        for path in staging.iterdir():
            if path.suffix != '.rpm' or path.is_symlink() or not path.is_file():
                raise ValueError(f'unexpected file returned by RPM acquisition: {path.name}')
            identity, = rpm_rows('-qp', str(path))
            verify_rpm(path, identity)
            if identity in found:
                raise ValueError(f'duplicate package acquired: {identity}')
            found[identity] = f'rpms/{path.name}'
        if set(found) != set(wanted):
            raise ValueError('acquisition did not return exactly the captured RPM additions')
        subprocess.run(['mv', '-nT', '--', str(staging), str(destination)], check=True)
        if staging.exists():
            raise ValueError('RPM destination appeared during acquisition')
        return [found[identity] for identity in wanted]


def verify_rpm(path, identity):
    if rpm_rows('-qp', str(path)) != [identity]:
        raise ValueError(f'bundle RPM NEVRA mismatch: {path}')
    signature = run('rpmkeys', '--checksig', str(path))
    if 'signatures OK' not in signature:
        raise ValueError(f'bundle RPM must have a trusted signature: {path}')


def seal(root, data):
    if not (root / 'deployment.json').exists() and (root / 'deployment.partial.json').is_file():
        raise ValueError('cannot seal a partial payload build; see build-report.json')
    spec = read_json(root / 'deployment.json')
    record = {k: spec[k] for k in ('base', 'result', 'components')}
    for key in ('base', 'result'):
        if isinstance(record[key], str):
            record[key] = data['platform_bases'][record[key]]
    if 'target_media' in spec:
        media = target_media(data, record['result']['platform'])
        if spec['target_media'] != media:
            raise ValueError('bundle target media disagrees with deploy.versions.yaml')
        record['target_media'] = media
    record['rpms'] = []
    for path in spec['rpms']:
        rpm = regular(root, path)
        identity, = rpm_rows('-qp', str(rpm))
        verify_rpm(rpm, identity)
        record['rpms'].append({'path': path, 'sha256': sha(rpm), 'identity': identity})
    payload = regular(root, spec['payload'])
    record['payload'] = {'path': spec['payload'], 'sha256': sha(payload)}
    sbom = regular(root, spec['sbom'])
    record['software'] = software_inventory(sbom)
    record['sbom'] = {'path': spec['sbom'], 'sha256': sha(sbom)}
    validate_record(record, data)
    validate_payload(payload, record, data['full_policy'])
    return record


def same_state(a, b):
    return all(a[key] == b[key] for key in ('platform', 'snaps', 'flatpaks')) and sorted(a['rpm']) == sorted(b['rpm'])


def state_differences(actual, expected):
    """Summarize actionable inventory changes without dumping the full RPM DB."""
    differences = []
    if actual['platform'] != expected['platform']:
        differences.append(f'platform is {actual["platform"]}, expected {expected["platform"]}')
    for label, source, wanted in (('missing RPMs', expected['rpm'], actual['rpm']),
                                  ('unexpected RPMs', actual['rpm'], expected['rpm'])):
        rows = sorted(set(source) - set(wanted))
        if rows:
            sample = ', '.join(row.replace('\t', ' ') for row in rows[:4])
            more = ', …' if len(rows) > 4 else ''
            differences.append(f'{len(rows)} {label} ({sample}{more})')
    for key, name in (('snaps', 'Snap'), ('flatpaks', 'system Flatpak')):
        if actual[key] != expected[key]:
            differences.append(f'{name} inventory differs')
    return '; '.join(differences) or 'none'


def prepare(root, record, data, temp):
    validate_record(record, data)
    files = []
    entries = [record['payload'], record['sbom'], *record['rpms']]
    for index, entry in enumerate(entries):
        source = regular(root, entry['path'])
        target = temp / f'{index}-{source.name}'
        shutil.copyfile(source, target)
        if not DIGEST.fullmatch(entry['sha256']) or sha(target) != entry['sha256']:
            raise ValueError(f'bundle SHA-256 mismatch: {source}')
        if 'identity' in entry:
            verify_rpm(target, entry['identity'])
        files.append(target)
    if software_inventory(files[1]) != record['software']:
        raise ValueError('SBOM inventory differs from the locked versions')
    release = temp / 'release'
    validate_payload(files[0], record, data['full_policy'], release)
    return release, files[2:]


def tree_state(root):
    result = {}
    for path in root.rglob('*'):
        rel = path.relative_to(root)
        if path.is_symlink():
            result[rel] = ('link', os.readlink(path))
        elif path.is_file():
            result[rel] = ('file', sha(path), path.stat().st_mode & 0o777)
        elif path.is_dir():
            result[rel] = ('directory',)
        else:
            raise ValueError(f'unexpected installed file type: {path}')
    return result


def make_home_directories(home, directory):
    parent = home
    for part in directory.relative_to(home).parts:
        parent /= part
        try:
            parent.mkdir(mode=0o700)
        except FileExistsError:
            if parent.is_symlink() or not parent.is_dir():
                raise ValueError(f'refusing non-directory or symlinked destination: {parent}')


def apply(name, root, data, check):
    record = data.get('full_deployments', {}).get(name)
    if record is None:
        raise ValueError(f'no sealed full profile {name}; see README Dependency lock and run seal-full')
    tracked = baseline()
    current_is_result = same_state(tracked, record['result'])
    if not current_is_result and not same_state(tracked, record['base']):
        raise ValueError('host is neither the locked base nor the locked RPM result\n'
                         f'  base: {state_differences(tracked, record["base"])}\n'
                         f'  result: {state_differences(tracked, record["result"])}')
    home = Path.home().resolve()
    shared = home / '.local/share/vworkbench'
    links = {home / path: ROOT / source for path, source in DOTFILES.items()}
    links.update({home / path: shared / 'current' / source for path, source in PAYLOAD_LINKS.items()})
    for path, expected in links.items():
        if path.parent.resolve() != path.parent:
            raise ValueError(f'refusing symlinked destination parent: {path.parent}')
        if os.path.lexists(path) and (not path.is_symlink() or Path(os.readlink(path)) != expected):
            raise ValueError(f'unmanaged configuration would be overwritten: {path}')
    current = shared / 'current'
    releases = shared / 'releases'
    if os.path.lexists(current) and (not current.is_symlink() or current.resolve().parent != releases):
        raise ValueError(f'unmanaged release pointer: {current}')
    if shared.resolve() != shared or releases.resolve() != releases:
        raise ValueError('symlinked vWorkbench deployment directory')
    with tempfile.TemporaryDirectory(prefix='.vworkbench-full-', dir=shared if shared.is_dir() else home) as work:
        temp = Path(work)
        release, packages = prepare(root, record, data, temp)
        release_id = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
        dest = releases / release_id
        exists = os.path.lexists(dest)
        if exists:
            if dest.is_symlink() or not dest.is_dir():
                raise ValueError(f'existing release differs from sealed artifacts: {dest} (not a real directory)')
            installed, sealed = tree_state(dest), tree_state(release)
            if installed != sealed:
                differences = []
                for label, paths in (
                    ('extra', installed.keys() - sealed.keys()),
                    ('missing', sealed.keys() - installed.keys()),
                    ('changed', {path for path in installed.keys() & sealed.keys() if installed[path] != sealed[path]}),
                ):
                    if paths:
                        sample = ', '.join(repr(str(path)) for path in sorted(paths)[:3])
                        differences.append(f'{len(paths)} {label}: {sample}')
                raise ValueError(f'existing release differs from sealed artifacts: {dest}\n  ' + '; '.join(differences))
        if check:
            print(f'{name}: all artifacts and baseline verified; nothing installed')
            return
        if os.geteuid() == 0:
            raise ValueError('run full deployment as the target user, not as root')
        if not current_is_result:
            cmd = ['sudo', 'unshare', '--net', '--', 'rpm', '--upgrade', '--replacepkgs']
            files = [str(path) for path in packages]
            subprocess.run([*cmd, '--test', *files], check=True)
            subprocess.run([*cmd, *files], check=True)
        after = baseline()
        if not same_state(after, record['result']):
            raise ValueError('host state differs from the locked result; release not activated\n'
                             f'  {state_differences(after, record["result"])}')
        make_home_directories(home, releases)
        if not exists:
            release.rename(dest)
        pointer = temp / 'current'
        pointer.symlink_to(dest)
        os.replace(pointer, current)
        for path, source in links.items():
            make_home_directories(home, path.parent)
            if not os.path.lexists(path):
                path.symlink_to(source)
        print(f'{name}: installed from sealed bundle at {dest}')


def local_build_state(data):
    """Capture a build-ready host as both target states, without changing it."""
    if data['schema'] != 1:
        raise ValueError('unsupported lock schema')
    host = platform()
    policy = data['full_policy']
    if any(host[key] != policy[key] for key in ('os', 'arch')):
        raise ValueError(f'unsupported host for a local build: {host["os"]} {host["arch"]}; '
                         'see README for the Docker build')
    state = baseline()
    target_media(data, state['platform'])
    validate_build_prerequisites(state, data)
    validate_target_states(state, state, data)
    return state


def auto_deploy(data):
    if os.geteuid() == 0:
        raise ValueError('run deployment as the target user, not as root')
    name = 'local'
    home = Path.home().resolve()
    shared = home / '.local/share/vworkbench'
    bundle = shared / 'bundle'
    seal_path = shared / 'local-deployment.json'
    if shared.resolve() != shared or bundle.is_symlink():
        raise ValueError('symlinked vWorkbench bundle directory')
    if os.path.lexists(seal_path):
        record = read_json(regular(shared, seal_path.name))
    else:
        if bundle.exists() and (not bundle.is_dir() or any(bundle.iterdir())):
            raise ValueError(f'unsealed or interrupted build at {bundle}; inspect build-report.json '
                             'if present and move the bundle aside before retrying. '
                             'Use full PROFILE BUNDLE for an independently sealed release.')
        state = local_build_state(data)
        make_home_directories(home, shared)
        build_data = {**data, 'platform_bases': {name: state}}
        builder = runpy.run_path(str(ROOT / 'bin/build-payload.py'))
        print(f'Building locked payload at {bundle}', flush=True)
        build = builder['Build'](bundle, name, name, data=build_data)
        # Record the inventory itself so the build spec does not refer to an ephemeral lock entry.
        build.spec.update(base=state, result=state)
        status = builder['build_payload'](build)
        if status:
            return status
        record = seal(bundle, build_data)
        write_json(record, seal_path)
    apply(name, bundle, {**data, 'full_deployments': {name: record}}, False)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('auto', help='build a local bundle if absent, then deploy it')
    capture = sub.add_parser('capture-base')
    capture.add_argument('--name', help='store this inventory under platform_bases')
    capture.add_argument('--write', action='store_true')
    template = sub.add_parser('full-spec')
    template.add_argument('base')
    template.add_argument('result')
    rpm_stage = sub.add_parser('stage-rpms')
    rpm_stage.add_argument('base')
    rpm_stage.add_argument('result')
    rpm_stage.add_argument('bundle', type=Path)
    for action in ('seal-full', 'full'):
        cmd = sub.add_parser(action)
        cmd.add_argument('name')
        cmd.add_argument('bundle', type=Path)
        cmd.add_argument('--write' if action == 'seal-full' else '--check', action='store_true')
    args = parser.parse_args()
    if args.action == 'capture-base' and not args.name:
        if args.write:
            raise ValueError('--write requires --name')
        write_json(baseline())
        return
    data = read_json(LOCK)
    if args.action == 'auto':
        return auto_deploy(data)
    if args.action == 'full-spec':
        write_json(make_spec(data, args.base, args.result))
        return
    if args.action == 'stage-rpms':
        baselines = data['platform_bases']
        write_json(stage_rpms(args.bundle.resolve(), baselines[args.base], baselines[args.result]))
        return
    if not IDENT.fullmatch(args.name):
        raise ValueError('invalid full deployment profile name')
    if args.action == 'capture-base':
        data.setdefault('platform_bases', {})[args.name] = baseline()
        write_json(data, LOCK if args.write else None)
        return
    if args.action == 'seal-full':
        data.setdefault('full_deployments', {})[args.name] = seal(args.bundle.resolve(), data)
        write_json(data, LOCK if args.write else None)
    else:
        apply(args.name, args.bundle.resolve(), data, args.check)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        sys.exit(f'full deployment: {exc}')
