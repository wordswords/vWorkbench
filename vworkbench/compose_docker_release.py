"""Stage the locked Docker inputs, then run the release on the Compose daemon."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit

from .docker_release_steps import PROFILE, required_rpms
from .files import LOCK, ROOT as REPO, read_json, sha, write_json
from .timing import timed


def collect(source, staging, plan, required_rpms, sources=None, keys=None):
    local = Path(source) if source.startswith('/') else None
    if local is not None:
        if not local.is_dir():
            raise ValueError(f'input archive directory not found: {local}')
    elif source:
        url = urlsplit(source)
        if url.scheme != 'https' or not url.hostname or url.query or url.fragment:
            raise ValueError('VWORKBENCH_INPUT_SOURCE must be an HTTPS snapshot root or a mounted directory')

    inputs = {f'keys/{name}': digest for name, digest in plan['keys'].items()}
    for row, digest in required_rpms(plan):
        name, evr, arch = row.split('\t')
        _, version_release = evr.split(':', 1)
        path = f'rpms/{name}-{version_release}.{arch}.rpm'
        if path in inputs:
            raise ValueError(f'ambiguous locked input filename: {path}')
        inputs[path] = digest

    if not source:
        wanted = {Path(path).name for path in inputs if path.startswith('rpms/')}
        if sources is None or wanted != sources.keys():
            raise ValueError('default RPM sources do not match the input lock')

    for directory in ('keys', 'rpms'):
        (staging / directory).mkdir()
    print(f'Collecting {len(inputs)} locked inputs in {staging}', flush=True)

    def stage(item):
        path, digest = item
        destination = staging / path
        try:
            if local is not None or (not source and path.startswith('keys/')):
                src = local / path if local is not None else keys / destination.name
                if src.is_symlink() or not src.is_file():
                    raise ValueError('not a regular file')
                shutil.copyfile(src, destination)
            else:
                url = f'{source.rstrip("/")}/{quote(path)}' if source else sources[destination.name]
                subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                                '--proto', '=https', '--proto-redir', '=https', '--retry', '3',
                                '--retry-all-errors', '--retry-delay', '1',
                                '--connect-timeout', '15', '--max-time', '600', '--output',
                                str(destination), '--', url], check=True)
            if digest and sha(destination) != digest:
                raise ValueError('SHA-256 mismatch')
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise ValueError(f'cannot stage {path}: {exc}') from exc

    if local is not None:
        for item in sorted(inputs.items()):
            stage(item)
    else:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for _ in pool.map(stage, sorted(inputs.items())):
                pass


def main(args):
    if args not in ([], ['--prepare-only']):
        raise ValueError('usage: compose-docker-release.py [--prepare-only]')
    source = os.environ.get('VWORKBENCH_INPUT_SOURCE', '')
    config = read_json(LOCK)['docker'][PROFILE]
    plan_path = REPO / config['release_inputs']
    plan = read_json(plan_path)
    sources = None if source else read_json(plan_path.with_name(f'{plan_path.stem}-sources.json'))
    run = Path(tempfile.mkdtemp(prefix='run-', dir='/release'))
    run.chmod(0o755)  # Let the host user traverse the container-created output directory.
    print(f'Build log and artifacts: {run}/build (under VWORKBENCH_RELEASE_DIR on the host)', flush=True)
    with tempfile.TemporaryDirectory(prefix='vworkbench-inputs-') as temp:
        timings = {}
        try:
            with timed('docker/collect-inputs', timings):
                collect(source, Path(temp), plan, required_rpms, sources, plan_path.parent / 'keys')
        finally:
            write_json(timings, run / 'input-timing.json')
        return subprocess.run(['bash', str(REPO / 'bin/build-deploy-docker.sh'), *args,
                               temp, str(run / 'build')]).returncode


def cli():
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        sys.exit(f'Compose release: {exc}')
