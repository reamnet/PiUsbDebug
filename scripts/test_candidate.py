"""Release-only rehearsal against real commits, with a disposable checkout and no service I/O."""

from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pi_bridge import release_update
from pi_bridge.bridge import Settings
from pi_bridge.mouse_profiles import FORMAT, MouseLibrary, portable_mapping
from pi_bridge.native_repeat import RepeatSettings, lan_password
from . import pi_candidate as candidate


def rehearse(root):
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    repo, config = root / "checkout", root / "hwac-pi"
    # Pin the installer's starting main even if the developer's main moves later.
    future = root / "future.git"
    subprocess.run(["git", "clone", "-q", "--shared", "--bare", source, future], check=True)
    for ref, sha in (("refs/heads/main", candidate.BASE), ("refs/heads/local/v3.0.11", commit)):
        subprocess.run(["git", "-C", future, "update-ref", ref, sha], check=True)
    subprocess.run(["git", "clone", "-q", "--shared", "--single-branch", "--branch", "main",
                    future, repo], check=True)
    config.mkdir(mode=0o700)
    native = config / candidate.NATIVE
    native.write_text(json.dumps({"trigger": "G8", "profiles": {"Original": {"trigger": "G6"}}}))
    lan_password(config / "web-password")
    (config / "settings.json").write_text("{}")
    library = MouseLibrary(config / "settings.mouse-library.json")
    library.add({"version": 1, "format": FORMAT, "name": "Travel", "labels": {}, "device": "1234:abcd/00",
                 "settings": portable_mapping(Settings())}, "/dev/input/by-id/simulated")
    history = config / "settings.native-repeat.history.json"
    history.write_text(json.dumps({"enabled": True, "days": {}, "totals": {
        "receiver_reports": 100, "desktop_reports": 101, "queue_waits": 2}}))

    def snapshot():
        return {file.name: file.read_bytes() for file in config.iterdir()}

    def parse():
        subprocess.run([sys.executable, "-B", "-c", """
from pathlib import Path
from pi_bridge.native_repeat import RepeatSettings
from pi_bridge.service import State
from pi_bridge.mouse_profiles import MouseLibrary
from pi_bridge.mouse_history import MouseHistory
config = Path('../hwac-pi')
state = State(config / 'settings.native-repeat.json', RepeatSettings)
assert state.settings.profiles['Original']['trigger'] == 'G6'
assert len(MouseLibrary(config / 'settings.mouse-library.json').profiles) == 1
assert MouseHistory(config / 'settings.native-repeat.history.json', state).enabled
"""], check=True, cwd=repo)

    with (patch.object(candidate, "REPO", repo), patch.object(candidate, "CONFIG", config),
          patch.object(candidate, "service") as service):
        candidate.git("fetch", "--no-tags", str(future), "refs/heads/local/v3.0.11")
        assert candidate.git("rev-parse", "FETCH_HEAD") == commit
        parse()
        before = snapshot()
        dirty = repo / "unsaved"
        dirty.touch()
        try:
            candidate.switch("install", commit)
        except SystemExit as error:
            assert "local changes" in str(error)
        else:
            raise AssertionError("Dirty checkout accepted")
        service.assert_not_called()
        dirty.unlink()
        candidate.switch("install", commit)
        assert candidate.git("rev-parse", "HEAD") == commit
        assert snapshot() == before
        parse()
        settings = RepeatSettings(**json.loads(native.read_text()))
        assert not settings.pull_toggle_button
        data = asdict(settings)
        data["pull_toggle_button"] = "G9"
        data["profiles"]["Original"].update(pull_toggle_count=4, pull_toggle_ms=900, pull_toggle_button="Side")
        data["armed"] = False
        native.write_text(json.dumps(data))
        policy = config / "dashboard-auth.json"
        policy.write_text(json.dumps({"authentication_required": False}))
        parse()
        candidate.switch("rollback", commit)
        assert candidate.git("rev-parse", "HEAD") == candidate.BASE
        assert candidate.git("branch", "--show-current") == "main"
        assert not candidate.git("status", "--porcelain")
        parse()
        assert not policy.exists()
        after = snapshot()
        assert not json.loads(after[native.name])["armed"]
        assert all(after[name] == value for name, value in before.items() if name != native.name)
        backup = next(root.glob("piusbdebug-before-rollback-*"))
        assert backup.stat().st_mode & 0o777 == 0o700
        assert json.loads((backup / "hwac-pi" / candidate.NATIVE).read_text()) == data
        assert [call.args[0] for call in service.call_args_list] == ["is-active", "stop", "start", "stop", "start"]
        print("PASS v3.0.10 → detached candidate → v3.0.10 with both settings parsers and mocked service")

        # Model a future published tag in a disposable bare repository only.
        # Exercise the actual fetch/version/ancestry checks, stopping before apply.
        for ref in ("refs/heads/main", "refs/tags/v3.0.11"):
            subprocess.run(["git", "-C", future, "update-ref", ref, commit], check=True)
        stop = threading.Event()
        updater = release_update.ReleaseUpdater(repo, config / "result.json", stop, managed=True, lock_dir=root)
        with (patch.object(release_update, "latest_release", return_value="v3.0.11"),
              patch.object(release_update, "GIT_URL", str(future))):
            updater.prepare("v3.0.11")
        assert stop.is_set() and updater.pending, updater.result
        tag, old, target, lease = updater.pending
        with lease:
            assert (tag, old, target) == ("v3.0.11", candidate.BASE, commit)
            assert candidate.git("rev-parse", "HEAD") == old
        print("PASS stable updater preflight against disposable release metadata")

        earlier = "ebffb1b3630cb687960b7cc2dd60cb4cf9dc73d0"
        candidate.switch("install", earlier)
        native.write_text(json.dumps(data))
        policy.write_text(json.dumps({"authentication_required": False}))
        before = snapshot()
        service.reset_mock()
        try:
            candidate.switch("return-to-main", earlier)
        except SystemExit as error:
            assert "Published tag" in str(error)
        else:
            raise AssertionError("Wrong release accepted")
        service.assert_not_called()
        candidate.switch("return-to-main", commit)
        assert candidate.git("rev-parse", "HEAD") == commit
        assert candidate.git("branch", "--show-current") == "main"
        assert not candidate.git("status", "--porcelain")
        assert [call.args[0] for call in service.call_args_list] == ["is-active", "stop", "start"]
        assert snapshot() == before
        parse()
        assert updater.clean_head() == commit
        print("PASS detached checkpoint → stable main with policy and gesture preserved")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        rehearse(Path(folder))
