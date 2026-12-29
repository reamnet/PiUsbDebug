"""Switch an existing installer-managed v3.0.10 Pi between main and the test commit."""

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
    require(action in ("install", "rollback"), "Choose install or rollback.")
    require(re.fullmatch("[0-9a-f]{40}", candidate), "Supply the verified full commit ID.")
    install = action == "install"
    require(git("rev-parse", "refs/heads/main") == BASE, "Local main must still be at v3.0.10.")
    require(git("rev-parse", "HEAD") == (BASE if install else candidate), "Unexpected checkout revision.")
    require(git("branch", "--show-current") == ("main" if install else ""), "Unexpected checkout branch.")
    require(not git("status", "--porcelain"), "Save local changes before switching.")
    require(git("show", f"{candidate}:pi_bridge/VERSION") == "v3.0.11", "Wrong candidate version.")
    git("merge-base", "--is-ancestor", BASE, candidate)
    require(CONFIG.is_dir() and not CONFIG.is_symlink(), "Expected the managed configuration directory.")
    require((CONFIG / "web-password").read_bytes().strip(), "Expected an existing dashboard credential.")
    for name in (NATIVE, "web-password", "dashboard-auth.json"):
        require(not (CONFIG / name).is_symlink(), f"Unexpected link for {name}.")
    if install:
        service("is-active")
    backup = Path(tempfile.mkdtemp(prefix=f"piusbdebug-before-{action}-", dir=REPO.parent))
    print(f"Private recovery directory: {backup}", flush=True)
    service("stop")
    switched = False
    pending = None
    try:
        shutil.copytree(CONFIG, backup / "hwac-pi", symlinks=True)
        (backup / "HEAD").write_text(git("rev-parse", "HEAD") + "\n")
        require(not git("status", "--porcelain"), "Checkout changed during shutdown.")
        converted = None if install else compatible_native()
        if install:
            git("switch", "--detach", candidate)
        else:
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
                git("switch", "--detach", candidate)
        if install:
            service("start")
        raise
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    if not install:
        # Keep the policy in the private snapshot only. A later upgrade
        # should never inadvertently reactivate password-free access.
        (CONFIG / "dashboard-auth.json").unlink(missing_ok=True)
    service("start")
    print("Started", git("rev-parse", "HEAD"), "— check service logs and USB operation.")


def main():
    require(os.geteuid() == 0 and sys.version_info >= (3, 10), "Use sudo and Python 3.10+.")
    require(len(sys.argv) == 3, "Expected install or rollback and the candidate commit.")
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
