import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from vworkbench import build_payload as builder, deploy_full as full, target
from vworkbench.bundle import validate_payload
from vworkbench.files import LOCK, ROOT, read_json, write_json


def member(tar, name, payload=None, link=None):
    entry = tarfile.TarInfo(name)
    if link is not None:
        entry.type = tarfile.SYMTYPE
        entry.linkname = link
    elif payload is None:
        entry.type = tarfile.DIRTYPE
    else:
        entry.size = len(payload)
        entry.mode = 0o755
    tar.addfile(entry, io.BytesIO(payload) if payload is not None else None)


class FullDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.bundle = self.root / 'bundle'
        self.bundle.mkdir()
        self.state = {'platform': {'os': 'almalinux', 'arch': 'x86_64', 'version': '9.9'},
                      'rpm': ['fixture\t0:1.2.3-1\tx86_64'], 'snaps': {}, 'flatpaks': {}}
        self.policy = {'os': 'almalinux', 'arch': 'x86_64', 'base_flatpaks': [],
                       'components': ['tool'], 'git': [], 'commands': ['tool']}
        lock = read_json(LOCK)
        self.data = {'full_policy': self.policy, 'versions': {'tool': '1.2.3'},
                     'docker': lock['docker'], 'bare_metal': lock['bare_metal'],
                     'platform_bases': {'fixture': self.state}}
        self.spec = full.make_spec(self.data, 'fixture', 'fixture')
        self.spec.update(base=self.state, result=self.state, sbom='sbom.json',
                         components={'tool': {'version': '1.2.3', 'path': 'bin/tool'}})
        (self.bundle / 'deployment.json').write_text(json.dumps(self.spec))
        (self.bundle / 'sbom.json').write_text(json.dumps({'bomFormat': 'CycloneDX',
                                                           'components': [{'name': 'tool', 'version': '1.2.3'}]}))
        self.payload = self.bundle / 'payload.tar'
        with tarfile.open(self.payload, 'w') as tar:
            member(tar, 'oh-my-zsh')
            member(tar, 'bin/tool', b'#!/bin/sh\nprintf locked\\n\n')
        self.record = full.seal(self.bundle, self.data)
        self.data['full_deployments'] = {'test': self.record}

    def test_cli_resolves_the_checkout_from_another_directory(self):
        base = 'almalinux-9.9-x86_64-observed'
        output = subprocess.check_output(
            [str(ROOT / 'deploy.sh'), 'full-spec', base, base], cwd=self.root,
            text=True, timeout=10,
        )
        spec = json.loads(output)
        self.assertEqual((spec['base'], spec['result']), (base, base))
        self.assertEqual(spec['target_media']['platform'], self.state['platform'])

    def test_build_spec_and_seal_record_target_media(self):
        media = self.spec['target_media']
        self.assertEqual(media['platform'], self.state['platform'])
        self.assertEqual(media['docker_base']['platform'], 'linux/amd64')
        self.assertRegex(media['docker_base']['image'], r'almalinux:9\.9@sha256:[0-9a-f]{64}$')
        self.assertTrue(media['bare_metal']['iso_url'].endswith('/AlmaLinux-9.9-x86_64-dvd.iso'))
        self.assertEqual(self.record['target_media'], media)
        media['bare_metal']['sha256'] = '0' * 64
        write_json(self.spec, self.bundle / 'deployment.json')
        with self.assertRaisesRegex(ValueError, 'target media disagrees'):
            full.seal(self.bundle, self.data)

    def test_build_spec_requires_pinned_media_for_exact_platform(self):
        self.state['platform']['version'] = '9.8'
        with self.assertRaisesRegex(ValueError, 'no pinned Docker base image and bare-metal ISO for almalinux-9.8-x86_64'):
            full.make_spec(self.data, 'fixture', 'fixture')

    def run_full(self, check=False, state=None):
        with patch.object(full.Path, 'home', return_value=self.home), \
             patch.object(full, 'baseline', return_value=state if state is not None else self.state), \
             patch.object(full.os, 'geteuid', return_value=1000), contextlib.redirect_stdout(io.StringIO()):
            full.apply('test', self.bundle, self.data, check)

    def auto_context(self, build=None, package=None):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        for owner, key, value in (
            (full.Path, 'home', self.home),
            (full.os, 'geteuid', 1000),
            (target, 'platform', self.state['platform']),
            (target, 'baseline', self.state),
            (full, 'baseline', self.state),
        ):
            stack.enter_context(patch.object(owner, key, return_value=value))
        if build is not None:
            stack.enter_context(patch.object(builder, 'Build', build))
            stack.enter_context(patch.object(builder, 'build_payload', package))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.data['schema'] = 1
        return stack

    def test_auto_builds_once_then_replays_the_saved_seal(self):
        calls = []

        class FixtureBuild:
            def __init__(build, bundle, base, result, *, data):
                build.bundle = bundle
                build.spec = {**self.spec, 'base': base, 'result': result}
                self.assertEqual(data['platform_bases'], {'local': self.state})

        def package(build):
            calls.append(build.bundle)
            shutil.copytree(self.bundle, build.bundle)
            write_json(build.spec, build.bundle / 'deployment.json')
            return 0

        with self.auto_context(FixtureBuild, package), \
             patch.object(full.subprocess, 'run', side_effect=AssertionError('unexpected installer')):
            shared = self.home / '.local/share/vworkbench'
            self.assertEqual(full.auto_deploy(self.data), 0)
            first = (shared / 'current').readlink()
            self.assertEqual(read_json(shared / 'local-deployment.json')['target_media'],
                             self.spec['target_media'])
            with patch.object(target, 'validate_build_prerequisites', side_effect=AssertionError('unexpected build check')):
                self.assertEqual(full.auto_deploy(self.data), 0)
            self.assertEqual((shared / 'current').readlink(), first)
            self.assertEqual(calls, [shared / 'bundle'])
            with (shared / 'bundle/payload.tar').open('ab') as stream:
                stream.write(b'tampering')
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                full.auto_deploy(self.data)
            self.assertEqual(calls, [shared / 'bundle'])
            self.assertEqual(set(self.data['full_deployments']), {'test'})

    def test_auto_rejects_unsupported_os_or_arch_before_querying_rpms(self):
        with self.auto_context(), patch.object(target, 'baseline') as inventory:
            for host in ({**self.state['platform'], 'os': 'ubuntu'},
                         {**self.state['platform'], 'arch': 'aarch64'}):
                with self.subTest(host=host), patch.object(target, 'platform', return_value=host):
                    with self.assertRaisesRegex(ValueError, 'unsupported host for a local build'):
                        full.auto_deploy(self.data)
            inventory.assert_not_called()

    def test_auto_reports_missing_tools_and_rpms_before_staging_a_build(self):
        self.policy.update(build_commands=['make'], build_rpms=['libffi-devel'], base_rpms=['tool-runtime'])
        self.data['erlang_build'] = {'rpms': ['fixture\t0:2.0-1\tx86_64'],
                                     'runtime_rpms': ['tool-runtime\t0:1.0-1\tx86_64']}
        self.state['rpm'].append('libffi-devel\t0:1.0-1\ti686')
        with self.auto_context(), patch.object(target.shutil, 'which', return_value=None) as which, \
             patch.object(builder, 'Build') as load_builder:
            with self.assertRaisesRegex(ValueError, 'local build prerequisites are not met') as error:
                full.auto_deploy(self.data)
            self.assertIn('missing commands in /usr/bin:/bin: make', str(error.exception))
            self.assertIn('missing required RPMs: libffi-devel, tool-runtime', str(error.exception))
            self.assertIn('fixture 0:2.0-1 x86_64 (found: fixture 0:1.2.3-1 x86_64)', str(error.exception))
            self.assertIn('tool-runtime 0:1.0-1 x86_64 (found: not installed)', str(error.exception))
            which.assert_called_once_with('make', path='/usr/bin:/bin')
            load_builder.assert_not_called()
            self.assertFalse((self.home / '.local').exists())

    def test_auto_does_not_deploy_or_overwrite_a_partial_build(self):
        class PartialBuild:
            def __init__(self, bundle, *args, **kwargs):
                bundle.mkdir()
                (bundle / 'payload.partial.tar').touch()
                self.spec = {}

        with self.auto_context(PartialBuild, lambda build: 2), \
             patch.object(full, 'apply', side_effect=AssertionError('unexpected deploy')):
            self.assertEqual(full.auto_deploy(self.data), 2)
            self.assertFalse((self.home / '.local/share/vworkbench/local-deployment.json').exists())
            with self.assertRaisesRegex(ValueError, 'unsealed or interrupted build'):
                full.auto_deploy(self.data)

    def test_sealed_replay_and_idempotence_without_package_commands(self):
        with patch.object(full.subprocess, 'run', side_effect=AssertionError('unexpected installer')):
            self.run_full(check=True)
            self.assertFalse((self.home / '.vimrc').exists())
            self.run_full()
            self.run_full()
        current = self.home / '.local/share/vworkbench/current'
        self.assertEqual((current / 'bin/tool').read_bytes(), b'#!/bin/sh\nprintf locked\\n\n')
        self.assertTrue((self.home / '.vimrc').is_symlink())
        (current / 'bin/tool').write_text('locally edited')
        for check in (True, False):
            with self.subTest(check=check), self.assertRaisesRegex(ValueError, "1 changed: 'bin/tool'"):
                self.run_full(check=check)

    def test_replay_normalizes_directory_permissions_with_permissive_umask(self):
        import os
        previous = os.umask(0)
        try:
            self.run_full()
        finally:
            os.umask(previous)
        current = self.home / '.local/share/vworkbench/current'
        for folder in (self.home / '.local', self.home / '.config', current.parent, current.parent / 'releases'):
            self.assertEqual(folder.stat().st_mode & 0o777, 0o700, str(folder))
        self.assertEqual((current / 'oh-my-zsh').stat().st_mode & 0o777, 0o755)
        self.assertEqual((current / 'bin').stat().st_mode & 0o777, 0o755)
        (current / 'oh-my-zsh/cache').mkdir()
        with self.assertRaisesRegex(ValueError, "1 extra: 'oh-my-zsh/cache'"):
            self.run_full(check=True)

    def test_refuses_drift_corruption_and_unmanaged_config(self):
        with self.assertRaisesRegex(ValueError, 'neither the locked base'):
            self.run_full(state={**self.state, 'rpm': ['different']})
        config = self.home / '.zshrc'
        config.write_text('keep me')
        with self.assertRaisesRegex(ValueError, 'unmanaged configuration'):
            self.run_full()
        self.assertEqual(config.read_text(), 'keep me')
        config.unlink()
        with self.payload.open('ab') as archive:
            archive.write(b'tampering')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            self.run_full()
        self.assertFalse((self.home / '.vimrc').exists())

    def test_rejects_symlink_chain_escaping_release(self):
        with tarfile.open(self.payload, 'w') as tar:
            member(tar, 'oh-my-zsh')
            member(tar, 'bin/tool', b'fixture')
            member(tar, 'alias', link='oh-my-zsh/..')
            member(tar, 'escape', link='alias/../outside')
        with self.assertRaisesRegex(ValueError, 'link chain escapes'):
            validate_payload(self.payload, self.record, self.policy, self.root / 'out')

    def test_fortune_payload_rejects_old_databases_and_raw_quote_sources(self):
        policy = {**self.policy, 'components': ['fortune-mod']}
        for extra in (None, 'share/fortune/computers', 'source/fortune-mod/datfiles/computers',
                      'source/codelesscode/the-codeless-code/en-qi/case.txt'):
            with self.subTest(extra=extra):
                with tarfile.open(self.payload, 'w') as tar:
                    member(tar, 'oh-my-zsh')
                    member(tar, 'bin/tool', b'fixture')
                    member(tar, 'share/fortune/moore', b'quote')
                    member(tar, 'share/fortune/moore.dat', b'index')
                    if extra:
                        member(tar, extra, b'unwanted')
                if extra:
                    with self.assertRaisesRegex(ValueError, 'fortune payload'):
                        validate_payload(self.payload, self.record, policy)
                else:
                    validate_payload(self.payload, self.record, policy)

    def test_native_payload_requires_exact_runtime_rpms(self):
        for component, label in (('erlang', 'Erlang'), ('ffmpeg', 'FFmpeg')):
            with self.subTest(component=component):
                self.policy['components'] = ['tool', component]
                self.data[f'{component}_build'] = {'runtime_rpms': ['fixture\t0:1.2.4-1\tx86_64']}
                with self.assertRaisesRegex(ValueError, f'lacks exact {label} runtime RPMs'):
                    full.validate_record(self.record, self.data)

    def test_rpm_acquisition_requests_only_exact_inventory_additions(self):
        identity = 'fixture\t0:1.2.4-1\tx86_64'
        result = {**self.state, 'rpm': [identity]}
        downloads = []

        def command(args, **kwargs):
            if args[0] == 'dnf':
                downloads.append(args)
                (Path(args[args.index('--destdir') + 1]) / 'fixture.rpm').write_bytes(b'fixture')
            elif args[0] == 'mv':
                Path(args[-2]).rename(args[-1])
            else:
                raise AssertionError(f'unexpected command: {args}')

        with patch.object(full, 'platform', return_value=self.state['platform']), \
             patch.object(full, 'rpm_rows', return_value=[identity]), \
             patch.object(full, 'verify_rpm'), patch.object(full.subprocess, 'run', side_effect=command):
            self.assertEqual(full.stage_rpms(self.bundle, self.state, result), ['rpms/fixture.rpm'])
        self.assertEqual(len(downloads), 1)
        self.assertEqual(downloads[0][-1], 'fixture-0:1.2.4-1.x86_64')
        self.assertNotIn('--resolve', downloads[0])

    def test_rpm_replay_has_no_resolver_or_network(self):
        before, after = self.state, {**self.state, 'rpm': ['fixture\t0:1.2.4-1\tx86_64']}
        self.record['result'] = after
        self.record['rpms'] = [{'path': 'fixture.rpm', 'identity': after['rpm'][0], 'sha256': 'f' * 64}]
        with patch.object(full.Path, 'home', return_value=self.home), \
             patch.object(full, 'baseline', side_effect=[before, after]), \
             patch.object(full.os, 'geteuid', return_value=1000), \
             patch.object(full, 'prepare', wraps=lambda root, record, data, temp: (self._release(temp), [temp / 'fixture.rpm'])), \
             patch.object(full.subprocess, 'run') as run, contextlib.redirect_stdout(io.StringIO()):
            full.apply('test', self.bundle, self.data, False)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0][:7], ['sudo', 'unshare', '--net', '--', 'rpm', '--upgrade', '--replacepkgs'])
        self.assertIn('--test', commands[0])
        self.assertNotIn('--test', commands[1])
        self.assertTrue(commands[1][-1].endswith('/fixture.rpm'))

    def test_failed_rpm_dry_run_never_replaces_active_release(self):
        self.run_full()
        current = self.home / '.local/share/vworkbench/current'
        previous = current.readlink()
        after = {**self.state, 'rpm': ['fixture\t0:1.2.4-1\tx86_64']}
        self.record['result'] = after
        self.record['rpms'] = [{'path': 'fixture.rpm', 'identity': after['rpm'][0], 'sha256': 'f' * 64}]
        with patch.object(full, 'prepare', side_effect=lambda root, record, data, temp:
                          (self._release(temp), [temp / 'fixture.rpm'])), \
             patch.object(full.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'rpm')) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_full()
        run.assert_called_once()
        self.assertIn('--test', run.call_args.args[0])
        self.assertEqual(current.readlink(), previous)
        self.assertTrue((current / 'bin/tool').is_file())

    def _release(self, temp):
        location = temp / 'release'
        validate_payload(self.payload, self.record, self.policy, location)
        return location


if __name__ == '__main__':
    unittest.main()
