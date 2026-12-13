from dataclasses import replace
import http.client
import json
import os
from pathlib import Path
from queue import SimpleQueue
import re
import select
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from .bridge import BUTTONS, INPUT_BUTTONS, MAX_REPORTS, MouseBridge, Settings, motion_reports
from .logitech_capture import is_notification, vendor_hidraw_nodes
from .logitech_controls import BUTTON_BITS, LogitechControls, decode_buttons
from .receiver_info import usb_receiver_info
from .service import State, run_bridge, serve, usb_report
from .timing import MotionTiming


class FixedRandom:
    def randint(self, low, high):
        return low


class DescriptorTests(unittest.TestCase):
    def test_gadget_descriptor_assigns_every_data_field_a_usage(self):
        script = Path(__file__).with_name("gadget.sh")
        for profile, button_count, size in (("standard", 5, 4), ("extended", 8, 5)):
            with self.subTest(profile=profile):
                descriptor = subprocess.check_output(["bash", str(script), "descriptor", profile])
                index = page = report_count = report_size = bits = 0
                usages, fields = [], []
                while index < len(descriptor):
                    prefix = descriptor[index]
                    length = (0, 1, 2, 4)[prefix & 3]
                    value = int.from_bytes(descriptor[index + 1:index + 1 + length], "little")
                    index += 1 + length
                    tag = prefix & 0xFC
                    if tag == 0x04:
                        page = value
                    elif tag == 0x08:
                        usages.append((page, value))
                    elif tag == 0x74:
                        report_size = value
                    elif tag == 0x94:
                        report_count = value
                    elif tag == 0x80:
                        bits += report_size * report_count
                        if not value & 1:
                            self.assertEqual(len(usages), report_count)
                            fields.extend(usages)
                    if prefix & 0x0C == 0:  # Each HID main item clears local usages.
                        usages.clear()
                expected = [(9, button) for button in range(1, button_count + 1)]
                expected += [(1, axis) for axis in (0x30, 0x31, 0x38)]
                if profile == "extended":
                    expected.append((0x0C, 0x0238))
                self.assertEqual(fields, expected)
                self.assertEqual(bits, size * 8)

    def test_standard_reports_mask_padding_and_omit_horizontal_pan(self):
        packet = bytes([0xFF, 1, 2, 3, 4])
        self.assertEqual(usb_report(packet, 4), bytes([0x1F, 1, 2, 3]))
        self.assertEqual(usb_report(packet, 5), packet)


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
        self.assertEqual([report.data for report in bridge.reports], [bytes([1, 3, 254, 1, 255]), bytes(5)])
        self.assertEqual(list(motion_reports(0, (254, -128, 0, 0))), [
            bytes([0, 127, 129, 0, 0]), bytes([0, 127, 255, 0, 0]),
        ])

    def test_repeat_suppresses_only_trigger_and_keeps_physical_ownership(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(9, (0, 0, 0, 0), 0, True)  # Hold physical left and the side trigger.
        bridge.tick(0.041)
        self.assertEqual([report.data for report in bridge.reports], [bytes([1, 0, 0, 0, 0])])
        bridge.frame(8, (0, 0, 0, 0), 0.05, True)
        bridge.tick(0.111)
        bridge.tick(0.152)
        self.assertEqual([report.data for report in bridge.reports], [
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
        self.assertEqual([report.data for report in bridge.reports], [
            bytes([3, 0, 1, 0, 0]), bytes([1, 0, 0, 0, 0]),
        ])

    def test_resync_clears_automation_until_fresh_press(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(8, (0, 0, 0, 0), 0, True)
        bridge.connect_output()
        bridge.frame(8, (0, 0, 0, 0), 0.01, True)
        bridge.tick(1)
        self.assertEqual([report.data for report in bridge.reports], [bytes(5)])
        bridge.frame(0, (0, 0, 0, 0), 1.01, True)
        bridge.frame(8, (0, 0, 0, 0), 1.02, True)
        self.assertEqual(bridge.reports[-1].data, bytes([1, 0, 0, 0, 0]))

    def test_backpressure_clears_pending_automation(self):
        bridge = self.new_bridge(repeat=True, suppress_trigger=True)
        bridge.frame(8, (0, 0, 0, 0), 0, True)
        for i in range(MAX_REPORTS):
            bridge.frame(10 if i % 2 == 0 else 8, (0, 0, 0, 0), 0.001 * (i + 1), True)
        self.assertEqual(bridge.dropped, 1)
        self.assertEqual([report.data for report in bridge.reports], [bytes(5)])
        self.assertFalse(bridge.repeat_active)

    def test_fast_receiver_keeps_up_with_full_speed_usb_polling(self):
        bridge = self.new_bridge()
        # Ten 1 ms receiver samples per 10 ms USB poll for one second.
        for i in range(1000):
            bridge.frame(0, (2, -3, 0, 0), i / 1000, True)
            self.assertEqual(len(bridge.reports), 1)
            if i % 10 == 9:
                self.assertEqual(bridge.reports.popleft().data, bytes([0, 20, 226, 0, 0]))
        self.assertEqual((bridge.dropped, bridge.clipped), (0, 0))

    def test_move_coalescing_preserves_button_edges_and_drag_order(self):
        bridge = self.new_bridge()
        bridge.frame(0, (2, 0, 0, 0), 0, True)
        bridge.frame(1, (3, 0, 0, 0), 0.001, True)
        bridge.frame(1, (5, 0, 0, 0), 0.002, True)
        bridge.frame(0, (1, 0, 0, 0), 0.003, True)
        bridge.frame(0, (-1, 0, 0, 0), 0.004, True)
        self.assertEqual([report.data for report in bridge.reports], [bytes([0, 2, 0, 0, 0]), bytes([1, 8, 0, 0, 0]), bytes(5)])

    def test_oversized_motion_does_not_turn_into_a_long_backlog(self):
        bridge = self.new_bridge()
        for i in range(100):
            bridge.frame(0, (200, 0, 0, 0), i / 1000, True)
        self.assertEqual([report.data for report in bridge.reports], [bytes([0, 127, 0, 0, 0])] * 2)
        self.assertEqual(bridge.dropped, 0)
        self.assertGreater(bridge.clipped, 0)

    def test_wheel_direction_changes_are_not_cancelled(self):
        bridge = self.new_bridge()
        bridge.frame(0, (0, 0, 1, 0), 0, True)
        bridge.frame(0, (0, 0, -1, 0), 0.001, True)
        self.assertEqual([report.data for report in bridge.reports], [bytes([0, 0, 0, 1, 0]), bytes([0, 0, 0, 255, 0])])

    def test_coalesced_report_retains_oldest_motion_read_time(self):
        bridge = self.new_bridge()
        bridge.frame(0, (2, 0, 0, 0), 1, True)
        bridge.frame(0, (3, 0, 0, 0), 1.008, True)
        report = bridge.reports.popleft()
        self.assertEqual(report.data, bytes([0, 5, 0, 0, 0]))
        self.assertEqual(report.motion_read_at, 1)

    def test_remapped_buttons_keep_independent_hold_ownership(self):
        bridge = self.new_bridge(button_map={"BTN_LEFT": "Right", "BTN_SIDE": "Right", "BTN_MIDDLE": "Ignore"})
        bridge.frame(1 | 4 | 8, (0, 0, 0, 0), 1, True)
        bridge.frame(4 | 8, (0, 0, 0, 0), 1.01, True)
        bridge.frame(4, (0, 0, 0, 0), 1.02, True)
        self.assertEqual([report.data for report in bridge.reports], [bytes([2, 0, 0, 0, 0]), bytes(5)])

    def test_extended_button_can_scroll_and_wheel_inputs_can_be_remapped(self):
        extra = 1 << INPUT_BUTTONS.index("BTN_TRIGGER_HAPPY1")
        bridge = self.new_bridge(
            button_map={"BTN_TRIGGER_HAPPY1": "Scroll Left"},
            wheel_map={"Up": "Right", "Down": "Ignore"},
        )
        bridge.frame(extra, (0, 0, 0, 0), 1, True)
        self.assertEqual(bridge.reports.popleft().data, bytes([0, 0, 0, 0, 255]))
        bridge.frame(extra, (0, 0, 3, 0), 1.01, True)
        bridge.frame(0, (0, 0, -2, 0), 1.02, True)
        self.assertEqual([report.data for report in bridge.reports], [bytes([0, 0, 0, 0, 3])])

    def test_repeat_cannot_start_against_its_remapped_physical_hold(self):
        with self.assertRaisesRegex(ValueError, "trigger suppression"):
            Settings(repeat=True, button_map={"BTN_SIDE": "Left"}).validate()
        bridge = self.new_bridge(repeat=True, suppress_trigger=True, button_map={"BTN_SIDE": "Scroll Left"})
        bridge.frame(8, (0, 0, 0, 0), 1, True)
        self.assertEqual(bridge.reports.popleft().data, bytes([1, 0, 0, 0, 0]))

    def test_motion_timing_ignores_idle_and_never_mixes_clocks(self):
        timing = MotionTiming()
        timing.received(10.000, 10.001, True)
        timing.received(10.008, 10.010, True)
        timing.received(12.000, 12.001, True)
        self.assertEqual(len(timing.intervals), 1)
        self.assertIn("8.00", timing.summary()[0])
        fallback = MotionTiming()
        fallback.received(1600000000.000, 12, False)
        fallback.received(1600000000.008, 12.008, False)
        self.assertIn("8.00", fallback.summary()[0])
        self.assertFalse(fallback.read_delays)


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
                    form.update(csrf=token, repeat=1, map_BTN_LEFT="Right", wheel_Up="Ignore")
                    connection.request("POST", "/", urlencode(form))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 303)
                    response.read()
                    self.assertTrue(json.loads(config.read_text())["repeat"])
                    self.assertTrue(State(config).settings.repeat)
                    self.assertEqual(State(config).settings.button_map, {"BTN_LEFT": "Right"})
                    self.assertEqual(State(config).settings.wheel_map, {"Up": "Ignore"})
                    form["hold_max"] = 110
                    connection.request("POST", "/", urlencode(form))
                    response = connection.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                    self.assertEqual(State(config).settings, replace(
                        Settings(), repeat=True, button_map={"BTN_LEFT": "Right"}, wheel_map={"Up": "Ignore"}
                    ))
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
            sec, usec = divmod(time.time_ns() // 1000, 1_000_000)
            events.put([
                SimpleNamespace(type=t, code=c, value=v, sec=sec, usec=usec)
                for t, c, v in event_fields
            ])
            os.write(notify, b"x")

        def receive(fd):
            end = time.monotonic() + 2
            packet = bytearray()
            while len(packet) < 4 and time.monotonic() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    packet.extend(os.read(fd, 4 - len(packet)))
            self.assertEqual(len(packet), 4)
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
                thread = threading.Thread(target=run_bridge, args=(state, endpoint, usb_state, stop, evdev, 4))
                thread.start()
                try:
                    self.assertEqual(receive(gadget_fd), bytes(4))
                    send((1, 272, 1), (2, 0, -4), (2, 1, 7), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes([1, 252, 7, 0]))
                    send((0, 3, 0), (2, 1, 25), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes(4))
                    send((2, 8, 1), (0, 0, 0))
                    self.assertEqual(receive(gadget_fd), bytes([0, 0, 0, 1]))
                    end = time.monotonic() + 2
                    while time.monotonic() < end:
                        if any("Bridge read to HID submit" in line and "samples)" in line for line in state.timing):
                            break
                        time.sleep(0.01)
                    self.assertTrue(any("Bridge read to HID submit" in line and "samples)" in line for line in state.timing))
                finally:
                    stop.set()
                    thread.join(timeout=2)
                    os.close(gadget_fd)
                    self.assertFalse(thread.is_alive())
        finally:
            os.close(event_fd)
            os.close(notify)


class ReceiverInfoTests(unittest.TestCase):
    def test_selected_event_finds_both_usb_interfaces_without_reading_a_serial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            usb = root / "1-3"
            input_device = usb / "1-3:1.1" / "0003" / "input" / "input9"
            input_device.mkdir(parents=True)
            entry = root / "event9"
            entry.mkdir()
            (entry / "device").symlink_to(input_device)
            (usb / "idVendor").write_text("046d")
            (usb / "idProduct").write_text("c539")
            (usb / "product").write_text("Logitech USB Receiver")
            (usb / "serial").write_text("private-serial")
            for number in ("00", "01"):
                interface = usb / f"1-3:1.{int(number)}"
                interface.mkdir(exist_ok=True)
                (interface / "bInterfaceNumber").write_text(number)
                (interface / "bInterfaceClass").write_text("03")
            details = "\n".join(usb_receiver_info("event9", root))
            self.assertIn("046d:c539", details)
            self.assertIn("Interface 00", details)
            self.assertIn("Interface 01 (selected mouse input)", details)
            self.assertNotIn("private-serial", details)

    def test_c547_capture_uses_only_the_selected_receivers_vendor_interface(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "input"
            raw = root / "hidraw"
            inputs.mkdir()
            raw.mkdir()
            receiver = root / "1-3"
            mouse = receiver / "1-3:1.0"
            vendor = receiver / "1-3:1.2"
            other = root / "1-4" / "1-4:1.2"
            mouse_device = mouse / "0003:046D:C547.0001"
            input_device = mouse_device / "input" / "input9"
            input_device.mkdir(parents=True)
            (receiver / "idVendor").write_text("046d")
            (receiver / "idProduct").write_text("c547")
            event = inputs / "event9"
            event.mkdir()
            (event / "device").symlink_to(input_device)
            for interface, mode, node in (
                (mouse, ("01", "02"), "hidraw0"),
                (vendor, ("00", "00"), "hidraw1"),
                (other, ("00", "00"), "hidraw2"),
            ):
                device = interface / "0003:046D:C547.0001"
                device.mkdir(parents=True, exist_ok=True)
                for name, value in zip(("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"), ("03", *mode)):
                    (interface / name).write_text(value)
                (raw / node).mkdir()
                (raw / node / "device").symlink_to(device)
            self.assertEqual(vendor_hidraw_nodes("event9", inputs, raw, root / "dev"), [root / "dev/hidraw1"])

    def test_capture_filters_replies_and_standard_input_but_accepts_button_notifications(self):
        g6_down = bytes.fromhex("11 01 0c 00 02 00") + bytes(14)
        g6_up = g6_down[:4] + bytes(16)
        self.assertTrue(is_notification(g6_down))
        self.assertTrue(is_notification(g6_up))
        self.assertFalse(is_notification(g6_down[:3] + b"\x02" + g6_down[4:]))
        self.assertFalse(is_notification(b"\x01" + g6_down[1:]))
        self.assertFalse(is_notification(g6_down[:8]))


class LogitechControlTests(unittest.TestCase):
    def test_captured_presses_and_release_decode_independently(self):
        payloads = ("00 00 10", "04 00 00", "02 00 00", "01 00 00")
        for payload, bit in zip(payloads, BUTTON_BITS):
            report = bytes.fromhex("11 01 0c 00 " + payload) + bytes(13)
            self.assertEqual(decode_buttons(report), bit)
        self.assertEqual(decode_buttons(bytes.fromhex("11 01 0c 00 07 00 10") + bytes(13)), sum(BUTTON_BITS))
        self.assertEqual(decode_buttons(bytes.fromhex("11 01 0c 00") + bytes(16)), 0)
        self.assertIsNone(decode_buttons(bytes.fromhex("11 01 0b 00 10 01") + bytes(14)))
        self.assertIsNone(decode_buttons(bytes.fromhex("11 02 0c 00") + bytes(16)))

    def test_read_only_vendor_events_keep_edges_and_can_use_existing_mappings(self):
        button_down = bytes.fromhex("11 01 0c 00 00 00 10") + bytes(13)
        release = button_down[:4] + bytes(16)
        dpi = bytes.fromhex("11 01 0b 00 10 01") + bytes(14)
        with patch("pi_bridge.logitech_controls.vendor_hidraw_nodes", return_value=[Path("/dev/hidraw2")]), \
             patch("pi_bridge.logitech_controls.os.open", return_value=8) as open_node, \
             patch("pi_bridge.logitech_controls.os.read", side_effect=[button_down, dpi, button_down, release, BlockingIOError()]):
            controls = LogitechControls("event9")
            self.assertEqual(open_node.call_args.args[1] & os.O_ACCMODE, os.O_RDONLY)
            edges = list(controls.read())
        self.assertEqual(edges, [(0, BUTTON_BITS[0]), (BUTTON_BITS[0], 0)])
        bridge = MouseBridge(Settings(button_map={"LOGITECH_G6": "Middle"}).validate(), FixedRandom())
        # Left held physically from before the DPI Shift press until after it.
        for i, (_, buttons) in enumerate(edges):
            bridge.frame(1 | buttons, (0, 0, 0, 0), 1 + i, True)
        self.assertEqual([report.data[0] for report in bridge.reports], [5, 1])


if __name__ == "__main__":
    unittest.main()
