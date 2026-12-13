#!/usr/bin/env python3
"""Deploy an optional, sealed desktop bundle without touching the core release."""

import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

BIN = Path(__file__).resolve().parent
FULL = runpy.run_path(str(BIN / 'deploy-full.py'))
LOCK = runpy.run_path(str(BIN / 'deploy-lock.py'))


def require_target(target):
    if os.uname().machine != 'x86_64':
        raise ValueError('desktop extras currently support only x86_64')
    if Path('/.dockerenv').exists() or Path('/run/.containerenv').exists():
        raise ValueError('desktop extras cannot be deployed in a container')
    kernel = os.uname().release.lower()
    wsl = 'microsoft' in kernel
    if target == 'wsl2':
        if not wsl or not any(tag in kernel for tag in ('microsoft-standard', 'wsl2')):
            raise ValueError('this desktop step must run inside WSL2')
    elif wsl or FULL['platform']()['os'] != 'almalinux':
        raise ValueError('this desktop step must run on native AlmaLinux')
    elif (detect := shutil.which('systemd-detect-virt')) and subprocess.run(
            [detect, '--container', '--quiet'], check=False).returncode == 0:
        raise ValueError('desktop extras cannot be deployed in a container')


def verified_bundle(root, config, profile):
    release = config['releases'].get(profile)
    if not release:
        raise ValueError(f'no sealed desktop extras profile {profile!r}; run this step without a profile to list its apps')
    components = release['components']
    if not components or not set(components) <= config['apps'].keys():
        raise ValueError('desktop release contains no apps or apps outside this platform step')
    commands = []
    receipts = {}
    for name, version in components.items():
        if (not isinstance(version, str) or not re.fullmatch(r'v?\d[0-9A-Za-z.+:_-]*', version)
                or version.lower().endswith(('latest', 'stable', 'head', 'main', 'master'))):
            raise ValueError(f'{name}: desktop release needs an exact version')
        command = config['apps'][name]
        commands.append(command)
        receipts[name] = {'path': f'bin/{command}'}
    payload = FULL['regular'](root, 'payload.tar')
    sbom = FULL['regular'](root, 'sbom.cdx.json')
    for path, key in ((payload, 'payload_sha256'), (sbom, 'sbom_sha256')):
        if FULL['sha'](path) != release[key]:
            raise ValueError(f'desktop bundle SHA-256 mismatch: {path.name}')
    inventory = {(row['name'], row['version']) for row in FULL['software_inventory'](sbom)}
    if not set(components.items()) <= inventory:
        raise ValueError('desktop SBOM does not include every locked app and version')
    return payload, receipts, commands, release['payload_sha256']


def deploy(target, config, profile, bundle, check=False):
    # Validate everything possible before touching the home directory.
    payload, receipts, commands, digest = verified_bundle(bundle.resolve(), config, profile)
    require_target(target)
    if os.geteuid() == 0:
        raise ValueError('run desktop extras as the desktop user, not as root')
    base = Path.home() / '.local/share/vworkbench/desktop' / target
    if base.resolve() != base:
        raise ValueError(f'symlinked desktop extras directory: {base}')
    releases, current = base / 'releases', base / 'current'
    if releases.resolve() != releases:
        raise ValueError(f'symlinked desktop releases directory: {releases}')
    if os.path.lexists(current) and (not current.is_symlink() or current.resolve().parent != releases):
        raise ValueError(f'unmanaged desktop release pointer: {current}')
    if not check:
        releases.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.desktop-', dir=None if check else base) as work:
        private_payload = Path(work) / 'payload.tar'
        shutil.copyfile(payload, private_payload)
        if FULL['sha'](private_payload) != digest:
            raise ValueError('desktop payload changed while copying')
        extracted = Path(work) / 'release'
        FULL['validate_payload'](private_payload, {'components': receipts}, {'commands': commands}, extracted, links={})
        if check:
            print(f'Desktop extras verified: {target}/{profile}')
            return
        dest = releases / digest
        if os.path.lexists(dest):
            if dest.is_symlink() or not dest.is_dir() or FULL['tree_state'](dest) != FULL['tree_state'](extracted):
                raise ValueError(f'existing desktop release differs from sealed payload: {dest}')
        else:
            extracted.rename(dest)
        pointer = Path(work) / 'current'
        pointer.symlink_to(dest)
        os.replace(pointer, current)
    print(f'Desktop extras activated: {current / "bin"}')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('target', choices=('wsl2', 'almalinux'))
    p.add_argument('profile', nargs='?')
    p.add_argument('bundle', type=Path, nargs='?')
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    config = LOCK['read_lock']()['desktop_extras'][args.target]
    if args.profile is None and args.bundle is None and not args.check:
        print(f'Optional {args.target} desktop extras: ' + ', '.join(sorted(config['apps'])))
        print('Sealed profiles: ' + (', '.join(sorted(config['releases'])) or 'none'))
        return
    if not args.profile or args.bundle is None:
        p.error('provide PROFILE and BUNDLE together')
    deploy(args.target, config, args.profile, args.bundle, args.check)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f'desktop extras: {exc}')
