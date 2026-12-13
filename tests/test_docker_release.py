import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


from vworkbench.compose_docker_release import collect
from vworkbench.files import ROOT


class DockerReleaseInputsTest(unittest.TestCase):
    def setUp(self):
        lock = json.loads((ROOT / 'deploy.versions.yaml').read_text())
        self.config = lock['docker']['almalinux-9.9-x86_64']
        self.plan = json.loads((ROOT / self.config['release_inputs']).read_text())

    def test_image_pin_and_inventory_platforms(self):
        self.assertRegex(self.config['image'], r'^docker\.io/library/almalinux:9\.9@sha256:[0-9a-f]{64}$')
        self.assertRegex(self.config['image_id'], r'^sha256:[0-9a-f]{64}$')
        self.assertRegex(self.config['platform_manifest'], r'^sha256:[0-9a-f]{64}$')
        self.assertEqual(self.config['platform'], 'linux/amd64')
        for name in ('stock', 'builder', 'base', 'result'):
            state = self.plan[name]
            self.assertEqual(state['platform'], {'os': 'almalinux', 'version': self.config['version'], 'arch': 'x86_64'})
            self.assertEqual((state['snaps'], state['flatpaks']), ({}, {}))
            self.assertEqual(len(state['rpm']), len(set(state['rpm'])))

    def test_target_rpm_delta_and_keys_are_hash_locked(self):
        stock, base, result = (set(self.plan[k]['rpm']) for k in ('stock', 'base', 'result'))
        delta = (base - stock) | (result - base)
        self.assertEqual({row for row in delta if not row.startswith('gpg-pubkey\t')}, self.plan['rpm_sha256'].keys())
        self.assertEqual(set(self.plan['keys']), {'epel', 'nodesource', 'gh-current'})
        for digest in (*self.plan['keys'].values(), *self.plan['rpm_sha256'].values()):
            self.assertTrue(re.fullmatch(r'[0-9a-f]{64}', digest), digest)

    def test_input_list_covers_all_three_rpm_transactions(self):
        output = subprocess.check_output([str(ROOT / 'bin/build-deploy-docker.sh'), '--list-inputs'], text=True)
        header, packages = output.split('\nRPM name\tEpoch:version-release\tArchitecture\tSHA-256\n')
        stock, base, result, builder = (set(self.plan[k]['rpm']) for k in ('stock', 'base', 'result', 'builder'))
        wanted = {row for row in (base - stock) | (result - base) | (builder - stock)
                  if not row.startswith('gpg-pubkey\t')}
        self.assertEqual({row.rsplit('\t', 1)[0] for row in packages.splitlines()}, wanted)
        for name, digest in self.plan['keys'].items():
            self.assertIn(f'keys/{name}\t{digest}', header)


    def test_default_sources_cover_every_locked_input(self):
        plan_path = ROOT / self.config['release_inputs']
        sources = json.loads(plan_path.with_name(f'{plan_path.stem}-sources.json').read_text())
        stock, base, result, builder = (set(self.plan[k]['rpm']) for k in ('stock', 'base', 'result', 'builder'))
        names = set()
        for row in (base - stock) | (result - base) | (builder - stock):
            name, evr, arch = row.split('\t')
            if name != 'gpg-pubkey':
                names.add(f'{name}-{evr.split(":", 1)[1]}.{arch}.rpm')
        self.assertEqual(sources.keys(), names)
        self.assertTrue(all(url.startswith('https://') for url in sources.values()))
        for name, digest in self.plan['keys'].items():
            self.assertEqual(hashlib.sha256((plan_path.parent / 'keys' / name).read_bytes()).hexdigest(), digest)

    def test_runner_cleans_up_container_created_before_start_failed(self):
        with tempfile.TemporaryDirectory(prefix='docker release fixture ') as temp:
            scratch = Path(temp)
            archive = scratch / 'archive'
            (archive / 'rpms').mkdir(parents=True)
            (archive / 'keys').mkdir()
            calls = scratch / 'docker-calls'
            docker = scratch / 'docker'
            docker.write_text('''#!/bin/bash
case $1 in
    image)
        if [[ $USE_CONTAINERD == 1 && $3 != --platform ]]; then
            printf 'index linux/amd64\\n'
        else
            printf '%s linux/amd64\\n' "$MOCK_IMAGE_ID"
        fi
        ;;
    run)
        test "$3" = --cidfile || exit 90
        echo fixture-container >"$4"
        echo 'fixture: container created but failed to start' >&2
        exit 125
        ;;
    rm) printf '%s\\n' "$*" >>"$MOCK_CALLS" ;;
    *) exit 91 ;;
esac
''')
            docker.chmod(0o755)
            env = dict(os.environ, PATH=f'{scratch}:{os.environ["PATH"]}',
                       MOCK_CALLS=str(calls))
            for keep in (False, True):
                with self.subTest(keep_failed=keep):
                    out = scratch / f'output {keep}'
                    result = subprocess.run([str(ROOT / 'bin/build-deploy-docker.sh'), str(archive), str(out)],
                                            env=dict(env, VWORKBENCH_KEEP_FAILED=str(int(keep)),
                                                     USE_CONTAINERD=str(int(keep)),
                                                     MOCK_IMAGE_ID=self.config['platform_manifest' if keep else 'image_id']),
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 125, result.stdout + result.stderr)
                    self.assertIn('container created but failed to start', (out / 'run.log').read_text())
                    timing = (out / 'timings.tsv').read_text()
                    self.assertRegex(timing, r'(?m)^base-image\t\d+\tok$')
                    self.assertRegex(timing, r'(?m)^seed-containers\t\d+\texit-125$')
                    if keep:
                        self.assertEqual((out / 'failed-containers').read_text(), 'builder=fixture-container\ntarget=\n')
                        self.assertTrue((out / 'builder-cid').exists())
                        self.assertFalse(calls.exists())
                    else:
                        self.assertEqual(calls.read_text(), 'rm -f fixture-container\n')
                        calls.unlink()
                        self.assertFalse((out / 'builder-cid').exists())
                    self.assertFalse((out / 'image-id').exists())


class ComposeInputCollectionTest(unittest.TestCase):
    def test_copies_only_locked_paths_and_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / 'archive'
            for directory in ('keys', 'rpms'):
                (archive / directory).mkdir(parents=True)
            key = archive / 'keys/test'
            rpm = archive / 'rpms/example-1.2-3.x86_64.rpm'
            key.write_bytes(b'key')
            rpm.write_bytes(b'rpm')
            (archive / 'rpms/newer.rpm').touch()
            plan = {'keys': {'test': hashlib.sha256(b'key').hexdigest()}}

            def packages(_):
                yield 'example\t2:1.2-3\tx86_64', hashlib.sha256(b'rpm').hexdigest()

            staging = root / 'staging'
            staging.mkdir()
            collect(str(archive), staging, plan, packages)
            self.assertEqual((staging / 'keys/test').read_bytes(), b'key')
            self.assertEqual(list((staging / 'rpms').iterdir()), [staging / 'rpms' / rpm.name])
            rpm.write_bytes(b'wrong rpm')
            bad = root / 'bad'
            bad.mkdir()
            with self.assertRaisesRegex(ValueError, rf'{re.escape(rpm.name)}: SHA-256 mismatch'):
                collect(str(archive), bad, plan, packages)


class ComposeConfigTest(unittest.TestCase):
    def test_runtime_and_offline_test_use_the_same_local_unprivileged_image(self):
        if not shutil.which('docker') or subprocess.run(
                ['docker', 'compose', 'version'], capture_output=True, timeout=10).returncode:
            self.skipTest('requires the Docker Compose CLI, not a daemon')
        env = {k: v for k, v in os.environ.items() if not k.startswith('COMPOSE_')}
        env['VWORKBENCH_IMAGE'] = 'vworkbench:compose-fixture'
        cmd = ['docker', 'compose', '--env-file', os.devnull, '-f', str(ROOT / 'compose.yaml')]
        default = subprocess.check_output([*cmd, 'config', '--services'], text=True, env=env, timeout=10)
        self.assertEqual(default.split(), ['workbench'])
        services = json.loads(subprocess.check_output(
            [*cmd, '--profile', 'test', 'config', '--format', 'json'], env=env, timeout=10))['services']
        self.assertEqual(set(services), {'workbench', 'test'})
        for service in services.values():
            self.assertEqual(service['image'], env['VWORKBENCH_IMAGE'])
            self.assertEqual(service['pull_policy'], 'never')
            self.assertEqual(service['user'], 'workbench')
            self.assertEqual(service['cap_drop'], ['ALL'])
            self.assertIn('no-new-privileges:true', service['security_opt'])
            for option in ('privileged', 'cap_add', 'volumes', 'ports'):
                self.assertFalse(service.get(option), option)
        self.assertEqual(services['workbench']['command'], ['idle'])
        self.assertEqual(services['test']['command'], ['test'])
        self.assertEqual(services['test']['network_mode'], 'none')
