"""Build a local deployment on demand, or seal and replay a prebuilt release."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from . import build_payload as builder
from .bundle import PAYLOAD_LINKS, regular, relative, software_inventory, tree_state, validate_payload
from .files import LOCK, ROOT, read_json, sha, write_json
from .target import (DIGEST, baseline, expected_version, local_build_state, make_spec, platform,
                     rpm_rows, same_state, state_differences, target_media, validate_target_states,
                     verify_rpm)

IDENT = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*')
DOTFILES = {
    '.vimrc': '.vimrc', '.zshrc': '.zshrc', '.zshenv': '.zshenv',
    '.p10k.zsh': '.p10k.zsh', '.tmux.conf': '.tmux.conf',
    '.config/tmuxinator/development.yml': '.tmuxinator.development.yml',
}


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
        print(f'Building locked payload at {bundle}', flush=True)
        build = builder.Build(bundle, name, name, data=build_data)
        # Record the inventory itself so the build spec does not refer to an ephemeral lock entry.
        build.spec.update(base=state, result=state)
        status = builder.build_payload(build)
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


def cli():
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        sys.exit(f'full deployment: {exc}')
