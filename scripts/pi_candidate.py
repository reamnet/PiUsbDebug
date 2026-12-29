"""Install or undo a detached test, or rejoin main at the verified stable release."""

import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

BASE = "a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007"
REPO = Path("/root/PiUsbDebug")
CONFIG = Path("/root/.config/hwac-pi")
UNIT = "hwac-native.service"
NATIVE = "settings.native-repeat.json"


def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args], text=True).strip()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def service(action):
    subprocess.run(["systemctl", action, UNIT], check=True)


def compatible_native():
    path = CONFIG / NATIVE
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    changed = False
    for profile in (data, *data.get("profiles", {}).values()):
        for field in ("pull_toggle_button", "pull_toggle_count", "pull_toggle_ms"):
            if field in profile:
                del profile[field]
                changed = True
    return data if changed else None


def switch(action, candidate):
    require(action in ("install", "rollback", "return-to-main"), "Unknown operation.")
    require(re.fullmatch("[0-9a-f]{40}", candidate), "Supply the verified full commit ID.")
    install = action == "install"
    rejoin = action == "return-to-main"
    previous = git("rev-parse", "HEAD")
    main = git("rev-parse", "refs/heads/main")
    if rejoin:
        # The bootstrap fetches both refs from the official URL and pins the published SHA.
        require(main in (BASE, candidate), "Unexpected local main revision.")
        require(git("rev-parse", "refs/piusbdebug/update/release^{commit}") == candidate,
                "Published tag does not match the verified commit.")
        require(git("show", "HEAD:pi_bridge/VERSION") == "v3.0.11", "Expected a detached v3.0.11 test.")
        git("merge-base", "--is-ancestor", BASE, previous)
        git("merge-base", "--is-ancestor", previous, candidate)
        git("merge-base", "--is-ancestor", candidate, "refs/piusbdebug/update/main")
    else:
        require(main == BASE, "Local main must still be at v3.0.10.")
        require(previous == (BASE if install else candidate), "Unexpected checkout revision.")
    require(git("branch", "--show-current") == ("main" if install else ""), "Unexpected checkout branch.")
    require(not git("status", "--porcelain"), "Save local changes before switching.")
    require(git("show", f"{candidate}:pi_bridge/VERSION") == "v3.0.11", "Wrong candidate version.")
    git("merge-base", "--is-ancestor", BASE, candidate)
    require(CONFIG.is_dir() and not CONFIG.is_symlink(), "Expected the managed configuration directory.")
    require((CONFIG / "web-password").read_bytes().strip(), "Expected an existing dashboard credential.")
    for name in (NATIVE, "web-password", "dashboard-auth.json"):
        require(not (CONFIG / name).is_symlink(), f"Unexpected link for {name}.")
    if install or rejoin:
        service("is-active")
    backup = Path(tempfile.mkdtemp(prefix=f"piusbdebug-before-{action}-", dir=REPO.parent))
    print(f"Private recovery directory: {backup}", flush=True)
    service("stop")
    switched = False
    pending = None
    try:
        shutil.copytree(CONFIG, backup / "hwac-pi", symlinks=True)
        (backup / "HEAD").write_text(git("rev-parse", "HEAD") + "\n")
        require(not git("status", "--porcelain") and git("rev-parse", "HEAD") == previous
                and git("branch", "--show-current") == ("main" if install else ""),
                "Checkout changed during shutdown.")
        converted = compatible_native() if action == "rollback" else None
        if install:
            git("switch", "--detach", candidate)
        else:
            if rejoin:
                # Local fetch refuses non-fast-forwards and branches checked out elsewhere.
                # Never put the v3.0.10 parser over v3.0.11 settings, even briefly.
                git("fetch", "--no-tags", ".", f"{candidate}:refs/heads/main")
            git("switch", "main")
        switched = True
        if converted is not None:
            # Validate using the actual v3.0.10 parser before replacing anything.
            subprocess.run([sys.executable, "-B", "-c",
                            "import sys,json; from pi_bridge.native_repeat import RepeatSettings; "
                            "RepeatSettings(**json.load(sys.stdin)).validate()"],
                           input=json.dumps(converted), text=True, check=True, cwd=REPO)
            with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG, delete=False) as output:
                pending = Path(output.name)
                json.dump(converted, output, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            pending.replace(CONFIG / NATIVE)
    except BaseException:
        if switched:
            if install:
                git("switch", "main")
            else:
                git("switch", "--detach", previous)
        if install or (rejoin and git("rev-parse", "HEAD") == previous and not git("status", "--porcelain")):
            service("start")
        raise
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    if action == "rollback":
        # Keep the policy in the private snapshot only. A later upgrade
        # should never inadvertently reactivate password-free access.
        (CONFIG / "dashboard-auth.json").unlink(missing_ok=True)
    service("start")
    print("Started", git("rev-parse", "HEAD"), "— check service logs and USB operation.")


def main():
    require(os.geteuid() == 0 and sys.version_info >= (3, 10), "Use sudo and Python 3.10+.")
    require(len(sys.argv) == 3, "Expected install, rollback or return-to-main and the pinned commit.")
    os.umask(0o077)
    fd = os.open("/run/lock/piusbdebug-install.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for prop, expected in (("WorkingDirectory", str(REPO)), ("ExecStart", str(CONFIG / "settings.json"))):
            value = subprocess.check_output(["systemctl", "show", "-p", prop, "--value", UNIT], text=True)
            require((value.strip() == expected if prop == "WorkingDirectory" else expected in value), "This procedure needs the standard managed service paths.")
        switch(*sys.argv[1:])


if __name__ == "__main__":
    main()
