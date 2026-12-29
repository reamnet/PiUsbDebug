"""Check published releases and apply a verified fast-forward after USB shutdown."""

from contextlib import ExitStack
import fcntl
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from .service import write_settings_file

REPOSITORY = "reamnet/PiUsbDebug"
GIT_URL = f"https://github.com/{REPOSITORY}.git"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASE_URL = f"https://github.com/{REPOSITORY}/releases/tag/"
VERSION_FILE = "pi_bridge/VERSION"
RELEASE_REF = "refs/piusbdebug/update/release"
MAIN_REF = "refs/piusbdebug/update/main"
PREVIOUS_REF = "refs/piusbdebug/update/previous"
SPACE_MARGIN = 8 * 1024 * 1024
GIT_ERRORS = (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired)


def version(tag):
    match = re.fullmatch(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})", tag)
    if not match:
        raise ValueError("Expected a stable release tag such as v3.0.0.")
    return tuple(map(int, match.groups()))


def latest_release():
    request = Request(RELEASE_API, headers={"Accept": "application/vnd.github+json", "User-Agent": "PiUsbDebug",
                                           "Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=8) as response:
            content = response.read(131073)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    if len(content) > 131072:
        raise ValueError("GitHub returned too much release metadata.")
    data = json.loads(content)
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise ValueError("GitHub did not return a published stable release.")
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        raise ValueError("GitHub did not provide a release tag.")
    version(tag)
    return tag


class ReleaseUpdater:
    def __init__(self, checkout, result_file, stop, *, managed=False, lock_dir=Path("/run/lock"),
                 config_file=None):
        self.checkout = checkout
        self.result_file = result_file
        self.config_file = config_file or result_file.with_name("settings.json")
        self.stop = stop
        self.managed = managed
        self.lock_path = lock_dir / "piusbdebug-install.lock"
        self.lock = threading.Lock()
        self.next_check = 0.0
        self.checked_at = None
        self.checking = False
        self.installing = False
        self.latest = None
        self.check_error = ""
        self.pending = None
        self.result = ""
        self.installed = ""
        try:
            installed = (checkout / VERSION_FILE).read_text().strip()
            version(installed)
            self.installed = installed
        except (OSError, ValueError):
            self.managed = False
            self.check_error = "Could not read the installed PiUsbDebug version."
        try:
            result = json.loads(result_file.read_text()).get("message")
            if isinstance(result, str):
                self.result = result
        except (OSError, ValueError, AttributeError):
            pass

    def status(self):
        with self.lock:
            if self.installed and time.monotonic() >= self.next_check:
                self._start_check()
            available = bool(self.latest and self.installed and version(self.latest) > version(self.installed))
            return {"installed": self.installed, "latest": self.latest, "available": available,
                    "can_update": self.managed and available, "checking": self.checking,
                    "installing": self.installing, "error": self.check_error, "result": self.result,
                    "notes": RELEASE_URL + self.latest if self.latest else "", "checked_at": self.checked_at}

    def _start_check(self):
        if self.checking or self.installing:
            return
        self.checking = True
        self.check_error = ""
        threading.Thread(target=self.check, name="release-check", daemon=True).start()

    def check(self):
        try:
            latest = latest_release()
            error = ""
        except (OSError, ValueError) as failure:
            print(f"Release check unavailable: {failure}", flush=True)
            latest = None
            error = "Could not check GitHub for releases."
        with self.lock:
            self.latest, self.check_error = latest, error
            self.checked_at = time.time()
            self.next_check = time.monotonic() + (300 if error else 6 * 3600)
            self.checking = False

    def request(self, _state, value):
        action = value("update_action")
        with self.lock:
            if action == "check":
                if not self.installed:
                    raise ValueError("Could not read the installed PiUsbDebug version.")
                self._start_check()
                return
            if action != "install":
                raise ValueError("Choose Check for updates or Install update.")
            if not self.managed:
                raise ValueError("One-click updates require the installed PiUsbDebug service.")
            if self.installing:
                raise ValueError("An update is already in progress.")
            if self.checking or not self.latest or version(self.latest) <= version(self.installed):
                raise ValueError("There is no newer stable release ready to install.")
            self.installing = True
            self.result = "Downloading and checking the release…"
            threading.Thread(target=self.prepare, args=(self.latest,), name="release-download", daemon=True).start()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.checkout), *args], check=True, capture_output=True, text=True,
                              timeout=60).stdout.strip()

    def clean_head(self):
        if self.git("rev-parse", "--abbrev-ref", "HEAD") != "main":
            raise ValueError("Switch the PiUsbDebug checkout to main before updating.")
        if self.git("status", "--porcelain"):
            raise ValueError("Save the local PiUsbDebug checkout changes before updating.")
        return self.git("rev-parse", "HEAD")

    def write_result(self, message):
        self.result = message
        try:
            write_settings_file(self.result_file, {"message": message})
        except OSError as error:
            print(f"Could not save the release update result: {error}", flush=True)

    def fail(self, error):
        if isinstance(error, ValueError):
            message = str(error)
        elif isinstance(error, subprocess.TimeoutExpired):
            message = "Git timed out. Check connectivity, free space and checkout status before retrying."
        else:
            message = "Could not install the release. See the PiUsbDebug service log for details."
            print(f"PiUsbDebug update failed: {error}", flush=True)
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                print(error.stderr.strip(), flush=True)
        with self.lock:
            self.installing = False
            self.write_result(message)

    def backup_files(self):
        config = self.config_file
        return (config, config.with_suffix(".native-repeat.json"), config.with_suffix(".mouse-library.json"),
                config.with_suffix(".native-repeat.history.json"), config.with_name("web-password"),
                config.with_name("dashboard-auth.json"))

    def check_space(self):
        # A minimum reserve, not a prediction of Git's pack or checkout size.
        directory = self.config_file.parent
        if directory.resolve().is_relative_to(self.checkout.resolve()):
            raise ValueError("Keep the private PiUsbDebug configuration outside the checkout.")
        size = 0
        for path in self.backup_files():
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Cannot back up a linked or non-regular configuration file.")
            size += info.st_size
        if (shutil.disk_usage(self.checkout).free < SPACE_MARGIN or
                shutil.disk_usage(directory).free < SPACE_MARGIN + size):
            raise ValueError("Insufficient free space for the update and configuration backup.")

    def backup(self, old_head, tag):
        # Only snapshot known state after the relay and history writer have exited.
        target = self.config_file.with_suffix(".pre-update.zip")
        pending = None
        self.check_space()
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
                pending = Path(output.name)
                with ZipFile(output, "w") as archive:
                    archive.writestr("revision.json", json.dumps({"previous": old_head, "target": tag}))
                    for path in self.backup_files():
                        try:
                            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                        except FileNotFoundError:
                            continue
                        with os.fdopen(fd, "rb") as source:
                            if not stat.S_ISREG(os.fstat(fd).st_mode):
                                raise ValueError("Cannot back up a non-regular configuration file.")
                            with archive.open(path.name, "w") as entry:
                                shutil.copyfileobj(source, entry)
                output.flush()
                os.fsync(output.fileno())
            pending.replace(target)
            directory = os.open(target.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError as error:
            raise ValueError("Could not save the private configuration backup. Check storage and permissions.") from error
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    def prepare(self, tag):
        try:
            with ExitStack() as stack:
                fd = os.open(self.lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                lease = stack.enter_context(os.fdopen(fd, "a"))
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as error:
                    raise ValueError("Another PiUsbDebug installation is running.") from error
                old_head = self.clean_head()
                self.check_space()
                if latest_release() != tag:
                    with self.lock:
                        self.next_check = 0.0
                        self.latest = None
                    raise ValueError("The latest published release changed. Wait for the new version to appear and try again.")
                self.git("fetch", "--no-tags", "--atomic", GIT_URL,
                         f"+refs/tags/{tag}:{RELEASE_REF}", f"+refs/heads/main:{MAIN_REF}")
                commit = self.git("rev-parse", "--verify", f"{RELEASE_REF}^{{commit}}")
                if self.git("show", f"{commit}:{VERSION_FILE}") != tag:
                    raise ValueError("The published release tag does not match the version in its source.")
                try:
                    self.git("merge-base", "--is-ancestor", commit, MAIN_REF)
                    self.git("merge-base", "--is-ancestor", old_head, commit)
                except subprocess.CalledProcessError as error:
                    if error.returncode != 1:
                        raise
                    raise ValueError("The release cannot fast-forward this checkout. Your local commits have been preserved.") from error
                self.check_space()
                with self.lock:
                    if self.stop.is_set():
                        return
                    self.pending = (tag, old_head, commit, stack.pop_all())
                    self.result = "Release verified. Stopping the bridge to back up settings and restart…"
                    self.stop.set()
        except GIT_ERRORS as error:
            self.fail(error)

    def finish(self):
        """Update tracked application files once the bridge has released its USB gadget."""
        with self.lock:
            pending, self.pending = self.pending, None
        if pending is None:
            return
        tag, old_head, commit, lease = pending
        with lease:
            try:
                if self.clean_head() != old_head:
                    raise ValueError("The checkout changed while the update was downloading. Try again from main.")
                self.backup(old_head, tag)
                self.git("update-ref", PREVIOUS_REF, old_head)
                if self.clean_head() != old_head:
                    raise ValueError("The checkout changed during backup. Try again from main.")
                self.git("merge", "--ff-only", commit)
                self.write_result(f"Installed {tag}.")
                print(f"Installed PiUsbDebug {tag} at {commit}.", flush=True)
            except GIT_ERRORS as error:
                self.fail(error)

    def panel(self, csrf):
        return f"""<section class="panel release-panel" id="release-update">
<div><h2>Software updates</h2><p id="release-message" role="status">Checking for a release…</p>
<p id="release-checked"></p><p id="release-result" role="status"></p></div>
<form action="/updates" method="post" id="update-form" class="toolbar">
<input type="hidden" name="csrf" value="{escape(csrf)}">
<button type="submit" id="check-release" name="update_action" value="check">Check for updates</button>
<a id="release-notes" class="button" hidden>Release notes</a>
<button type="submit" id="install-release" name="update_action" value="install" class="primary" hidden>Install update</button>
</form></section><script src="/assets/release.js" defer></script>"""

    def render(self, _state, csrf, notice):
        message = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Software updates · HWAC</title>
<link rel="stylesheet" href="/assets/native.css"></head><body><main><p><a href="/">Mouse bridge</a></p>
{message}{self.panel(csrf)}</main></body></html>"""
