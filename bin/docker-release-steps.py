#!/usr/bin/env python3
"""Container-side steps for build-deploy-docker.sh; not a host installer."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[1]
FULL = runpy.run_path(str(REPO / 'bin/deploy-full.py'))
LOCK = REPO / 'deploy.versions.yaml'
PROFILE = 'almalinux-9.9-x86_64'
INPUTS = Path('/inputs')
BUNDLE = Path('/bundle')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def match(state, expected, label):
    require(FULL['same_state'](state, expected), f'{label} inventory differs from lock')


def indexed_rpms(wanted, hashes):
    found = {}
    for path in sorted((INPUTS / 'rpms').glob('*.rpm')):
        require(path.is_file() and not path.is_symlink(), f'invalid RPM input: {path}')
        # Index the archive by identity first; verify signatures on the selected
        # files below. Other profiles in the same pool can use different keys.
        row, = FULL['rpm_rows']('-qp', '--nosignature', str(path))
        if row not in wanted:
            continue
        digest = hashes.get(row)
        if digest and FULL['sha'](path) != digest:
            continue
        if row in found:
            require(FULL['sha'](found[row]) == FULL['sha'](path), f'ambiguous RPM bytes: {row}')
        else:
            found[row] = path
    missing = wanted - found.keys()
    require(not missing, 'Missing exact RPM inputs (or SHA-256 mismatch):\n' + '\n'.join(sorted(missing)))
    for row, path in found.items():
        FULL['verify_rpm'](path, row)
    return found


def prepare(mode, plan):
    match(FULL['baseline'](), plan['stock'], 'stock image')
    keys = ['epel'] if mode == 'builder' else sorted(plan['keys'])
    for name in keys:
        key = INPUTS / 'keys' / name
        require(key.is_file() and not key.is_symlink() and FULL['sha'](key) == plan['keys'][name],
                f'missing or changed signing key: {key}')
        subprocess.run(['rpmkeys', '--import', str(key)], check=True)
    before = FULL['baseline']()
    wanted = set(plan[mode]['rpm']) - set(before['rpm'])
    require(not any(row.startswith('gpg-pubkey\t') for row in wanted), 'signing-key inventory mismatch')
    files = indexed_rpms(wanted, plan['rpm_sha256'])
    if files:
        cmd = ['unshare', '--net', '--', 'rpm', '--upgrade', '--replacepkgs']
        paths = [str(files[row]) for row in sorted(files)]
        subprocess.run([*cmd, '--test', *paths], check=True)
        subprocess.run([*cmd, *paths], check=True)
    match(FULL['baseline'](), plan[mode], mode)
    print(f'PASS locked {mode} inventory ({len(files)} signed RPM inputs)', flush=True)


def register(data, plan):
    bases = data.setdefault('platform_bases', {})
    for name in ('base', 'result'):
        bases[f'{PROFILE}-docker-{name}'] = plan[name]
    FULL['write_json'](data, LOCK)


def assemble(plan):
    report = FULL['read_json'](BUNDLE / 'build-report.json')
    require(report['complete'] and not report['failures'], 'cannot assemble a partial payload')
    wanted = set(plan['result']['rpm']) - set(plan['base']['rpm'])
    require(wanted <= plan['rpm_sha256'].keys(), 'runtime RPMs lack locked hashes')
    # The builder and the target use different key sets. Import the remaining
    # reviewed keys only after the builder inventory has been checked and used.
    for name, digest in plan['keys'].items():
        key = INPUTS / 'keys' / name
        require(key.is_file() and not key.is_symlink() and FULL['sha'](key) == digest,
                f'missing or changed signing key: {key}')
        subprocess.run(['rpmkeys', '--import', str(key)], check=True)
    files = indexed_rpms(wanted, plan['rpm_sha256'])
    spec_path = BUNDLE / 'deployment.json'
    spec = FULL['read_json'](spec_path)
    sbom_path = BUNDLE / spec['sbom']
    sbom = FULL['read_json'](sbom_path)
    (BUNDLE / 'rpms').mkdir()
    spec['rpms'] = []
    for row, path in sorted(files.items()):
        name, evr, arch = row.split('\t')
        epoch, version = evr.split(':', 1)
        relative = f'rpms/{path.name}'
        shutil.copyfile(path, BUNDLE / relative)
        spec['rpms'].append(relative)
        sbom['components'].append({
            'type': 'library', 'name': name, 'version': evr, 'bom-ref': f'rpm/{name}/{arch}/{evr}',
            'purl': f'pkg:rpm/{quote(name, safe="")}@{quote(version, safe="")}?arch={quote(arch, safe="")}&epoch={epoch}',
            'hashes': [{'alg': 'SHA-256', 'content': plan['rpm_sha256'][row]}],
            'properties': [{'name': 'vworkbench:path', 'value': relative},
                           {'name': 'vworkbench:rpm-nevra', 'value': f'{name}-{evr}.{arch}'}],
        })
    refs = [item['bom-ref'] for item in sbom['components']]
    require(len(refs) == len(set(refs)), 'duplicate SBOM component reference')
    FULL['write_json'](spec, spec_path)
    FULL['write_json'](sbom, sbom_path)


def replay(data, plan):
    profile = f'{PROFILE}-docker'
    state = FULL['baseline']
    active = Path.home() / '.local/share/vworkbench/current'

    def deploy(*args):
        subprocess.run([str(REPO / 'deploy.sh'), *args, profile, str(BUNDLE)], check=True, cwd=REPO)

    match(state(), plan['base'], 'target before deploy')
    deploy('--check')
    match(state(), plan['base'], 'target after preflight')
    require(not active.exists() and not active.is_symlink() and not (Path.home() / '.vimrc').is_symlink(),
            'preflight activated the release or linked configuration')
    deploy('full')
    match(state(), plan['result'], 'deployed target')
    first = active.readlink()
    require(not (active / 'bin/joplin').exists() and not (active.parent / 'desktop').exists(),
            'optional software found in the headless release')
    smoke(data, profile, active.resolve())
    deploy('full')
    match(state(), plan['result'], 'redeployed target')
    require(active.readlink() == first and list((active.parent / 'releases').iterdir()) == [first],
            'redeploy changed the active release or created another release')
    print('PASS offline preflight, full deployment, installed workflows and idempotent redeployment', flush=True)


def smoke_user_config(release, home):
    """Run real linked dotfiles, not the minimal Vim/Playwright fixtures."""
    from tempfile import TemporaryDirectory

    env = {'HOME': str(home), 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'TERM': 'xterm-256color'}
    shell = subprocess.run(['zsh', '-ilc',
                            'test "${commands[vim]}" = "$HOME/.local/share/vworkbench/current/bin/vim" && '
                            'bat --version && aider --no-check-update --version'],
                           env=env, cwd=home, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=90)
    require(shell.returncode == 0 and not shell.stderr,
            f'login Zsh or documented commands failed: {shell.stdout}\n{shell.stderr}')
    subprocess.run(['zsh', '-c', 'test "${commands[vim]}" = "$HOME/.local/share/vworkbench/current/bin/vim"'],
                   env=env, cwd=home, check=True, timeout=15)
    with TemporaryDirectory(prefix='workbench user edit ') as temp:
        path = Path(temp) / 'notes with spaces.txt'
        path.write_text('before\n')
        subprocess.run([str(release / 'bin/vim'), '-u', str(home / '.vimrc'), '-i', 'NONE', '-es', '-V1',
                        str(path), '+call setline(1, "after")', '+wq'], env=env, cwd=home,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, check=True, timeout=30)
        require(path.read_text() == 'after\n', 'Vim did not save the edit to a filename with spaces')
        tmux = ['tmux', '-S', str(Path(temp) / 'tmux.sock'), '-f', str(home / '.tmux.conf')]
        subprocess.run([*tmux, 'new-session', '-d', '-s', 'workbench', 'sleep 20'],
                       env=env, cwd=home, check=True, timeout=10)
        try:
            subprocess.run([*tmux, 'has-session', '-t', 'workbench'], env=env, cwd=home, check=True, timeout=10)
        finally:
            subprocess.run([*tmux, 'kill-server'], env=env, cwd=home, timeout=10)
    plan = subprocess.check_output([str(release / 'bin/tmuxinator'), 'debug', 'development'],
                                   env=env, cwd=home, text=True, timeout=20)
    require('new-session' in plan and '-s hack' in plan, 'tmuxinator did not render the development session')
    print('PASS real Zsh startup, Aider and bat commands, linked Vim config, and tmux/tmuxinator', flush=True)


def smoke(data, profile, release):
    from tempfile import TemporaryDirectory

    payload = runpy.run_path(str(REPO / 'bin/build-payload.py'))
    builder = payload['Build'].__new__(payload['Build'])
    builder.data = data
    builder.python_path = data['full_deployments'][profile]['components']['cpython']['path']
    prefix = payload['offline_prefix']()
    require(not prefix, 'Docker target is not networkless')
    smoke_user_config(release, Path.home())
    with TemporaryDirectory(prefix='deployed-smoke-') as temp:
        home = Path(temp)
        env = {'HOME': temp, 'PATH': '/usr/bin:/bin', 'LC_ALL': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1'}
        for name in ('ffmpeg', 'erlang', 'elixir', 'fortune', 'ycm'):
            getattr(builder, f'smoke_{name}')(release, prefix, home, env)
            print(f'PASS installed {name}', flush=True)
        invoke = payload['invoke']
        python = str(release / builder.python_path)
        image = str(home / 'ocr.png')
        invoke(python, '-IB', '-c', '''
import site, sys
site.addsitedir(sys.argv[1])
from PIL import Image, ImageDraw, ImageFont
im = Image.new('RGB', (750, 170), 'white')
font = ImageFont.truetype('/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf', 64)
ImageDraw.Draw(im).text((25, 30), 'WORKBENCH OCR', font=font, fill='black')
im.save(sys.argv[2])
''', str(release / 'python-tools/ocr'), image, env=env, timeout=30)
        text = invoke(str(release / 'bin/imageocr'), image, env=env, timeout=45)
        require('WORKBENCH OCR' in text, f'Unexpected OCR text: {text}')
        print('PASS installed OCR', flush=True)
        env['PLAYWRIGHT_BROWSERS_PATH'] = str(release / 'browsers')
        invoke(python, '-IB', '-c', '''
import site, sys
site.addsitedir(sys.argv[1])
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    for channel in (None, 'chromium'):
        browser = p.chromium.launch(channel=channel)
        page = browser.new_page()
        page.set_content('<title>Sealed offline</title>')
        assert page.title() == 'Sealed offline'
        assert browser.version == sys.argv[2], browser.version
        page.screenshot(path=sys.argv[3])
        browser.close()
''', str(release / 'python-tools/aider-chat'), data['versions']['playwright-chromium'],
               str(home / 'browser.png'), env=env, timeout=60)
        require((home / 'browser.png').read_bytes().startswith(b'\x89PNG'), 'Chromium did not write a PNG')
        print('PASS installed Playwright Chromium and headless shell', flush=True)


def required_rpms(plan):
    stock, base, result, builder = (set(plan[label]['rpm']) for label in ('stock', 'base', 'result', 'builder'))
    for row in sorted((base - stock) | (result - base) | (builder - stock)):
        if not row.startswith('gpg-pubkey\t'):
            yield row, plan['rpm_sha256'].get(row)


def list_inputs(plan):
    print('Signing key path\tSHA-256')
    for name, sha in sorted(plan['keys'].items()):
        print(f'keys/{name}\t{sha}')
    print('\nRPM name\tEpoch:version-release\tArchitecture\tSHA-256')
    for row, sha in required_rpms(plan):
        print(f'{row}\t{sha or "trusted signature required"}')


def main():
    data = FULL['read_json'](LOCK)
    plan = FULL['read_json'](REPO / data['docker'][PROFILE]['release_inputs'])
    action, = sys.argv[1:]
    if action == 'list-inputs':
        list_inputs(plan)
    elif action in ('base', 'builder'):
        prepare(action, plan)
    elif action == 'register':
        register(data, plan)
    elif action == 'assemble':
        assemble(plan)
    elif action == 'replay':
        replay(data, plan)
    elif action == 'installed':
        match(FULL['baseline'](), plan['result'], 'runtime image')
        active = Path.home() / '.local/share/vworkbench/current'
        require(active.is_symlink(), 'no active vWorkbench release')
        smoke(data, f'{PROFILE}-docker', active.resolve(strict=True))
    else:
        raise ValueError(f'unknown Docker release step: {action}')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        if exc.stdout:
            print(exc.stdout, file=sys.stderr)
        sys.exit(f'Docker release: subprocess failed with status {exc.returncode}')
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f'Docker release: {exc}')
