import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("deploy_lock", ROOT / "bin/deploy-lock.py")
lock = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lock)


class DeployLockTests(unittest.TestCase):
    def test_checkout_does_not_follow_remote_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = root / "origin"
            origin.mkdir()
            subprocess.run(["git", "init", "-q", str(origin)], check=True)
            payload = origin / "payload"
            def commit(text):
                payload.write_text(text)
                subprocess.run(["git", "-C", str(origin), "add", "payload"], check=True)
                subprocess.run(["git", "-C", str(origin), "-c", "user.name=Test",
                                "-c", "user.email=test@example.invalid", "commit", "-qm", text], check=True)
                return lock.output("git", "-C", str(origin), "rev-parse", "HEAD")
            first = commit("locked")
            commit("newer")
            dest = root / "checkout"
            entry = {"url": origin.as_uri(), "commit": first}
            lock.checkout(entry, dest)
            self.assertEqual((dest / "payload").read_text(), "locked")
            lock.checkout(entry, dest)
            (dest / "payload").write_text("local change")
            with self.assertRaisesRegex(ValueError, "won't replace"):
                lock.checkout(entry, dest)
            self.assertEqual((dest / "payload").read_text(), "local change")
            with self.assertRaisesRegex(ValueError, "no full commit"):
                lock.checkout({"url": origin.as_uri(), "commit": "main"}, root / "unlocked")
            self.assertFalse((root / "unlocked").exists())

    def test_bad_artifact_digest_preserves_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "artifact"
            dest.write_text("existing")
            data = {"versions": {"tool": "1.2.3"}, "artifacts": {
                "tool": {"version": "1.2.3", "url": "https://example.invalid/tool", "sha256": "0" * 64}
            }}

            def fake_download(argv, **kwargs):
                Path(argv[argv.index("-o") + 1]).write_text("unverified download")

            with patch.object(lock.subprocess, "run", side_effect=fake_download):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    lock.fetch_artifact(data, "tool", dest)
            self.assertEqual(dest.read_text(), "existing")
            self.assertEqual(list(Path(tmp).iterdir()), [dest])

    def test_legacy_installers_are_gated(self):
        for script in lock.read_lock()["blocked"]:
            if script.endswith((".sh", ".zsh")):
                with self.subTest(script=script):
                    lines = (ROOT / script).read_text().splitlines()
                    self.assertIn(f"block {script}", "\n".join(lines[:6]))

    def test_playwright_ffmpeg_allows_only_the_exact_locked_integer_revision(self):
        data = {'versions': {'playwright-ffmpeg': '1011', 'other': '1011'},
                'artifacts': {'playwright-ffmpeg': {'revision': '1011'}}}
        self.assertEqual(lock.pinned_version(data, 'playwright-ffmpeg'), '1011')
        with self.assertRaisesRegex(ValueError, 'no exact release'):
            lock.pinned_version(data, 'other')
        data['artifacts']['playwright-ffmpeg']['revision'] = '1012'
        with self.assertRaisesRegex(ValueError, 'no exact release'):
            lock.pinned_version(data, 'playwright-ffmpeg')

    def test_ffmpeg_snapshot_version_must_match_the_pinned_full_commit(self):
        commit = 'e31778ac9ca14d76061f2bc23517a3e0824094e3'
        data = {'versions': {'ffmpeg': '9.1.git-e31778ac9ca1'},
                'git': {'ffmpeg': {'commit': commit}},
                'ffmpeg_build': {'source_release': '9.1.git'}}
        self.assertEqual(lock.pinned_version(data, 'ffmpeg'), '9.1.git-e31778ac9ca1')
        for bad_commit in ('e31778ac9ca1', '0' * 40):
            data['git']['ffmpeg']['commit'] = bad_commit
            with self.assertRaisesRegex(ValueError, 'exact commit-backed version'):
                lock.pinned_version(data, 'ffmpeg')

    def test_release_rejects_moving_channels(self):
        with self.assertRaisesRegex(ValueError, "no exact release"):
            lock.pinned_version({"versions": {"tool": "1.2-latest"}}, "tool")


if __name__ == "__main__":
    unittest.main()
