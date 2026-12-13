"""Tests for staging invariants, without downloading build inputs."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from vworkbench import build_payload as payload, deploy_lock
from vworkbench.bundle import tar_members
from vworkbench.files import ROOT, read_json, sha


class PayloadBuilderTests(unittest.TestCase):
    def test_default_build_uses_a_fresh_directory_and_embeds_host_inventory(self):
        main = payload.main
        data = deploy_lock.read_lock()
        state = data['platform_bases']['almalinux-9.9-x86_64-observed']
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, 'cwd', return_value=Path(temp)), \
             patch.object(payload, 'local_build_state', return_value=state), \
             patch.object(payload, 'build_payload', lambda build: builds.append(build) or 2), \
             contextlib.redirect_stdout(output):
            builds = []
            self.assertEqual(main([]), 2)
            self.assertEqual(main([]), 2)
            self.assertNotEqual(builds[0].bundle, builds[1].bundle)
            for build in builds:
                self.assertEqual(build.bundle.parent, Path(temp).resolve() / '.payload-builds')
                self.assertEqual(build.spec['base'], state)
                self.assertEqual(build.spec['result'], state)
                self.assertIn(str(build.bundle), output.getvalue())

    def test_explicit_bundle_and_baselines_still_work(self):
        main = payload.main
        base = 'almalinux-9.9-x86_64-observed'
        data = deploy_lock.read_lock()
        data['platform_bases']['other'] = data['platform_bases'][base]
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
             patch.object(deploy_lock, 'read_lock', return_value=data), \
             patch.object(payload, 'build_payload', lambda build: specs.append(build.spec) or 0):
            specs = []
            self.assertEqual(main([str(Path(temp) / 'same'), base]), 0)
            self.assertEqual(main([str(Path(temp) / 'distinct'), base, 'other']), 0)
        self.assertEqual([(s['base'], s['result']) for s in specs], [(base, base), (base, 'other')])

    def test_smoke_invocation_reads_only_explicit_fixture_input(self):
        script = '''
import sys
from vworkbench.build_payload import invoke
read = (sys.executable, '-c', 'import sys; print(repr(sys.stdin.read()))')
assert invoke(*read) == "''\\n"
assert invoke(*read, stdin='fixture') == "'fixture'\\n"
assert sys.stdin.read() == 'caller input'
'''
        subprocess.run([sys.executable, '-B', '-c', script], cwd=ROOT,
                       input='caller input', text=True, check=True, timeout=10)

    def test_isolated_launcher_imports_bundled_ocr_main(self):
        with tempfile.TemporaryDirectory() as temp:
            libexec = Path(temp) / 'libexec'
            libexec.mkdir()
            launcher = libexec / 'run-python-tool.py'
            launcher.write_text(payload.LAUNCHER)
            (libexec / 'imageocr.py').write_text(
                'import sys\n\ndef main():\n    print(sys.argv)\n    return 7\n'
            )
            result = subprocess.run(
                [sys.executable, '-IB', str(launcher), 'ocr', 'imageocr', 'fixture.png'],
                capture_output=True, text=True, timeout=10,
            )
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(result.stdout.strip(), "['imageocr', 'fixture.png']")

    def test_vim_launcher_prevents_imports_from_writing_bytecode(self):
        with tempfile.TemporaryDirectory(prefix='vim release ') as temp:
            release = Path(temp)
            launcher = release / 'bin/vim'
            launcher.parent.mkdir()
            payload.write_vim_launcher(launcher)
            vim = release / 'libexec/vim/vim'
            vim.parent.mkdir(parents=True)
            (vim.parent / 'fixture_plugin.py').write_text('value = "loaded"\n')
            payload.executable(vim, '#!/bin/sh\nexec "$@"\n')
            env = os.environ.copy()
            env.pop('PYTHONDONTWRITEBYTECODE', None)
            env.pop('PYTHONPYCACHEPREFIX', None)
            code = 'import fixture_plugin; print(fixture_plugin.value)'
            result = subprocess.check_output(
                [str(launcher), sys.executable, '-c', code], cwd=vim.parent,
                env=env, text=True, timeout=10,
            )
            self.assertEqual(result.strip(), 'loaded')
            self.assertFalse((vim.parent / '__pycache__').exists())

    def test_h264_helper_probes_nvenc_and_preserves_software_fallback(self):
        helper = ROOT / 'bin/transcode-mkv-to-mp4-high-compatability-mode.sh'
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / 'ffmpeg'
            payload.executable(fake, '#!/bin/bash\n'
                               'if [[ $* == *"-f null -" ]]; then exit "$PROBE_STATUS"; fi\n'
                               'printf "%s\\n" "$@"\n')
            for mode, probe, encoder in (('auto', '0', 'h264_nvenc'), ('auto', '1', 'libx264'),
                                         ('off', '0', 'libx264'), ('on', '1', None)):
                with self.subTest(mode=mode, probe=probe):
                    env = {**os.environ, 'PATH': temp + os.pathsep + os.environ['PATH'],
                           'VWORKBENCH_FFMPEG_HWACCEL': mode, 'PROBE_STATUS': probe}
                    run = subprocess.run([str(helper), 'my input.mkv', 'my output.mp4'],
                                         env=env, text=True, capture_output=True, timeout=15)
                    if encoder is None:
                        self.assertEqual(run.returncode, 1, run.stderr)
                        self.assertIn('test encode failed', run.stderr)
                        continue
                    self.assertEqual(run.returncode, 0, run.stderr)
                    args = run.stdout.splitlines()
                    self.assertEqual(args[args.index('-c:v') + 1], encoder)
                    self.assertEqual('-hwaccel' in args, encoder == 'h264_nvenc')
                    self.assertEqual(args[args.index('-i') + 1], 'my input.mkv')
                    self.assertEqual(args[-1], 'my output.mp4')

    def test_wheel_release_number_spelling(self):
        canonical = payload.wheel_version
        self.assertEqual(canonical('2026.12.06'), '2026.12.6')
        self.assertNotEqual(canonical('1.02.dev1'), canonical('1.02'))

    def test_git_destinations(self):
        self.assertEqual(payload.git_path('vim-tmux-navigator', {'destination': 'unused'}),
                         'tmux/vim-tmux-navigator')
        self.assertEqual(payload.git_path('vim-YouCompleteMe', {'destination': '~/vim/pack/start/YCM'}),
                         'vim/pack/start/YCM')

    def test_ycm_gitlink_must_match_the_recursive_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            subprocess.run(['git', '-C', str(root), 'update-index', '--add', '--cacheinfo',
                            '160000,' + 'a' * 40 + ',third_party/ycmd'], check=True)
            tree = subprocess.check_output(['git', '-C', str(root), 'write-tree'], text=True).strip()
            builder = payload.Build.__new__(payload.Build)
            builder.env = os.environ.copy()
            with self.assertRaisesRegex(ValueError, 'submodules disagree with the lock'):
                builder.export_git_submodules('vim-YouCompleteMe', {'commit': tree, 'submodules': {}}, root, root)

    def test_tar_does_not_emit_hardlinks_for_shared_wheel_cache_inodes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'first').write_text('same inode')
            os.link(root / 'first', root / 'second')
            output = io.BytesIO()
            with payload.PortableTar.open(fileobj=output, mode='w') as writer:
                writer.add(root / 'first', arcname='first')
                writer.add(root / 'second', arcname='second')
            output.seek(0)
            with tarfile.open(fileobj=output) as reader:
                members = tar_members(reader)
                self.assertEqual(len(members), 2)
                self.assertTrue(all(m.isfile() and m.uid == m.gid == m.mtime == 0 for m in members.values()))

    def test_existing_private_build_home_is_not_treated_as_a_verified_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / '.build-work' / 'build-home').mkdir(parents=True)
            base = 'almalinux-9.9-x86_64-observed'
            with self.assertRaises(FileExistsError):
                payload.Build(root, base, base)
            self.assertFalse((root / 'staged').exists())

    def test_partial_report_times_successful_and_failed_steps(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            base = 'almalinux-9.9-x86_64-observed'
            builder = payload.Build(Path(temp), base, base)
            builder.policy = {'components': [], 'git': [], 'commands': [], 'payload_dirs': []}
            builder.attempt('fixture-ok', lambda: None)

            def fail():
                raise ValueError('fixture failure')

            builder.attempt('fixture-blocked', fail)
            self.assertEqual(builder.finish(), 2)
            report = read_json(builder.bundle / 'build-report.json')
        self.assertEqual(report['timings']['fixture-ok']['status'], 'ok')
        self.assertEqual(report['timings']['fixture-blocked']['status'], 'failed')
        self.assertEqual(report['timings']['package/payload']['status'], 'ok')
        self.assertTrue(all(row['seconds'] >= 0 for row in report['timings'].values()))

    def test_complete_build_prints_and_records_pinned_target_media(self):
        with tempfile.TemporaryDirectory() as temp:
            base = 'almalinux-9.9-x86_64-observed'
            builder = payload.Build(Path(temp), base, base)
            builder.policy = {'components': [], 'git': [], 'commands': [], 'payload_dirs': []}
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(builder.finish(), 0)
            spec = read_json(builder.bundle / 'deployment.json')
            media = spec['target_media']
            for value in (media['docker_base']['image'], media['docker_base']['platform_manifest'],
                          media['bare_metal']['iso_url'], media['bare_metal']['sha256']):
                self.assertIn(value, output.getvalue())

    def test_pi_is_locked_as_the_core_coding_assistant(self):
        data = deploy_lock.read_lock()
        name = '@earendil-works/pi-coding-agent'
        npm = data['npm_builds'][name]
        lock = ROOT / npm['path']
        self.assertEqual(sha(lock), npm['sha256'])
        packages = json.loads(lock.read_text())['packages']
        self.assertEqual(packages['']['dependencies'], {name: data['versions'][name]})
        self.assertIn(npm['command'], packages[f'node_modules/{name}']['bin'])
        self.assertIn(npm['command'], data['full_policy']['commands'])
        self.assertIn(name, data['full_policy']['components'])
        self.assertNotIn('aider', data['full_policy']['commands'])
        self.assertNotIn('vim-zai.vim', data['git_groups']['vim'])

    def test_joplin_cli_is_not_part_of_core(self):
        data = deploy_lock.read_lock()
        self.assertNotIn('joplin', data['full_policy']['components'])
        self.assertNotIn('joplin', data['full_policy']['commands'])
        self.assertNotIn('joplin', data.get('npm_builds', {}))

    def test_elixir_requires_the_exact_bundled_otp_runtime(self):
        builder = payload.Build.__new__(payload.Build)
        builder.data = {'elixir_build': {'otp_version': '29.0.5'}, 'versions': {'erlang': '29.0.5'}}
        for components in ({}, {'erlang': {'version': '29.0.4'}}):
            with self.subTest(components=components):
                builder.spec = {'components': components}
                with self.assertRaisesRegex(ValueError, 'exact bundled Erlang'):
                    builder.build_elixir()

    def test_stage_erlang_prunes_an_application_that_configure_left_as_a_stub(self):
        apps = {'compiler': '10.0.3', 'erts': '17.0.5', 'stdlib': '8.0.3'}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            installed = root / 'installed'
            (installed / 'bin').mkdir(parents=True)
            for command in ('erl', 'erlc', 'escript', 'epmd', 'erl_call'):
                payload.executable(installed / 'bin' / command, '#!/bin/sh\n')
            (installed / 'releases/29').mkdir(parents=True)
            (installed / 'releases/29/OTP_VERSION').write_text('29.0.5\n')
            for command in ('ct_run', 'dialyzer', 'typer', 'beam.smp'):
                (installed / 'erts-17.0.5/bin').mkdir(parents=True, exist_ok=True)
                payload.executable(installed / 'erts-17.0.5/bin' / command, '#!/bin/sh\n')
            for name, version in {**apps, 'odbc': '2.17'}.items():
                ebin = installed / 'lib' / f'{name}-{version}' / 'ebin'
                ebin.mkdir(parents=True)
                (ebin / f'{name}.app').write_text(f'{{vsn, "{version}"}}.\n')
            stdlib = installed / 'lib/stdlib-8.0.3/ebin/unicode_util.beam'
            stdlib.write_text('')
            source = root / 'source'
            for info in ('erts/emulator/asmjit', 'erts/emulator/pcre', 'erts/emulator/ryu',
                         'erts/emulator/zstd', 'lib/stdlib/uc_spec'):
                (source / info).mkdir(parents=True)
                (source / info / 'vendor.info').write_text('[]\n')
            builder = payload.Build.__new__(payload.Build)
            builder.stage = root / 'stage'
            (builder.stage / 'bin').mkdir(parents=True)
            builder.components = []
            builder.spec = {'components': {}}
            builder.data = {'erlang_build': {'applications': sorted(apps),
                                             'excluded_applications': ['eunit', 'odbc'],
                                             'runtime_rpms': ['fixture\t0:1.0-1\tx86_64']}}
            builder.stage_erlang(installed, {'version': '29.0.5', 'sha256': '0' * 64}, source)
            runtime = builder.stage / 'runtime/erlang'
            for name in apps:
                self.assertTrue(list(runtime.glob(f'lib/{name}-*')), name)
            self.assertFalse(list(runtime.glob('lib/odbc-*')))
            self.assertEqual([item['bom-ref'] for item in builder.components],
                             ['erlang/compiler', 'erlang/erts', 'erlang/stdlib', 'erlang'])
            erlang = builder.components[-1]
            applications = next(item['value'] for item in erlang['properties']
                                if item['name'] == 'vworkbench:applications')
            self.assertNotIn('odbc', applications)
            self.assertEqual(builder.spec['components']['erlang']['path'], 'bin/erl')
            self.assertFalse((runtime / 'bin/ct_run').exists())

    def test_source_extraction_preserves_locked_bootstrap_timestamps_on_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with tarfile.open(root / 'otp.tar', 'w') as writer:
                for name, mtime in [('compiler.beam', 100), ('parser.yrl', 50)]:
                    item = tarfile.TarInfo(name)
                    item.mtime = mtime
                    writer.addfile(item)
            payload.extract_tar(root / 'otp.tar', root / 'out', preserve_mtime=True)
            self.assertEqual((root / 'out/compiler.beam').stat().st_mtime, 100)
            self.assertEqual((root / 'out/parser.yrl').stat().st_mtime, 50)

    def test_archive_member_beneath_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with tarfile.open(root / 'unsafe.tar', 'w') as writer:
                parent = tarfile.TarInfo('dir')
                parent.type, parent.linkname = tarfile.SYMTYPE, 'other'
                writer.addfile(parent)
                writer.addfile(tarfile.TarInfo('dir/file'))
            with self.assertRaisesRegex(ValueError, 'beneath a file or symlink'):
                payload.extract_tar(root / 'unsafe.tar', root / 'out')


if __name__ == '__main__':
    unittest.main()
