"""Offline release rehearsal. Run from the candidate HEAD with the development venv.

The driver only controls external inputs. Fresh workers import the checkout on
disk, including its unmodified dashboard, updater and managed shutdown path.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

BASE = "a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007"
SOURCE = Path(__file__).resolve().parents[1]
HOST = "127.0.0.2"  # Keep network authentication enabled on a loopback address.
URL = "https://github.com/reamnet/PiUsbDebug.git"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def worker(root, port, fault):
    import errno
    from io import BytesIO
    from types import SimpleNamespace
    from unittest.mock import patch
    import urllib.request

    def event(text):
        with (root / "events").open("a") as log:
            print(text, file=log)

    def metadata(request, timeout):
        assert request.full_url == "https://api.github.com/repos/reamnet/PiUsbDebug/releases/latest"
        event("discover")
        tag = (root / "latest").read_text()
        return BytesIO(json.dumps({"tag_name": tag, "draft": False, "prerelease": "-rc" in tag}).encode())

    # Substitute the HTTP transport before importing the installed code.
    urllib.request.urlopen = metadata
    from pi_bridge import gadgetfs_probe, mouse_menu, mouse_runtime as runtime, release_update
    from pi_bridge.native_mouse import mouse_report
    from pi_bridge.native_repeat import repeat_settings
    from pi_bridge.test_native_repeat import C547_DESCRIPTOR

    assert Path(release_update.__file__).resolve() == Path.cwd() / "pi_bridge/release_update.py"
    version = Path("pi_bridge/VERSION").read_text().strip()
    event("boot " + version)
    args = SimpleNamespace(config=root / "config/settings.json", port=port, listen=HOST)
    runtime.GADGET = root / "no-gadget"
    receiver = root / "receiver"
    receiver.mkdir(exist_ok=True)
    for key, value in (("idVendor", "046d"), ("idProduct", "c547"), ("speed", "12")):
        (receiver / key).write_text(value)

    def usb_input_path(name):
        assert name == "simulated"
        event("selected receiver")
        return None, receiver

    gadgetfs_probe.usb_input_path = usb_input_path
    mouse_menu.connected_mice = lambda: {}
    runtime.custom_gadget = lambda *a: sys.exit("Hardware access forbidden")

    def relay(menu):
        event("serving " + version)
        assert menu.stop.wait(90)
        assert Path("pi_bridge/VERSION").read_text().strip() == version
        event("relay released")
        if fault == "power":
            os._exit(75)  # Verified fetch, interrupted before finish() applies it.

    def native(args, menu):
        if fault == "startup":
            sys.exit(76)
        with repeat_settings(args.config.with_suffix(".native-repeat.json"), port,
                             mouse_report(C547_DESCRIPTOR, 16), listen=HOST, menu=menu):
            relay(menu)
        return 0

    def custom(args, menu):
        profile = menu.library.profiles[menu.started]
        state = runtime.State()
        state.settings = runtime.decode_mapping(profile["document"]["settings"], profile["receiver"])
        with runtime.open_menu(args, menu, state):
            relay(menu)
        return 0

    runtime.run_custom = custom
    run = subprocess.run

    def command(cmd, *a, **kw):
        if cmd[0] == "git" and len(cmd) > 3 and cmd[3] in ("fetch", "merge"):
            event(cmd[3])
            if cmd[3] == "fetch":
                assert URL in cmd and "--atomic" in cmd
                if (root / "fail-download").exists():
                    raise subprocess.CalledProcessError(128, cmd, stderr="simulated network outage")
                if (root / "hold").exists():
                    for _ in range(200):
                        if not (root / "hold").exists():
                            break
                        time.sleep(.05)
            if cmd[3] == "merge" and fault == "disk":
                raise OSError(errno.ENOSPC, "simulated disk full before merge")
        return run(cmd, *a, **kw)

    with patch("os.geteuid", return_value=0), patch("subprocess.run", command):
        code = runtime.run_managed(args, native, lock_dir=root)
    event("exit " + str(code))
    return code


@contextmanager
def service(root, port, fault=""):
    # Isolate import resolution and forbid all network Git transports. The
    # production URL maps to the local fixture in this checkout's Git config.
    env = dict(os.environ, INVOCATION_ID="simulation", GIT_ALLOW_PROTOCOL="file",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    env.pop("PYTHONPATH", None)
    with (root / "log").open("a") as log:
        start = "import runpy,sys; sys.path.insert(0, '.'); runpy.run_path(sys.argv.pop(1),run_name='__main__')"
        process = subprocess.Popen([sys.executable, "-I", "-B", "-c", start, str(Path(__file__).resolve()),
                                    "worker", str(root), str(port), fault],
                                   cwd=root / "pi", env=env, stdout=log, stderr=log)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(10)


def wait_for(check):
    for _ in range(300):
        if check():
            return
        time.sleep(.05)
    raise AssertionError("Timed out waiting for the simulated service")


def fixture(root, mode):
    from pi_bridge.bridge import Settings
    from pi_bridge.mouse_profiles import FORMAT, MouseLibrary, portable_mapping
    from pi_bridge.native_repeat import lan_password

    config = root / "config"
    config.mkdir(mode=0o700)
    password = lan_password(config / "web-password")
    (config / "settings.json").write_text(json.dumps({"receiver": "/dev/input/by-id/simulated"}))
    native = {"trigger": "G8", "cps": 12, "hold_min": 32, "hold_max": 46}
    if mode != "legacy":
        native.update(armed=False, button_map={"Side": "Middle"}, wheel_map={"Up": "Down"},
                      pull_pause_button="G9", profiles={"Work": {"trigger": "G7", "armed": False}},
                      motion_presets={"Slow": {"pull_speed": 17, "pull_variation": 2, "pull_angle": 1}})
    (config / "settings.native-repeat.json").write_text(json.dumps(native))
    library = MouseLibrary(config / "settings.mouse-library.json")
    library.add({"version": 1, "format": FORMAT, "name": "Travel", "labels": {"BTN_SIDE": "Thumb"},
                 "device": "1234:abcd/00", "settings": portable_mapping(Settings())}, "/dev/input/by-id/travel")
    if mode == "custom":
        library.save(next(iter(library.profiles)), library.profiles)
    totals = {"receiver_reports": 805, "desktop_reports": 950, "queue_waits": 1}
    (config / "settings.native-repeat.history.json").write_text(
        json.dumps({"enabled": True, "totals": totals, "days": {"2026-12-14": totals}}))
    (config / "extra.json").write_text('{"preserve":true}')
    return password


def rehearse(browser, root, mode, head):
    from playwright.sync_api import expect
    repo = root / "pi"
    config = root / "config"
    password = fixture(root, mode)
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    url = f"http://{HOST}:{port}"
    page = browser.new_page(http_credentials={"username": "hwac", "password": password})
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    latest, events = root / "latest", root / "events"
    latest.write_text("v3.0.10")
    before = {p.name: p.read_bytes() for p in config.iterdir()}
    assert git(repo, "rev-parse", "HEAD") == BASE
    assert git(repo, "status", "--porcelain") == ""
    assert (repo / "pi_bridge/release_update.py").read_text() == git(SOURCE, "show", BASE + ":pi_bridge/release_update.py") + "\n"

    def ready():
        try:
            with socket.create_connection((HOST, port), timeout=.3):
                return True
        except OSError:
            return False

    def post():
        csrf = page.locator('#update-form [name="csrf"]').input_value()
        return page.request.post(url + "/updates", form={"csrf": csrf, "update_action": "install"},
                                 max_redirects=0).status

    def status():
        return page.request.get(url + "/api/update").json()

    def start():
        wait_for(ready)
        page.goto(url)
        expect(page.locator("#release-message")).to_contain_text("Installed v3.0.10.")

    if mode == "legacy":
        with service(root, port, "power") as process:
            start()
            expect(page.locator("#release-message")).to_contain_text("Up to date")
            latest.write_text("v3.0.11-rc.1")
            page.click("#check-release")
            expect(page.locator("#release-message")).to_contain_text("Could not check GitHub", timeout=9000)
            assert post() == 400
            latest.write_text("v3.0.11")
            page.click("#check-release")
            expect(page.locator("#install-release")).to_be_visible()
            dirty = repo / "local-edit"
            dirty.touch()
            assert post() == 303
            wait_for(lambda: "local PiUsbDebug checkout changes" in status()["result"])
            dirty.unlink()
            (root / "fail-download").touch()
            assert post() == 303
            wait_for(lambda: "Could not install" in status()["result"])
            (root / "fail-download").unlink()
            origin = root.parent / "origin.git"
            git(origin, "update-ref", "refs/tags/v3.0.11", BASE)
            assert post() == 303
            wait_for(lambda: "does not match" in status()["result"])
            git(origin, "update-ref", "refs/tags/v3.0.11", head)
            git(origin, "update-ref", "refs/heads/main", BASE)
            assert post() == 303
            wait_for(lambda: "cannot fast-forward" in status()["result"])
            git(origin, "update-ref", "refs/heads/main", head)
            assert "relay released" not in events.read_text()
            (root / "hold").touch()
            assert post() == 303
            wait_for(lambda: events.read_text().count("fetch") == 4)
            assert post() == 400
            (root / "hold").unlink()
            assert process.wait(15) == 75
            assert git(repo, "rev-parse", "HEAD") == BASE
        with service(root, port, "disk") as process:
            start()
            expect(page.locator("#install-release")).to_be_visible()
            assert post() == 303
            assert process.wait(15) == 0
            assert git(repo, "rev-parse", "HEAD") == BASE
            assert "Could not install" in (config / "settings.release-update.json").read_text()
        print("PASS original updater: prerelease, dirty tree, failed download, wrong version, off-main tag, "
              "duplicate, interruption, ENOSPC before merge")

    latest.write_text("v3.0.10")
    with service(root, port) as process:
        start()
        expect(page.locator("#release-message")).to_contain_text("Up to date")
        latest.write_text("v3.0.11")
        page.click("#check-release")
        expect(page.locator("#install-release")).to_have_text("Install v3.0.11")
        page.click("#install-release")
        assert process.wait(20) == 0
        assert events.read_text().splitlines()[-3:] == ["relay released", "merge", "exit 0"]
        assert git(repo, "rev-parse", "HEAD") == head
        assert git(repo, "branch", "--show-current") == "main"
        assert git(repo, "status", "--porcelain") == ""
    if mode == "legacy":
        # Simulate a failed first boot due to damaged storage. The loader must
        # refuse the malformed file without silently overwriting it.
        profile = config / "settings.native-repeat.json"
        profile.write_bytes(b"{")
        with service(root, port) as process:
            assert process.wait(10) != 0
        assert "JSONDecodeError" in (root / "log").read_text()
        assert profile.read_bytes() == b"{"
        profile.write_bytes(before[profile.name])
        print("PASS damaged config preserved; restored fixture before supervisor retry")
    if mode == "profiles":
        with service(root, port, "startup") as process:
            assert process.wait(10) == 76
        assert not ready() and git(repo, "rev-parse", "HEAD") == head
        print("PASS transient startup failure left release in place for supervisor retry")
    # Emulate Restart=always. Do not navigate or reload the existing tab.
    time.sleep(5)
    with service(root, port):
        expect(page.locator("#release-message")).to_contain_text("Installed v3.0.11.", timeout=20000)
        expect(page.locator("#release-result")).to_contain_text("Installed v3.0.11.")
        expect(page.locator("#access-warning")).to_have_count(1)
        expect(page.locator("#access-warning")).to_be_hidden()
        assert status()["available"] is False
        assert post() == 400
        assert page.request.get(url + "/api/access").json()["authentication_required"] is True
        guest = browser.new_context()
        assert guest.request.get(url + "/api/update").status == 401
        guest.close()
        assert next(iter(page.request.get(url + "/api/mouse-profiles").json().values()))["name"] == "Travel"
        if mode != "custom":
            assert events.read_text().count("selected receiver") >= 2
            expect(page.locator('[name="pull_toggle_button"]')).to_have_value("")
            settings = page.request.get(url + "/api/settings").json()
            assert settings["cps"] == 12 and not settings["pull_toggle_button"]
            assert page.request.get(url + "/api/mouse-history").json()["totals"]["receiver_reports"] == 805
            if mode == "profiles":
                assert settings["profiles"]["Work"]["trigger"] == "G7" and not settings["armed"]
        else:
            expect(page.locator("#mouse-profile")).to_be_visible()
        assert not errors, errors
        page.close()
    assert all((config / name).read_bytes() == data for name, data in before.items())
    assert {p.name for p in config.iterdir()} == set(before) | {"settings.release-update.json"}
    assert (repo / "pi_bridge/hwac-native.service").read_text() == git(SOURCE, "show", BASE + ":pi_bridge/hwac-native.service") + "\n"
    print(f"PASS {mode}: authenticated v3.0.10 UI → {head} → automatic reconnect, persistent files unchanged", flush=True)


def main():
    from playwright.sync_api import sync_playwright

    head = git(SOURCE, "rev-parse", "HEAD")
    assert git(SOURCE, "show", head + ":pi_bridge/VERSION") == "v3.0.11"
    git(SOURCE, "merge-base", "--is-ancestor", BASE, head)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        origin = root / "origin.git"
        git(root, "clone", "--quiet", "--bare", "--shared", str(SOURCE), str(origin))
        git(origin, "update-ref", "refs/heads/main", BASE)
        git(origin, "symbolic-ref", "HEAD", "refs/heads/main")
        # Keep real Git object transfer while omitting the older binary history.
        seed = root / "seed"
        git(root, "clone", "--quiet", "--depth=2", "--single-branch", origin.as_uri(), str(seed))
        git(seed, "config", f"url.{origin.as_uri()}.insteadOf", URL)
        git(origin, "update-ref", "refs/heads/main", head)
        git(origin, "update-ref", "refs/tags/v3.0.11", head)
        browser = pw.chromium.launch(args=["--no-proxy-server"])
        for mode in ("legacy", "profiles", "custom"):
            case = root / mode
            shutil.copytree(seed, case / "pi")
            try:
                rehearse(browser, case, mode, head)
            except BaseException:
                print((case / "log").read_text()[-2500:])
                raise
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        raise SystemExit(worker(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4]))
    main()
