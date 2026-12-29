import http.client
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from .dashboard_auth import DashboardPassword, basic_credentials
from .mouse_menu import MouseMenu
from .mouse_profiles import MouseLibrary
from .release_update import ReleaseUpdater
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

    def test_network_access_policy_persists_and_restores_same_credentials(self):
        def bind(*args, **kwargs):
            nonlocal port
            # Exercise the network policy on a loopback address only.
            server = serve(*args, **kwargs)
            port = server.server_port
            return server

        def request(path, data=None, auth=False, origin=None, host=None):
            client = http.client.HTTPConnection("127.0.0.2", port, timeout=3)
            headers = {"Authorization": basic_credentials(secret).decode()} if auth else {}
            if host:
                headers["Host"] = f"{host}:{port}"
            if origin:
                headers["Origin"] = origin
            try:
                client.request("POST" if data else "GET", path, urlencode(data) if data else None, headers)
                response = client.getresponse()
                return response.status, response.read().decode()
            finally:
                client.close()

        def token(auth=False):
            return re.search(r'name="csrf" value="([^"]+)"', request("/account", auth=auth)[1])[1]

        port = None
        with TemporaryDirectory() as folder, patch("pi_bridge.native_repeat.serve", side_effect=bind):
            config = Path(folder) / "settings.native-repeat.json"
            credentials = config.with_name("web-password")
            secret = lan_password(credentials)
            policy = config.with_name("dashboard-auth.json")
            mouse = mouse_report(C547_DESCRIPTOR, 16)

            menu = MouseMenu(MouseLibrary(config.with_name("settings.mouse-library.json")))
            menu.updater = ReleaseUpdater(Path(__file__).resolve().parents[1], config.with_name("update.json"),
                                          menu.stop, managed=True, lock_dir=Path(folder))
            menu.updater.next_check = float("inf")
            menu.updater.latest = "v3.0.10"

            def run():
                return repeat_settings(config, 0, mouse, listen="127.0.0.2", menu=menu)

            routes = ("/", "/api/settings", "/api/access", "/api/motion-live?cursor=x",
                      "/api/mouse-history", "/assets/native.js", "/api/update", "/api/mouse-profiles", "/updates")
            with run():
                for path in routes:
                    self.assertEqual(request(path)[0], 401)
                form = {"csrf": token(True), "current_password": secret, "access": "disable"}
                self.assertEqual(request("/access", form, True)[0], 400)
                form["isolated"] = "yes"
                self.assertEqual(request("/access", dict(form, current_password="bad"), True)[0], 400)
                with patch("pi_bridge.dashboard_auth.os.fsync", side_effect=OSError()):
                    self.assertEqual(request("/access", form, True)[0], 500)
                self.assertEqual(request("/")[0], 401)
                self.assertEqual(request("/access", form, True)[0], 303)
                self.assertEqual(policy.stat().st_mode & 0o777, 0o600)
                self.assertIn("Authentication disabled", request("/")[1])
            with run() as repeat:
                for path in routes:
                    self.assertEqual(request(path)[0], 200)
                self.assertIn("false", request("/api/access")[1])
                self.assertEqual(request("/updates", {"csrf": token(), "update_action": "install"})[0], 400)
                self.assertFalse(menu.stop.is_set())
                self.assertNotIn(secret, request("/api/settings")[1])
                self.assertEqual(request("/api/settings", host="foreign.example")[0], 403)
                self.assertEqual(request("/account", {"csrf": token(), "new_password": "a" * 14,
                                                       "confirm_password": "a" * 14})[0], 400)
                self.assertEqual(request("/", {"operation": "pause", "csrf": "wrong"})[0], 403)
                form.update(csrf=token(), access="enable")
                pause = {"operation": "pause", "csrf": form["csrf"]}
                self.assertEqual(request("/", pause, origin="http://foreign.example")[0], 403)
                self.assertEqual(request("/", pause)[0], 303)
                self.assertFalse(repeat.state.settings.armed)
                slow = http.client.HTTPConnection("127.0.0.2", port, timeout=3)
                self.addCleanup(slow.close)
                body = urlencode(pause).encode()
                slow.putrequest("POST", "/")
                slow.putheader("Content-Length", str(len(body)))
                slow.endheaders(body[:-1])
                self.assertEqual(request("/access", form)[0], 303)
                slow.send(body[-1:])
                self.assertEqual(slow.getresponse().status, 401)
                self.assertEqual(request("/", pause)[0], 401)
                self.assertEqual(request("/api/settings", auth=True)[0], 200)
            with run():
                self.assertEqual(request("/")[0], 401)
                self.assertIn("true", request("/api/access", auth=True)[1])
            self.assertEqual(lan_password(credentials), secret)
            for invalid in ('{"authentication_required":true,"authentication_required":false}',
                            "{", "null", '{"authentication_required":0}', '{"authentication_required":"false"}'):
                policy.write_text(invalid)
                self.assertTrue(DashboardPassword(credentials, secret).enabled)
