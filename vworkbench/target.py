"""Host inventories and the policy for selecting release targets."""

import os
from pathlib import Path
import re
import shutil
import subprocess

BUILD_PATH = '/usr/bin:/bin'
RPM_FORMAT = '%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n'
DIGEST = re.compile(r'[0-9a-f]{64}')


def run(*args):
    return subprocess.check_output(args, text=True, timeout=90, env=dict(os.environ, LC_ALL='C'))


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


def verify_rpm(path, identity):
    if rpm_rows('-qp', str(path)) != [identity]:
        raise ValueError(f'bundle RPM NEVRA mismatch: {path}')
    signature = run('rpmkeys', '--checksig', str(path))
    if 'signatures OK' not in signature:
        raise ValueError(f'bundle RPM must have a trusted signature: {path}')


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
