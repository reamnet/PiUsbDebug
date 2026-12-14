"""Manage the dashboard's local HTTP Basic credential."""

from base64 import b64encode
from html import escape
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
import threading


def basic_credentials(password):
    return b"Basic " + b64encode(f"hwac:{password}".encode())


class DashboardPassword:
    def __init__(self, filename, password):
        self.filename = filename
        self.credentials = basic_credentials(password)
        self.lock = threading.Lock()

    def change(self, _state, value):
        current, new = value("current_password"), value("new_password")
        if new != value("confirm_password"):
            raise ValueError("The new passwords do not match.")
        if not 12 <= len(new) <= 128 or not new.isprintable() or new != new.strip():
            raise ValueError("Use 12–128 printable characters with no spaces at the start or end.")

        with self.lock:
            if not secrets.compare_digest(basic_credentials(current), self.credentials):
                raise ValueError("The current password is incorrect.")
            temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.filename.parent, delete=False)
            pending = Path(temporary.name)
            try:
                with temporary:
                    temporary.write(new + "\n")
                    temporary.flush()
                    os.fsync(temporary.fileno())
                pending.replace(self.filename)
            finally:
                pending.unlink(missing_ok=True)
            self.credentials = basic_credentials(new)


def render_account(_state, csrf, notice):
    if notice == "Settings saved.":
        notice = "Dashboard password changed."
    message = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Dashboard password · HWAC</title>
<link rel="stylesheet" href="/assets/native.css"></head><body>
<main><header class="intro"><div><h1>Dashboard password</h1><p>Username <strong>hwac</strong></p></div>
<a class="button" href="/">Back to dashboard</a></header>
{message}<section class="panel account-panel">
<form action="/account" method="post" class="fields">
<input type="hidden" name="csrf" value="{escape(csrf)}">
<label>Current password<input type="password" name="current_password" autocomplete="current-password" required></label>
<label>New password<input type="password" name="new_password" autocomplete="new-password" minlength="12" maxlength="128" required></label>
<label>Confirm new password<input type="password" name="confirm_password" autocomplete="new-password" minlength="12" maxlength="128" required></label>
<p>After saving, sign in again with the new password.</p>
<div><button class="primary" type="submit">Change password</button></div>
</form></section></main></body></html>"""
