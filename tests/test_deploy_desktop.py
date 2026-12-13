import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from vworkbench import deploy_desktop as desktop
from vworkbench.deploy_lock import read_lock
from vworkbench.files import sha


class DesktopExtrasTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        script = b'#!/bin/sh\nexit 0\n'
        payload = self.root / 'payload.tar'
        with tarfile.open(payload, 'w') as archive:
            entry = tarfile.TarInfo('bin/firefox')
            entry.mode, entry.size = 0o755, len(script)
            archive.addfile(entry, io.BytesIO(script))
        sbom = self.root / 'sbom.cdx.json'
        sbom.write_text(json.dumps({'bomFormat': 'CycloneDX', 'components': [
            {'name': 'firefox', 'version': '123.4.5'}]}))
        self.release = {'components': {'firefox': '123.4.5'},
                        'payload_sha256': sha(payload), 'sbom_sha256': sha(sbom)}
        self.config = {'apps': {'firefox': 'firefox'}, 'releases': {'fixture': self.release}}

    def test_core_does_not_require_desktop_apps_or_services(self):
        lock = read_lock()
        desktop = {app for target in lock['desktop_extras'].values() for app in target['apps']}
        self.assertFalse(desktop.intersection(lock['full_policy']['components']))
        self.assertFalse(lock['full_policy']['base_flatpaks'])
        self.assertFalse({'snapd', 'xclip', 'xsel'}.intersection(lock['full_policy']['base_rpms']))
        self.assertTrue({'@earendil-works/pi-coding-agent', 'ffmpeg', 'ocr'} <= set(lock['full_policy']['components']))

    def test_optional_profile_checks_and_activates_separately_and_reruns(self):
        with patch.object(desktop, 'require_target'), \
                patch.object(Path, 'home', return_value=self.home):
            desktop.deploy('almalinux', self.config, 'fixture', self.root, check=True)
            self.assertFalse((self.home / '.local').exists())
            for _ in range(2):
                desktop.deploy('almalinux', self.config, 'fixture', self.root)
        share = self.home / '.local/share/vworkbench'
        self.assertFalse((share / 'current').exists())
        self.assertTrue((share / 'desktop/almalinux/current/bin/firefox').is_file())

    def test_rejects_missing_profile_tampering_and_unlocked_app(self):
        with self.assertRaisesRegex(ValueError, 'no sealed'):
            desktop.deploy('wsl2', self.config, 'missing', self.root)
        (self.root / 'payload.tar').write_bytes(b'not the locked payload')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            desktop.deploy('wsl2', self.config, 'fixture', self.root)
        self.release['components']['other-app'] = '1.2.3'
        with self.assertRaisesRegex(ValueError, 'outside this platform'):
            desktop.deploy('wsl2', self.config, 'fixture', self.root)
        self.assertFalse((self.home / '.local').exists())

    @unittest.skipUnless(Path('/.dockerenv').exists(), 'requires Docker')
    def test_docker_is_not_a_visual_target(self):
        for target in ('almalinux', 'wsl2'):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'container'):
                desktop.require_target(target)


if __name__ == '__main__':
    unittest.main()
