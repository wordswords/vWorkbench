"""Regression tests for an ordinary clean home, without a real release build."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ZSH = shutil.which('zsh')
TMUX = shutil.which('tmux')


class UserConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='workbench user ')
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.release = self.home / '.local/share/vworkbench/current'
        self.tools = self.release / 'bin'
        self.tools.mkdir(parents=True)
        self.env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'TERM': 'xterm-256color'}

    def executable(self, name, script):
        path = self.tools / name
        path.write_text('#!/bin/sh\n' + script)
        path.chmod(0o755)
        return path

    def run_command(self, *args):
        return subprocess.run(args, env=self.env, cwd=self.home, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=15, check=True)

    @unittest.skipUnless(ZSH, 'requires Zsh')
    def test_pi_prefers_sealed_release_and_falls_back_to_standalone_install(self):
        shutil.copyfile(ROOT / '.zshenv', self.home / '.zshenv')
        sealed = self.executable('pi', 'echo sealed\n')
        standalone = self.home / '.pi/agent/bin/pi'
        standalone.parent.mkdir(parents=True)
        standalone.write_text('#!/bin/sh\necho standalone\n')
        standalone.chmod(0o755)
        self.assertEqual(self.run_command(ZSH, '-c', 'pi').stdout.strip(), 'sealed')
        sealed.unlink()
        self.assertEqual(self.run_command(ZSH, '-c', 'pi').stdout.strip(), 'standalone')

    @unittest.skipUnless(ZSH, 'requires Zsh')
    def test_login_and_noninteractive_shell_work_without_rust_or_network(self):
        for dotfile in ('.zshenv', '.zshrc'):
            shutil.copyfile(ROOT / dotfile, self.home / dotfile)
        (self.home / '.p10k.zsh').touch()
        vim = self.executable('vim', 'exit 0\n')
        self.executable('curl', 'touch "$HOME/unexpected-network-call"; exit 1\n')
        self.executable('jira', 'touch "$HOME/unexpected-network-call"; exit 1\n')
        framework = self.release / 'oh-my-zsh'
        framework.mkdir()
        (framework / 'oh-my-zsh.sh').write_text('touch "$ZSH_CACHE_DIR/completions/fixture"\n')
        for flags in ('-c', '-ilc'):
            with self.subTest(flags=flags):
                # Ignore the system's optional /etc/zlogout terminal clear.
                result = self.run_command(ZSH, flags, 'command -v vim; print -r -- "$LANG"; unsetopt RCS')
                self.assertEqual(result.stdout.splitlines(), [str(vim), 'C.UTF-8'])
                self.assertFalse(result.stderr)
        cache = self.home / '.cache/vworkbench/oh-my-zsh/completions'
        self.assertTrue((cache / 'fixture').is_file())
        self.assertEqual(cache.stat().st_mode & 0o777, 0o700)
        self.assertFalse((framework / 'cache').exists())
        self.assertFalse((self.home / 'unexpected-network-call').exists())

    @unittest.skipUnless(ZSH, 'requires Zsh')
    def test_prompt_compilation_uses_external_cache_keyed_by_release(self):
        for dotfile in ('.zshenv', '.zshrc'):
            shutil.copyfile(ROOT / dotfile, self.home / dotfile)
        first = self.release.parent / 'releases/first-seal'
        first.parent.mkdir()
        self.release.rename(first)
        self.release.symlink_to(first, target_is_directory=True)
        framework = first / 'oh-my-zsh'
        theme = framework / 'custom/themes/powerlevel10k'
        theme.mkdir(parents=True)
        (theme / 'powerlevel10k.zsh-theme').write_text('fixture\n')
        (framework / 'oh-my-zsh.sh').write_text('''
            theme=${POWERLEVEL9K_INSTALLATION_DIR:-$ZSH/custom/themes/powerlevel10k}
            touch "$theme/compiled.zwc"
            print -r -- "$GITSTATUS_AUTO_INSTALL"
        ''')
        cache = self.home / 'custom cache'
        self.env['XDG_CACHE_HOME'] = str(cache)
        second = first.with_name('second-seal')
        shutil.copytree(first, second)
        for release in (first, first, second):
            self.release.unlink()
            self.release.symlink_to(release, target_is_directory=True)
            result = self.run_command(ZSH, '-ilc', 'unsetopt RCS')
            self.assertEqual(result.stdout.splitlines(), ['0'])
            self.assertFalse(result.stderr)
            self.assertFalse(list(release.rglob('*.zwc')))
            self.assertTrue((cache / f'vworkbench/oh-my-zsh/powerlevel10k-{release.name}/compiled.zwc').is_file())

    @unittest.skipUnless(ZSH and TMUX, 'requires Zsh and tmux')
    def test_tmux_can_copy_and_paste_headlessly(self):
        socket = str(self.home / 'tmux.socket')
        args = (TMUX, '-S', socket, '-f', str(ROOT / '.tmux.conf'))
        self.run_command(*args, 'new-session', '-d', '-s', 'fixture', 'sleep 30')
        try:
            copy_bindings = self.run_command(*args, 'list-keys', '-T', 'copy-mode-vi').stdout
            paste_bindings = self.run_command(*args, 'list-keys', '-T', 'prefix', 'v').stdout
            self.assertRegex(copy_bindings, r'(?m)\by\s+send-keys -X copy-selection-and-cancel$')
            self.assertRegex(paste_bindings, r'(?m)\bv\s+paste-buffer$')
            self.run_command(*args, 'set-buffer', 'headless copy')
            self.assertEqual(self.run_command(*args, 'show-buffer').stdout, 'headless copy')
        finally:
            self.run_command(*args, 'kill-server')
