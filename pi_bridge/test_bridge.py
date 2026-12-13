from dataclasses import replace
import http.client
import json
import os
from pathlib import Path
from queue import SimpleQueue
import re
import select
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from urllib.parse import urlencode

from .bridge import BUTTONS, MouseBridge, Settings, motion_reports
from .service import State, run_bridge, serve


class FixedRandom:
    def randint(self, low, high):
        return low


class BridgeTests(unittest.TestCase):
    def new_bridge(self, **settings):
        bridge = MouseBridge(Settings(**settings).validate(), FixedRandom())
        bridge.connect_output()
        bridge.reports.clear()
        return bridge

    def test_physical_click_and_scroll_pass_through(self):
        bridge = self.new_bridge()
        bridge.frame(1, (3, -2, 1, -1), 0, True)
        bridge.frame(0, (0, 0, 0, 0), 0.01, True)
        self.assertEqual(list(bridge.reports), [bytes([1, 3, 254, 1, 255]), bytes(5)])
        self.assertEqual(list(motion_reports(0, (254, -128, 0, 0))), [
            bytes([0, 127, 129, 0, 0]), bytes([0, 127, 255, 0, 0]),
        ])

    def test_repeat_suppresses_only_trigger_and_keeps_physical_ownership(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(9, (0, 0, 0, 0), 0, True)  # Hold physical left and the side trigger.
        bridge.tick(0.041)
        self.assertEqual(list(bridge.reports), [bytes([1, 0, 0, 0, 0])])
        bridge.frame(8, (0, 0, 0, 0), 0.05, True)
        bridge.tick(0.111)
        bridge.tick(0.152)
        self.assertEqual(list(bridge.reports), [
            bytes([1, 0, 0, 0, 0]), bytes(5), bytes([1, 0, 0, 0, 0]), bytes(5),
        ])
        bridge.frame(0, (0, 0, 0, 0), 0.16, True)
        bridge.tick(1)
        self.assertFalse(bridge.repeat_active)

    def test_pull_down_stops_at_release(self):
        bridge = self.new_bridge(pull_down=True, pull_speed=250)
        bridge.frame(3, (0, 0, 0, 0), 0, True)
        bridge.tick(0.004)
        bridge.frame(1, (0, 0, 0, 0), 0.005, True)
        bridge.tick(0.1)
        self.assertEqual(list(bridge.reports), [
            bytes([3, 0, 0, 0, 0]), bytes([3, 0, 1, 0, 0]), bytes([1, 0, 0, 0, 0]),
        ])

    def test_resync_clears_automation_until_fresh_press(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(8, (0, 0, 0, 0), 0, True)
        bridge.connect_output()
        bridge.frame(8, (0, 0, 0, 0), 0.01, True)
        bridge.tick(1)
        self.assertEqual(list(bridge.reports), [bytes(5)])
        bridge.frame(0, (0, 0, 0, 0), 1.01, True)
        bridge.frame(8, (0, 0, 0, 0), 1.02, True)
        self.assertEqual(bridge.reports[-1], bytes([1, 0, 0, 0, 0]))

    def test_backpressure_clears_pending_automation(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(8, (0, 0, 0, 0), 0, True)
        bridge.frame(8, (20000, 0, 0, 0), 0.01, True)
        self.assertEqual(bridge.dropped, 1)
        self.assertEqual(list(bridge.reports), [bytes(5)])
        self.assertFalse(bridge.repeat_active)


class ConfigurationTests(unittest.TestCase):
    def test_network_settings_require_page_token_and_save_atomically(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "settings.json"
            state = State(config)
            with serve(state, 0) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                try:
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    token = re.search(r'name="csrf" value="([^"]+)"', response.read().decode())[1]
                    form = {
                        "csrf": "wrong", "trigger": 3, "output": 0, "hold_min": 40, "hold_max": 60,
                        "interval_min": 110, "interval_max": 160, "pull_speed": 30,
                    }
                    connection.request("POST", "/", urlencode(form))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()
                    self.assertFalse(config.exists())
                    form.update(csrf=token, repeat=1)
                    connection.request("POST", "/", urlencode(form))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 303)
                    response.read()
                    self.assertTrue(json.loads(config.read_text())["repeat"])
                    self.assertTrue(State(config).settings.repeat)
                    form["hold_max"] = 110
                    connection.request("POST", "/", urlencode(form))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                    self.assertEqual(State(config).settings, replace(Settings(), repeat=True))
                finally:
                    connection.close()
                    server.shutdown()
                    thread.join()



class DeviceLoopTests(unittest.TestCase):
    def test_evdev_reports_reach_gadget_and_syn_drop_releases_buttons(self):
        event_fd, notify = os.pipe()
        events = SimpleQueue()
        codes = SimpleNamespace(
            EV_SYN=0, EV_KEY=1, EV_REL=2, SYN_REPORT=0, SYN_DROPPED=3,
            REL_X=0, REL_Y=1, REL_WHEEL=8, REL_HWHEEL=6,
            ecodes={"BTN_" + name.upper(): 272 + i for i, name in enumerate(BUTTONS)},
        )

        class Device:
            fd = event_fd
            name = "Test mouse receiver"

            def capabilities(self):
                return {codes.EV_REL: [codes.REL_X, codes.REL_Y]}

            def active_keys(self):
                return []

            def read(self):
                os.read(event_fd, 1)
                return events.get_nowait()

            def close(self):
                pass

        def send(*event_fields):
            events.put([SimpleNamespace(type=t, code=c, value=v) for t, c, v in event_fields])
            os.write(notify, b"x")

        def receive(fd):
            end = time.monotonic() + 2
            packet = bytearray()
            while len(packet) < 5 and time.monotonic() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    packet.extend(os.read(fd, 5 - len(packet)))
            self.assertEqual(len(packet), 5)
            return bytes(packet)

        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                state = State(root / "settings.json")
                state.save(Settings(receiver="simulated receiver"))
                endpoint = root / "hidg0"
                os.mkfifo(endpoint)
                usb_state = root / "state"
                usb_state.write_text("configured")
                gadget_fd = os.open(endpoint, os.O_RDONLY | os.O_NONBLOCK)
                stop = threading.Event()
                evdev = SimpleNamespace(ecodes=codes, InputDevice=lambda _: Device())
                thread = threading.Thread(target=run_bridge, args=(state, endpoint, usb_state, stop, evdev))
                thread.start()
                try:
                    self.assertEqual(receive(gadget_fd), bytes(5))
                    send((1, 272, 1), (2, 0, -4), (2, 1, 7), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes([1, 252, 7, 0, 0]))
                    send((0, 3, 0), (2, 1, 25), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes(5))
                    send((2, 8, 1), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes([0, 0, 0, 1, 0]))
                finally:
                    stop.set()
                    thread.join(timeout=2)
                    os.close(gadget_fd)
                    self.assertFalse(thread.is_alive())
        finally:
            os.close(event_fd)
            os.close(notify)


if __name__ == "__main__":
    unittest.main()
