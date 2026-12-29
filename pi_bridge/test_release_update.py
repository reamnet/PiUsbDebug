from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

from . import release_update as release


class ReleaseMetadataTests(unittest.TestCase):
    def test_reads_only_stable_published_versions(self):
        for metadata, valid in (
            ({"tag_name": "v3.1.0", "draft": False, "prerelease": False}, True),
            ({"tag_name": "v3.1.0-rc.1", "draft": False, "prerelease": True}, False),
            ({"tag_name": "v3.1.0", "draft": True, "prerelease": False}, False),
            ({"tag_name": "refs/heads/main", "draft": False, "prerelease": False}, False),
        ):
            data = BytesIO(json.dumps(metadata).encode())
            with self.subTest(metadata=metadata), patch.object(release, "urlopen", return_value=data) as open_url:
                if valid:
                    self.assertEqual(release.latest_release(), "v3.1.0")
                else:
                    with self.assertRaises(ValueError):
                        release.latest_release()
                self.assertEqual(open_url.call_args.args[0].full_url, release.RELEASE_API)


class ReleaseApplicationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.origin = self.root / "origin"
        self.checkout = self.root / "checkout"
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "main")
        (self.origin / "pi_bridge").mkdir()
        self.record_release("v3.0.0")
        self.git(self.root, "clone", "-q", "--single-branch", str(self.origin), str(self.checkout))
        self.profile = self.root / "settings.native-repeat.json"
        self.saved_g8 = b'{"trigger":"G8","cps":13,"hold_min":35,"hold_max":50}\n'
        self.profile.write_bytes(self.saved_g8)
        self.record_release("v3.0.1")
        self.stop = threading.Event()
        self.result = self.root / "release-result.json"
        self.updater = release.ReleaseUpdater(self.checkout, self.result, self.stop, managed=True, lock_dir=self.root)
        network = patch.object(release, "latest_release", return_value="v3.0.1")
        self.latest = network.start()
        self.addCleanup(network.stop)
        remote = patch.object(release, "GIT_URL", str(self.origin))
        remote.start()
        self.addCleanup(remote.stop)

    @staticmethod
    def git(directory, *args):
        return subprocess.run(["git", "-C", str(directory), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    def record_release(self, tag):
        (self.origin / release.VERSION_FILE).write_text(tag + "\n")
        self.git(self.origin, "add", release.VERSION_FILE)
        self.git(self.origin, "commit", "-qm", tag)
        self.git(self.origin, "tag", "-a", tag, "-m", tag)

    def test_manual_check_bypasses_cache_and_coalesces_overlapping_requests(self):
        self.latest.return_value = "v3.0.0"
        self.updater.check()
        status = self.updater.status()
        self.assertFalse(status["available"])
        self.assertIsNotNone(status["checked_at"])
        self.latest.assert_called_once()

        allow_response = threading.Event()
        finished = threading.Event()
        real_check = self.updater.check

        def next_release():
            allow_response.wait(2)
            return "v3.0.1"

        def run_check():
            real_check()
            finished.set()

        self.latest.side_effect = next_release
        with patch.object(self.updater, "check", side_effect=run_check) as worker:
            try:
                self.updater.request(None, {"update_action": "check"}.get)
                self.assertTrue(self.updater.status()["checking"])
                self.updater.request(None, {"update_action": "check"}.get)
            finally:
                allow_response.set()
            self.assertTrue(finished.wait(2))
            worker.assert_called_once()
        self.assertEqual(self.latest.call_count, 2)
        self.assertTrue(self.updater.status()["available"])
        self.assertFalse(self.stop.is_set())

    def test_prepare_leaves_active_code_in_place_until_bridge_stops(self):
        self.updater.check()
        self.assertTrue(self.updater.status()["available"])
        self.updater.request(None, {"update_action": "install"}.get)
        self.assertTrue(self.stop.wait(5))
        self.assertEqual((self.checkout / release.VERSION_FILE).read_text().strip(), "v3.0.0")
        self.updater.finish()
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.git(self.origin, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.checkout, "branch", "--show-current"), "main")
        self.assertEqual(self.profile.read_bytes(), self.saved_g8)
        restarted = release.ReleaseUpdater(self.checkout, self.result, threading.Event(), managed=True, lock_dir=self.root)
        restarted.check()
        self.assertFalse(restarted.status()["available"])
        self.assertEqual(restarted.status()["result"], "Installed v3.0.1.")

    def test_dirty_checkout_is_preserved_and_keeps_running(self):
        source = self.checkout / release.VERSION_FILE
        source.write_text("v3.0.0\nLocal edit\n")
        self.updater.prepare("v3.0.1")
        self.assertFalse(self.stop.is_set())
        self.assertIsNone(self.updater.pending)
        self.assertIn("local PiUsbDebug checkout changes", self.updater.result)
        self.assertEqual(source.read_text(), "v3.0.0\nLocal edit\n")

    def test_diverged_checkout_is_preserved(self):
        extra = self.checkout / "local.md"
        extra.write_text("Local work\n")
        self.git(self.checkout, "add", extra.name)
        self.git(self.checkout, "commit", "-qm", "local changes")
        self.updater.prepare("v3.0.1")
        self.assertFalse(self.stop.is_set())
        self.assertIsNone(self.updater.pending)
        self.assertIn("cannot fast-forward", self.updater.result)
        self.assertEqual(extra.read_text(), "Local work\n")

    def test_changed_release_rejects_install_without_stopping_bridge(self):
        self.latest.return_value = "v3.0.2"
        self.updater.prepare("v3.0.1")
        self.assertFalse(self.stop.is_set())
        self.assertIn("release changed", self.updater.result)

    def test_local_edit_between_download_and_restart_prevents_merge(self):
        self.updater.prepare("v3.0.1")
        self.assertTrue(self.stop.is_set())
        source = self.checkout / release.VERSION_FILE
        source.write_text("v3.0.0\nEdit after download\n")
        self.updater.finish()
        self.assertEqual(source.read_text(), "v3.0.0\nEdit after download\n")
        self.assertIn("local PiUsbDebug checkout changes", self.updater.result)

    def test_candidate_checkout_and_mismatched_version_cannot_install(self):
        self.git(self.checkout, "switch", "--detach", "HEAD")
        self.updater.prepare("v3.0.1")
        self.assertFalse(self.stop.is_set())
        self.assertIn("main", self.updater.result)
        self.git(self.checkout, "switch", "main")
        self.git(self.origin, "tag", "v3.0.2")
        self.latest.return_value = "v3.0.2"
        self.updater.prepare("v3.0.2")
        self.assertFalse(self.stop.is_set())
        self.assertIn("does not match", self.updater.result)
        self.assertEqual(self.profile.read_bytes(), self.saved_g8)

    def test_private_backup_uses_shutdown_state_and_retains_previous_revision(self):
        old = self.git(self.checkout, "rev-parse", "HEAD")
        for path in self.updater.backup_files():
            if path != self.profile:
                path.write_bytes(path.name.encode())
        self.updater.prepare("v3.0.1")
        target = self.root / "settings.pre-update.zip"
        self.assertFalse(target.exists())
        history = self.root / "settings.native-repeat.history.json"
        history.write_bytes(b'{"totals":{"receiver_reports":821}}')
        self.updater.finish()
        self.assertEqual(self.git(self.checkout, "rev-parse", release.PREVIOUS_REF), old)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        with release.ZipFile(target) as archive:
            self.assertEqual(json.loads(archive.read("revision.json")), {"previous": old, "target": "v3.0.1"})
            for path in self.updater.backup_files():
                self.assertEqual(archive.read(path.name), path.read_bytes())
            self.assertEqual(len(archive.namelist()), 7)

    def test_low_space_before_or_after_fetch_keeps_service_running(self):
        with patch.object(release.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            self.updater.prepare("v3.0.1")
            self.latest.assert_not_called()
            self.assertIn("Insufficient free space", self.updater.result)
            self.assertFalse(self.stop.is_set())
            enough = SimpleNamespace(free=2 * release.SPACE_MARGIN)
            low = SimpleNamespace(free=release.SPACE_MARGIN)
            usage.side_effect = [enough, enough, enough, low]
            self.updater.prepare("v3.0.1")
            self.latest.assert_called_once()
            self.assertIn("Insufficient free space", self.updater.result)
            self.assertFalse(self.stop.is_set())

    def test_link_in_backup_set_rejected(self):
        (self.root / "web-password").symlink_to(self.profile)
        self.updater.prepare("v3.0.1")
        self.assertFalse(self.stop.is_set())
        self.assertIn("non-regular", self.updater.result)

    def test_interrupted_snapshot_preserves_previous_archive_and_revision(self):
        target = self.root / "settings.pre-update.zip"
        target.write_bytes(b"earlier backup")
        old = self.git(self.checkout, "rev-parse", "HEAD")
        self.updater.prepare("v3.0.1")
        self.assertTrue(self.stop.is_set())
        files = set(self.root.iterdir())
        with patch.object(release.os, "fsync", side_effect=OSError("disk full")):
            self.updater.finish()
        self.assertEqual(set(self.root.iterdir()) - files, {self.result})
        self.assertEqual(target.read_bytes(), b"earlier backup")
        self.assertEqual(self.profile.read_bytes(), self.saved_g8)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), old)
        self.assertIn("private configuration backup", self.updater.result)

    def test_changed_checkout_during_backup_blocks_merge(self):
        snapshot = self.updater.backup

        def changed(*args):
            snapshot(*args)
            (self.checkout / "local").touch()

        self.updater.prepare("v3.0.1")
        with patch.object(self.updater, "backup", changed):
            self.updater.finish()
        self.assertIn("local PiUsbDebug checkout changes", self.updater.result)
        self.assertEqual((self.checkout / release.VERSION_FILE).read_text().strip(), "v3.0.0")

    def test_release_outside_published_main_rejected(self):
        self.git(self.origin, "switch", "-c", "unmerged")
        self.record_release("v3.0.2")
        self.latest.return_value = "v3.0.2"
        self.updater.prepare("v3.0.2")
        self.assertFalse(self.stop.is_set())
        self.assertIn("cannot fast-forward", self.updater.result)
