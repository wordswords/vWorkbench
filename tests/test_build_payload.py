"""Tests for staging invariants, without downloading build inputs."""

import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BUILD = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/build-payload.py'))


class PayloadBuilderTests(unittest.TestCase):
    def test_default_build_uses_a_fresh_directory_and_embeds_host_inventory(self):
        main = BUILD['main']
        data = BUILD['LOCK']['read_lock']()
        state = data['platform_bases']['almalinux-9.9-x86_64-observed']
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, 'cwd', return_value=Path(temp)), \
             patch.dict(BUILD['FULL'], local_build_state=lambda data: state), \
             patch.dict(main.__globals__, build_payload=lambda build: builds.append(build) or 2), \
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
        main = BUILD['main']
        base = 'almalinux-9.9-x86_64-observed'
        data = BUILD['LOCK']['read_lock']()
        data['platform_bases']['other'] = data['platform_bases'][base]
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
             patch.dict(BUILD['LOCK'], read_lock=lambda: data), \
             patch.dict(main.__globals__, build_payload=lambda build: specs.append(build.spec) or 0):
            specs = []
            self.assertEqual(main([str(Path(temp) / 'same'), base]), 0)
            self.assertEqual(main([str(Path(temp) / 'distinct'), base, 'other']), 0)
        self.assertEqual([(s['base'], s['result']) for s in specs], [(base, base), (base, 'other')])

    def test_smoke_invocation_reads_only_explicit_fixture_input(self):
        script = '''
import runpy, sys
invoke = runpy.run_path(sys.argv[1])['invoke']
read = (sys.executable, '-c', 'import sys; print(repr(sys.stdin.read()))')
assert invoke(*read) == "''\\n"
assert invoke(*read, stdin='fixture') == "'fixture'\\n"
assert sys.stdin.read() == 'caller input'
'''
        subprocess.run([sys.executable, '-B', '-c', script, BUILD['__file__']],
                       input='caller input', text=True, check=True, timeout=10)

    def test_wheel_release_number_spelling(self):
        canonical = BUILD['wheel_version']
        self.assertEqual(canonical('2026.12.06'), '2026.12.6')
        self.assertNotEqual(canonical('1.02.dev1'), canonical('1.02'))

    def test_git_destinations(self):
        self.assertEqual(BUILD['git_path']('vim-tmux-navigator', {'destination': 'unused'}),
                         'tmux/vim-tmux-navigator')
        self.assertEqual(BUILD['git_path']('vim-YouCompleteMe', {'destination': '~/vim/pack/start/YCM'}),
                         'vim/pack/start/YCM')

    def test_ycm_gitlink_must_match_the_recursive_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            subprocess.run(['git', '-C', str(root), 'update-index', '--add', '--cacheinfo',
                            '160000,' + 'a' * 40 + ',third_party/ycmd'], check=True)
            tree = subprocess.check_output(['git', '-C', str(root), 'write-tree'], text=True).strip()
            builder = BUILD['Build'].__new__(BUILD['Build'])
            builder.env = os.environ.copy()
            with self.assertRaisesRegex(ValueError, 'submodules disagree with the lock'):
                builder.export_git_submodules('vim-YouCompleteMe', {'commit': tree, 'submodules': {}}, root, root)

    def test_tar_does_not_emit_hardlinks_for_shared_wheel_cache_inodes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'first').write_text('same inode')
            os.link(root / 'first', root / 'second')
            output = io.BytesIO()
            with BUILD['PortableTar'].open(fileobj=output, mode='w') as writer:
                writer.add(root / 'first', arcname='first')
                writer.add(root / 'second', arcname='second')
            output.seek(0)
            with tarfile.open(fileobj=output) as reader:
                members = BUILD['FULL']['tar_members'](reader)
                self.assertEqual(len(members), 2)
                self.assertTrue(all(m.isfile() and m.uid == m.gid == m.mtime == 0 for m in members.values()))

    def test_existing_private_build_home_is_not_treated_as_a_verified_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / '.build-work' / 'build-home').mkdir(parents=True)
            base = 'almalinux-9.9-x86_64-observed'
            with self.assertRaises(FileExistsError):
                BUILD['Build'](root, base, base)
            self.assertFalse((root / 'staged').exists())

    def test_complete_build_prints_and_records_pinned_target_media(self):
        with tempfile.TemporaryDirectory() as temp:
            base = 'almalinux-9.9-x86_64-observed'
            builder = BUILD['Build'](Path(temp), base, base)
            builder.policy = {'components': [], 'git': [], 'commands': [], 'payload_dirs': []}
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(builder.finish(), 0)
            spec = BUILD['FULL']['read_json'](builder.bundle / 'deployment.json')
            media = spec['target_media']
            for value in (media['docker_base']['image'], media['docker_base']['platform_manifest'],
                          media['bare_metal']['iso_url'], media['bare_metal']['sha256']):
                self.assertIn(value, output.getvalue())

    def test_pi_is_locked_as_the_core_coding_assistant(self):
        data = BUILD['LOCK']['read_lock']()
        name = '@earendil-works/pi-coding-agent'
        npm = data['npm_builds'][name]
        lock = BUILD['ROOT'] / npm['path']
        self.assertEqual(BUILD['FULL']['sha'](lock), npm['sha256'])
        packages = json.loads(lock.read_text())['packages']
        self.assertEqual(packages['']['dependencies'], {name: data['versions'][name]})
        self.assertIn(npm['command'], packages[f'node_modules/{name}']['bin'])
        self.assertIn(npm['command'], data['full_policy']['commands'])
        self.assertIn(name, data['full_policy']['components'])
        self.assertNotIn('aider', data['full_policy']['commands'])
        self.assertNotIn('vim-zai.vim', data['git_groups']['vim'])

    def test_joplin_cli_is_not_part_of_core(self):
        data = BUILD['LOCK']['read_lock']()
        self.assertNotIn('joplin', data['full_policy']['components'])
        self.assertNotIn('joplin', data['full_policy']['commands'])
        self.assertNotIn('joplin', data.get('npm_builds', {}))

    def test_elixir_requires_the_exact_bundled_otp_runtime(self):
        builder = BUILD['Build'].__new__(BUILD['Build'])
        builder.data = {'elixir_build': {'otp_version': '29.0.5'}, 'versions': {'erlang': '29.0.5'}}
        for components in ({}, {'erlang': {'version': '29.0.4'}}):
            with self.subTest(components=components):
                builder.spec = {'components': components}
                with self.assertRaisesRegex(ValueError, 'exact bundled Erlang'):
                    builder.build_elixir()

    def test_source_extraction_preserves_locked_bootstrap_timestamps_on_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with tarfile.open(root / 'otp.tar', 'w') as writer:
                for name, mtime in [('compiler.beam', 100), ('parser.yrl', 50)]:
                    item = tarfile.TarInfo(name)
                    item.mtime = mtime
                    writer.addfile(item)
            BUILD['extract_tar'](root / 'otp.tar', root / 'out', preserve_mtime=True)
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
                BUILD['extract_tar'](root / 'unsafe.tar', root / 'out')


if __name__ == '__main__':
    unittest.main()
