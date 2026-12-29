"""Manage the dashboard's local HTTP Basic credential."""

from base64 import b64encode
from html import escape
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
import threading


def basic_credentials(password):
    return b"Basic " + b64encode(f"hwac:{password}".encode())


ACCESS_WARNING = """<p id="access-warning" class="access-warning" role="alert"><strong>Authentication disabled.</strong>
Anyone who can reach this dashboard can read diagnostics, change settings and install available updates.
Keep this device on an isolated, trusted network. <a href="/account">Restore sign-in</a></p>"""


def write_private(filename, text):
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=filename.parent, delete=False)
    pending = Path(temporary.name)
    try:
        with temporary:
            temporary.write(text + "\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        pending.replace(filename)
    finally:
        pending.unlink(missing_ok=True)


class DashboardPassword:
    def __init__(self, filename, password):
        self.filename = filename
        self.credentials = basic_credentials(password)
        self.lock = threading.Lock()

        self.policy = filename.with_name("dashboard-auth.json")
        self.enabled = True
        try:
            # Accept exactly one explicit JSON false. Reject duplicate keys,
            # numeric zero, truncated files and unexpected structures.
            data = json.loads(self.policy.read_text(), object_pairs_hook=tuple)
            if isinstance(data, tuple) and len(data) == 1:
                key, value = data[0]
                self.enabled = key != "authentication_required" or value is not False
        except (OSError, ValueError, RecursionError):
            pass  # Existing installations and invalid configuration require login.

    def access(self, _state, value):
        action = value("access")
        if action not in ("enable", "disable"):
            raise ValueError("Choose a dashboard access mode.")
        if action == "disable" and value("isolated") != "yes":
            raise ValueError("Confirm the dashboard is isolated on a trusted network.")
        with self.lock:
            if not secrets.compare_digest(basic_credentials(value("current_password")), self.credentials):
                raise ValueError("The current password is incorrect.")
            enabled = action == "enable"
            write_private(self.policy, json.dumps({"authentication_required": enabled}))
            self.enabled = enabled

    def change(self, _state, value):
        current, new = value("current_password"), value("new_password")
        if new != value("confirm_password"):
            raise ValueError("The new passwords do not match.")
        if not 12 <= len(new) <= 128 or not new.isprintable() or new != new.strip():
            raise ValueError("Use 12–128 printable characters with no spaces at the start or end.")

        with self.lock:
            if not secrets.compare_digest(basic_credentials(current), self.credentials):
                raise ValueError("The current password is incorrect.")
            write_private(self.filename, new)
            self.credentials = basic_credentials(new)


def render_account(_state, csrf, notice, *, enabled=True, access=False):
    if notice == "Settings saved.":
        notice = "Dashboard access updated. Reload other dashboard tabs." if access else "Dashboard password changed."
    confirmation = ('<label class="toggle"><input type="checkbox" name="isolated" value="yes" required>'
                    'I have isolated this dashboard on a trusted network.</label>') if enabled else ""
    message = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Dashboard password · HWAC</title>
<link rel="stylesheet" href="/assets/native.css"></head><body>
<main><header class="intro"><div><h1>Dashboard password</h1><p>Username <strong>hwac</strong></p></div>
<a class="button" href="/">Back to dashboard</a></header>
{message}<section class="panel account-panel">
<h2>Network access</h2>
<p class="access-warning"><strong>Warning</strong> — Password-free access gives everyone who can reach this Pi
full read/write control, including settings and software updates. Isolate the network and block public and guest access.</p>
<form action="/access" method="post" class="fields">
<input type="hidden" name="csrf" value="{escape(csrf)}">
<label>Current password<input type="password" name="current_password" autocomplete="current-password" required></label>
{confirmation}
<div><button name="access" value="{'disable' if enabled else 'enable'}">
{'Disable authentication' if enabled else 'Enable authentication'}</button></div>
</form></section>
<section class="panel account-panel"><h2>Change password</h2>
<form action="/account" method="post" class="fields">
<input type="hidden" name="csrf" value="{escape(csrf)}">
<label>Current password<input type="password" name="current_password" autocomplete="current-password" required></label>
<label>New password<input type="password" name="new_password" autocomplete="new-password" minlength="12" maxlength="128" required></label>
<label>Confirm new password<input type="password" name="confirm_password" autocomplete="new-password" minlength="12" maxlength="128" required></label>
<p>After saving, sign in again with the new password.</p>
<div><button class="primary" type="submit">Change password</button></div>
</form></section></main></body></html>"""
