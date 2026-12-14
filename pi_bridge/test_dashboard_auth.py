import http.client
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from .dashboard_auth import DashboardPassword, basic_credentials
from .native_mouse import mouse_report
from .native_repeat import lan_password, repeat_settings
from .service import serve
from .test_native_repeat import C547_DESCRIPTOR


class DashboardPasswordTests(unittest.TestCase):
    def test_live_password_change_keeps_mouse_settings_and_survives_reload(self):
        def bind(*args, **kwargs):
            nonlocal port
            server = serve(*args, **kwargs)
            port = server.server_port
            return server

        port = None
        with TemporaryDirectory() as folder, patch("pi_bridge.native_repeat.serve", side_effect=bind):
            config = Path(folder) / "settings.native-repeat.json"
            original_settings = b'{"trigger":"G8","cps":13,"hold_min":35,"hold_max":50}\n'
            config.write_bytes(original_settings)
            password_file = config.with_name("web-password")
            current = lan_password(password_file)
            new = "Another secure password 2026"
            mouse = mouse_report(C547_DESCRIPTOR, 16)
            with repeat_settings(config, 0, mouse, listen="0.0.0.0"):
                browser = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                self.addCleanup(browser.close)

                def request(method, path, body=None, *, secret=current, origin=None):
                    headers = {"Content-Type": "application/x-www-form-urlencoded"}
                    if secret:
                        headers["Authorization"] = basic_credentials(secret).decode()
                    if origin:
                        headers["Origin"] = origin
                    browser.request(method, path, body, headers)
                    response = browser.getresponse()
                    return response.status, response.read().decode()

                self.assertEqual(request("GET", "/account", secret=None)[0], 401)
                status, root = request("GET", "/")
                self.assertEqual(status, 200)
                self.assertIn('href="/account"', root)
                status, page = request("GET", "/account")
                self.assertEqual(status, 200)
                self.assertNotIn(current, page)
                csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                form = {"csrf": csrf, "current_password": current, "new_password": new, "confirm_password": new}
                for updates, origin, status in (
                    ({"csrf": "wrong"}, None, 403),
                    ({}, "http://other.test", 403),
                    ({"current_password": "wrong"}, None, 400),
                    ({"confirm_password": "different"}, None, 400),
                ):
                    actual, body = request("POST", "/account", urlencode({**form, **updates}), origin=origin)
                    self.assertEqual(actual, status)
                    self.assertNotIn(new, body)
                    self.assertEqual(lan_password(password_file), current)
                self.assertEqual(request("POST", "/account", urlencode(form))[0], 303)
                self.assertEqual(request("GET", "/api/settings")[0], 401)
                status, page = request("GET", "/account?saved=1", secret=new)
                self.assertEqual(status, 200)
                self.assertIn("Dashboard password changed.", page)
                self.assertNotIn(new, page)
                self.assertEqual(request("GET", "/api/settings", secret=new)[0], 200)
                browser.close()

            self.assertEqual(lan_password(password_file), new)
            self.assertEqual(password_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(config.read_bytes(), original_settings)
            with repeat_settings(config, 0, mouse, listen="0.0.0.0"):
                browser = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    self.assertEqual(request("GET", "/account", secret=new)[0], 200)
                finally:
                    browser.close()

    def test_failed_disk_write_leaves_old_password_active(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "web-password"
            current = lan_password(path)
            dashboard = DashboardPassword(path, current)
            new = "Another secure password 2026"
            form = {"current_password": current, "new_password": new, "confirm_password": new}
            with patch("pi_bridge.dashboard_auth.os.fsync", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    dashboard.change(None, form.get)
            self.assertEqual(dashboard.credentials, basic_credentials(current))
            self.assertEqual(lan_password(path), current)
            self.assertEqual(list(Path(folder).iterdir()), [path])
