import http.client
from base64 import b64encode
from dataclasses import replace
from pathlib import Path
import re
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from .logitech_controls import HEADER
from .motion_debug import MotionDebug, summarize
from .native_mouse import mouse_report
from .native_passthrough import forward_control, relay_mapped_mouse
from .native_repeat import NativeRepeat, RepeatSettings, repeat_settings, update_repeat_settings
from .service import State, serve

# Numbered mouse input with 16 buttons, packed 12-bit X/Y, and two 8-bit
# scroll axes. Report 3 is separate, with bytes that could match the mouse.
DESCRIPTOR = bytes.fromhex(
    "05 01 09 02 a1 01 85 02 09 01 a1 00 "
    "05 09 19 01 29 10 15 00 25 01 75 01 95 10 81 02 "
    "05 01 09 30 09 31 16 01 f8 26 ff 07 75 0c 95 02 81 06 "
    "09 38 15 81 25 7f 75 08 95 01 81 06 "
    "05 0c 0a 38 02 81 06 c0 c0 "
    "05 01 09 06 a1 01 85 03 75 08 95 07 81 01 c0"
)
PHYSICAL = bytes.fromhex("02 02 01 34 78 56 02 ff")
STILL = bytes.fromhex("02 02 01 00 00 00 00 00")

# Interface 0 descriptor read from the physical Logitech 046d:c547 receiver.
C547_DESCRIPTOR = bytes.fromhex(
    "05 01 09 02 a1 01 09 01 a1 00 95 10 75 01 15 00 25 01 05 09 19 01 29 10 81 02 "
    "95 02 75 10 16 01 80 26 ff 7f 05 01 09 30 09 31 81 06 "
    "95 01 75 08 15 81 25 7f 09 38 81 06 95 01 05 0c 0a 38 02 81 06 c0 "
    "06 00 ff 09 f1 75 08 95 05 15 00 26 ff 00 81 00 c0"
)


def vendor_buttons(mask=0, g6=False):
    return HEADER + bytes((mask, 0, 0x10 if g6 else 0)) + bytes(13)


class NativeMouseTests(unittest.TestCase):
    def test_report_layout_retains_physical_buttons_and_zeroes_packed_motion(self):
        layout = mouse_report(DESCRIPTOR, 8)
        self.assertEqual((layout.report_id, layout.length), (2, 8))
        self.assertEqual(layout.buttons["Left"], 1 << 8)
        self.assertEqual(layout.overlay(PHYSICAL, layout.buttons["Left"]),
                         bytes.fromhex("02 03 01 34 78 56 02 ff"))
        self.assertEqual(layout.overlay(PHYSICAL, 0, stationary=True), STILL)
        self.assertFalse(layout.matches(b"\x03" + PHYSICAL[1:]))
        self.assertFalse(layout.matches(PHYSICAL[:-1]))

    def test_c547_uses_unnumbered_mouse_report_with_absolute_vendor_data(self):
        layout = mouse_report(C547_DESCRIPTOR, 16)
        self.assertEqual((layout.report_id, layout.length), (0, 13))
        self.assertEqual(layout.buttons["Left"], 1)
        self.assertEqual(layout.buttons["Task"], 1 << 7)
        self.assertTrue(layout.matches(bytes(13)))
        self.assertFalse(layout.matches(bytes(8)))

    def test_unknown_array_still_rejects_a_shared_mouse_report(self):
        descriptor = C547_DESCRIPTOR.replace(b"\x09\xf1", b"\x09\xf2")
        with self.assertRaises(ValueError):
            mouse_report(descriptor, 16)

    def test_unsupported_or_ambiguous_mouse_report_is_rejected(self):
        for descriptor in (DESCRIPTOR[:-1], DESCRIPTOR + b"\xff", DESCRIPTOR.replace(b"\x09\x30", b"\x09\x32")):
            with self.subTest(descriptor=descriptor), self.assertRaises(ValueError):
                mouse_report(descriptor, 8)
        with self.assertRaises(ValueError):
            mouse_report(DESCRIPTOR, 4)


class NativeRepeatTests(unittest.TestCase):
    def setUp(self):
        self.state = SimpleNamespace(settings=RepeatSettings())
        self.rng = Mock()
        self.rng.uniform.side_effect = lambda low, high: (low + high) / 2
        self.repeat = NativeRepeat(mouse_report(DESCRIPTOR, 8), self.state, self.rng)

    def test_c547_repeat_preserves_latest_vendor_bytes_and_live_motion(self):
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        physical = bytes.fromhex("02 01 01 00 ff ff 01 ff 12 34 56 78 90")
        self.assertEqual(repeat.mouse_reports(physical, 1), (physical, None))
        repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(repeat.mouse_reports(None, 2),
                         (None, bytes.fromhex("03 01 00 00 00 00 00 00 12 34 56 78 90")))
        moved = bytes.fromhex("02 01 02 00 fe ff 02 00 a1 b2 c3 d4 e5")
        self.assertEqual(repeat.mouse_reports(moved, 2.01), (b"\x03" + moved[1:], None))
        repeat.vendor_report(vendor_buttons())
        self.assertEqual(repeat.mouse_reports(None, 2.02),
                         (None, bytes.fromhex("02 01 00 00 00 00 00 00 a1 b2 c3 d4 e5")))

    def test_vendor_interception_clears_only_g8_and_preserves_replies(self):
        reply = b"\x11\x01\x0c\x01" + bytes(16)
        self.assertEqual(self.repeat.vendor_report(reply), reply)
        self.assertEqual(self.repeat.vendor_report(vendor_buttons(0x07, g6=True)), vendor_buttons(0x05, g6=True))
        self.assertIn("G8 down", self.state.last_control)
        self.state.settings = replace(self.state.settings, suppress=False)
        self.assertEqual(self.repeat.vendor_report(vendor_buttons(0x02)), vendor_buttons(0x02))
        self.repeat.vendor_report(vendor_buttons())
        self.assertEqual(self.state.last_control, "G8 up")

    def test_repeat_runs_while_stationary_and_preserves_live_movement(self):
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 1), (PHYSICAL, None))
        self.repeat.vendor_report(vendor_buttons(0x02))
        expected_down = b"\x02\x03" + STILL[2:]
        self.assertEqual(self.repeat.mouse_reports(None, 2), (None, expected_down))
        self.assertEqual(self.rng.uniform.call_args_list[0].args, (35, 50))
        low, high = self.rng.uniform.call_args_list[1].args
        self.assertAlmostEqual(low, 11.7)
        self.assertAlmostEqual(high, 14.3)
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2.01), (b"\x02\x03" + PHYSICAL[2:], None))
        other = b"\x03" + PHYSICAL[1:]
        self.assertEqual(self.repeat.mouse_reports(other, 2.043), (other, STILL))
        self.assertEqual(self.repeat.mouse_reports(None, 2.075), (None, None))
        self.assertEqual(self.repeat.mouse_reports(None, 2.078), (None, expected_down))
        self.repeat.vendor_report(vendor_buttons())
        self.assertEqual(self.repeat.mouse_reports(None, 2.079), (None, STILL))
        self.assertEqual(self.repeat.mouse_reports(None, 3), (None, None))

    def test_releases_do_not_drop_physical_left_and_settings_cancel_repeat(self):
        self.repeat.mouse_reports(PHYSICAL, 1)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.repeat.mouse_reports(None, 2)
        physical_left = b"\x02\x03" + PHYSICAL[2:]
        self.assertEqual(self.repeat.mouse_reports(physical_left, 2.01), (physical_left, None))
        self.state.settings = replace(self.state.settings, output="Middle")
        self.assertEqual(self.repeat.mouse_reports(None, 2.02), (None, None))
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2.03), (PHYSICAL, None))
        self.assertEqual(self.repeat.mouse_reports(None, 3), (None, None))
        self.repeat.vendor_report(vendor_buttons())
        self.repeat.mouse_reports(None, 3.01)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 3.02), (None, b"\x02\x06" + STILL[2:]))

    def test_boot_protocol_suspends_overlay(self):
        usb = Mock()
        with patch("pi_bridge.native_passthrough.os.read", return_value=b""):
            forward_control(usb, 99, (0x21, 0x0B, 0, 0, 0), repeat=self.repeat)
            self.assertFalse(self.repeat.report_protocol)
            self.assertEqual(self.repeat.vendor_report(vendor_buttons(0x02)), vendor_buttons(0x02))
            self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 1), (PHYSICAL, None))
            forward_control(usb, 99, (0x21, 0x0B, 1, 0, 0), repeat=self.repeat)
            self.assertTrue(self.repeat.report_protocol)
            self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2), (PHYSICAL, None))

    def test_mouse_sequence_preserves_motion_and_resets_on_release(self):
        self.state.settings = replace(self.state.settings, sequence="Left 20 30\nMiddle 35 40").validate()
        self.repeat.mouse_reports(PHYSICAL, 1)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 2), (None, b"\x02\x03" + STILL[2:]))
        self.assertEqual(self.repeat.mouse_reports(None, 2.021), (None, STILL))
        self.assertEqual(self.repeat.mouse_reports(None, 2.05), (None, None))
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2.052), (b"\x02\x06" + PHYSICAL[2:], None))
        self.repeat.vendor_report(vendor_buttons())
        self.assertEqual(self.repeat.mouse_reports(None, 2.053), (None, STILL))
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 3), (None, b"\x02\x03" + STILL[2:]))
        self.rng.uniform.assert_not_called()

    def test_button_and_wheel_remaps_preserve_unmapped_input(self):
        self.state.settings = replace(self.state.settings, enabled=False, button_map={"Right": "Middle", "G7": "Side"},
                                      wheel_map={"Up": "Right"})
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 1),
                         (bytes.fromhex("02 04 01 34 78 56 00 01"), None))
        self.assertEqual(self.repeat.vendor_report(vendor_buttons(0x04)), vendor_buttons())
        self.assertEqual(self.repeat.mouse_reports(None, 1.01), (None, b"\x02\x0c" + STILL[2:]))
        self.repeat.vendor_report(vendor_buttons())
        self.assertEqual(self.repeat.mouse_reports(None, 1.02), (None, b"\x02\x04" + STILL[2:]))

    def test_remapped_click_releases_after_its_configured_hold(self):
        self.state.settings = replace(self.state.settings, button_map={"G7": "Click Middle"})
        self.repeat.mouse_reports(PHYSICAL, 1)
        self.repeat.vendor_report(vendor_buttons(0x04))
        self.assertEqual(self.repeat.mouse_reports(None, 2), (None, b"\x02\x06" + STILL[2:]))
        self.assertEqual(self.repeat.mouse_reports(None, 2.043), (None, STILL))
        self.assertEqual(self.repeat.mouse_reports(None, 3), (None, None))

    def test_tap_sequence_completes_after_release_and_restarts_from_first_step(self):
        self.state.settings = replace(self.state.settings, mode="tap", sequence="Left 20 30\nMiddle 35 40")
        self.repeat.mouse_reports(PHYSICAL, 1)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 2), (None, b"\x02\x03" + STILL[2:]))
        self.repeat.vendor_report(vendor_buttons())
        self.assertEqual(self.repeat.mouse_reports(None, 2.021), (None, STILL))
        self.assertEqual(self.repeat.mouse_reports(None, 2.052), (None, b"\x02\x06" + STILL[2:]))
        self.assertEqual(self.repeat.mouse_reports(None, 2.088), (None, STILL))
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 2.09), (None, b"\x02\x03" + STILL[2:]))

    def test_physical_trigger_stops_hold_immediately_on_release(self):
        self.state.settings = replace(self.state.settings, trigger="Right", mode="hold")
        self.repeat.mouse_reports(bytes.fromhex("02 00 01 00 00 00 00 00"), 1)
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2), (b"\x02\x01" + PHYSICAL[2:], None))
        released = b"\x02\x00" + STILL[2:]
        self.assertEqual(self.repeat.mouse_reports(released, 2.01), (released, None))

    def test_pull_down_requires_both_physical_buttons_and_stops_on_release(self):
        self.state.settings = replace(self.state.settings, pull_down=True, pull_speed=1000,
                                      pull_variation=0, pull_angle=0)
        idle = bytes(13)
        pressed = b"\x03" + idle[1:]
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        repeat.mouse_reports(idle, 1)
        repeat.mouse_reports(pressed, 2)
        self.assertEqual(repeat.mouse_reports(None, 2.01),
                         (None, bytes.fromhex("03 00 00 00 08 00 00 00 00 00 00 00 00")))
        self.assertEqual(repeat.mouse_reports(idle, 2.02), (idle, None))
        self.assertEqual(repeat.mouse_reports(None, 3), (None, None))

    def test_pull_down_follows_repeat_through_click_gaps_and_stops_on_release(self):
        self.state.settings = replace(self.state.settings, pull_down=True, pull_with_repeat=True, pull_speed=1000,
                                      pull_variation=0, pull_angle=0)
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        idle = bytes(13)
        left = b"\x01" + idle[1:]
        pulled = bytes.fromhex("00 00 00 00 08 00 00 00 00 00 00 00 00")
        repeat.mouse_reports(idle, 1)
        repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(repeat.mouse_reports(None, 2), (None, left))
        self.assertEqual(repeat.mouse_reports(None, 2.01), (None, b"\x01" + pulled[1:]))
        self.assertEqual(repeat.mouse_reports(None, 2.05), (None, pulled))
        self.assertEqual(repeat.mouse_reports(None, 2.06), (None, pulled))
        self.assertEqual(repeat.mouse_reports(None, 2.08), (None, b"\x01" + pulled[1:]))
        repeat.vendor_report(vendor_buttons())
        self.assertEqual(repeat.mouse_reports(None, 2.09), (None, idle))
        self.assertEqual(repeat.mouse_reports(None, 2.10), (None, None))

    def test_pull_down_with_repeat_respects_binding_mode_and_enable_switches(self):
        for flags in ({"pull_with_repeat": False}, {"pull_down": False}, {"enabled": False}, {"armed": False},
                      {"mode": "tap"}, {"mode": "hold"}):
            with self.subTest(flags=flags):
                self.state.settings = replace(
                    RepeatSettings(pull_down=True, pull_with_repeat=True, pull_speed=1000), **flags,
                )
                repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
                repeat.mouse_reports(bytes(13), 1)
                repeat.vendor_report(vendor_buttons(0x02))
                repeat.mouse_reports(None, 2)
                self.assertEqual(repeat.mouse_reports(None, 2.01), (None, None))

    def test_pause_button_overrides_repeat_trigger_without_pausing_clicks(self):
        self.state.settings = replace(self.state.settings, pull_down=True, pull_with_repeat=True, pull_speed=1000,
                                      pull_variation=0, pull_angle=0, pull_pause_button="Side", pull_pause_input="block")
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        idle = bytes(13)
        left = b"\x01" + idle[1:]
        side = b"\x08" + idle[1:]
        pulled = bytes.fromhex("01 00 00 00 08 00 00 00 00 00 00 00 00")
        repeat.mouse_reports(idle, 1)
        repeat.vendor_report(vendor_buttons(0x02))
        repeat.mouse_reports(None, 2)
        self.assertEqual(repeat.mouse_reports(None, 2.01), (None, pulled))
        self.assertEqual(repeat.mouse_reports(side, 2.02), (left, None))
        self.assertEqual(repeat.mouse_reports(None, 2.05), (None, idle))
        self.assertEqual(repeat.mouse_reports(None, 2.08), (None, left))
        self.assertEqual(repeat.mouse_reports(idle, 2.09), (left, None))
        self.assertEqual(repeat.mouse_reports(None, 2.10), (None, pulled))

    def test_physical_pause_button_stops_and_resumes_pull_down_with_original_input(self):
        self.state.settings = replace(self.state.settings, pull_down=True, pull_speed=1000,
                                      pull_variation=0, pull_angle=0, pull_pause_button="Side",
                                      pull_pause_input="pass", button_map={"Side": "Ignore"})
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        idle = bytes(13)
        chord = b"\x03" + idle[1:]
        paused_motion = bytes.fromhex("0b 00 05 00 fe ff 00 00 12 34 56 78 90")
        pulled = bytes.fromhex("03 00 00 00 08 00 00 00 00 00 00 00 00")
        repeat.mouse_reports(idle, 1)
        repeat.mouse_reports(chord, 2)
        self.assertEqual(repeat.mouse_reports(None, 2.01), (None, pulled))
        self.assertEqual(repeat.mouse_reports(paused_motion, 2.02), (paused_motion, None))
        self.assertEqual(repeat.mouse_reports(None, 3), (None, None))
        self.assertEqual(repeat.mouse_reports(chord, 4), (chord, None))
        self.assertEqual(repeat.mouse_reports(None, 4.01), (None, pulled))

    def test_physical_pause_button_block_overrides_remap_only_when_pull_down_is_enabled(self):
        self.state.settings = replace(self.state.settings, pull_down=True, pull_pause_button="Right",
                                      pull_pause_input="block", button_map={"Right": "Middle"})
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 1), (b"\x02\x00" + PHYSICAL[2:], None))
        self.state.settings = replace(self.state.settings, pull_down=False)
        self.assertEqual(self.repeat.mouse_reports(PHYSICAL, 2), (b"\x02\x04" + PHYSICAL[2:], None))

    def test_logitech_pause_input_policy_and_pull_down_resume(self):
        idle = bytes(13)
        chord = b"\x03" + idle[1:]
        pulled = bytes.fromhex("03 00 00 00 08 00 00 00 00 00 00 00 00")
        for policy, suppress, forwarded in (("mapping", True, 0x04), ("pass", True, 0x06), ("block", False, 0x04)):
            with self.subTest(policy=policy):
                self.state.settings = RepeatSettings(pull_down=True, pull_speed=1000, pull_variation=0, pull_angle=0,
                                                     pull_pause_button="G8", pull_pause_input=policy,
                                                     suppress=suppress, output="Middle", mode="hold")
                repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
                repeat.mouse_reports(idle, 1)
                repeat.mouse_reports(chord, 2)
                self.assertEqual(repeat.vendor_report(vendor_buttons(0x06)), vendor_buttons(forwarded))
                self.assertEqual(repeat.mouse_reports(None, 2.01), (None, b"\x07" + idle[1:]))
                self.assertEqual(repeat.mouse_reports(None, 3), (None, None))
                self.assertEqual(repeat.vendor_report(vendor_buttons(0x04)), vendor_buttons(0x04))
                self.assertEqual(repeat.mouse_reports(None, 4), (None, chord))
                self.assertEqual(repeat.mouse_reports(None, 4.01), (None, pulled))

    def test_wiggle_sends_opposite_cursor_deltas_before_click(self):
        self.state.settings = replace(self.state.settings, wiggle=True)
        still = bytes.fromhex("02 00 00 00 00 00 00 00")
        self.repeat.mouse_reports(still, 1)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 2), (None, bytes.fromhex("02 00 00 01 00 00 00 00")))
        self.assertEqual(self.repeat.mouse_reports(None, 2.005), (None, bytes.fromhex("02 00 00 ff 0f 00 00 00")))
        self.assertEqual(self.repeat.mouse_reports(None, 2.01), (None, b"\x02\x01" + still[2:]))

    def test_pause_releases_generated_button_and_rearming_needs_fresh_trigger(self):
        self.repeat.mouse_reports(PHYSICAL, 1)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.repeat.mouse_reports(None, 2)
        self.state.settings = replace(self.state.settings, armed=False)
        self.assertEqual(self.repeat.mouse_reports(None, 2.01), (None, STILL))
        self.state.settings = replace(self.state.settings, armed=True)
        self.assertEqual(self.repeat.mouse_reports(None, 3), (None, None))
        self.repeat.vendor_report(vendor_buttons())
        self.repeat.mouse_reports(None, 3.01)
        self.repeat.vendor_report(vendor_buttons(0x02))
        self.assertEqual(self.repeat.mouse_reports(None, 3.02), (None, b"\x02\x03" + STILL[2:]))

    def test_existing_g8_profile_loads_and_motion_presets_save_independently(self):
        with tempfile.TemporaryDirectory() as temp:
            filename = Path(temp) / "settings.native-repeat.json"
            filename.write_text('{"trigger":"G8","cps":12,"hold_min":32,"hold_max":46}')
            state = State(filename, RepeatSettings)
            self.assertEqual(state.settings.trigger, "G8")
            self.assertEqual(state.settings.cps, 12)
            self.assertEqual(state.settings.pull_pause_button, "")
            self.assertFalse(state.settings.pull_with_repeat)
            form = {"operation": "save_motion", "motion_name": "Gentle", "pull_speed": "15",
                    "pull_variation": "5", "pull_angle": "2"}
            update_repeat_settings(state, form.get, self.repeat.layout)
            restarted = State(filename, RepeatSettings)
            self.assertEqual(restarted.settings.mode, "repeat")
            self.assertEqual(restarted.settings.cps, 12)
            self.assertEqual(restarted.settings.hold_min, 32)
            self.assertEqual(restarted.settings.motion_presets["Gentle"]["pull_speed"], 15)

    def test_interrupt_loop_writes_transitions_when_receiver_is_idle(self):
        usb = Mock()
        stop = threading.Event()
        counts = [0, 0]
        endpoint = bytes((7, 5, 0x81, 3, 8, 0, 1))
        written = []
        down = b"\x02\x03" + STILL[2:]
        debug = self.state.motion_debug = MotionDebug(self.repeat.layout)
        debug.start(self.state, None)

        def capture(_address, _size):
            if usb.interrupt_in.call_count == 1:
                return PHYSICAL
            if not stop.wait(timeout=1):
                stop.set()
            return None

        def write(_fd, packet):
            written.append(packet)
            if packet == PHYSICAL:
                self.repeat.vendor_report(vendor_buttons(0x02))
            elif packet == down:
                self.repeat.vendor_report(vendor_buttons())
            elif packet == STILL:
                stop.set()

        usb.interrupt_in.side_effect = capture
        with patch("pi_bridge.native_passthrough.write_exact", side_effect=write):
            relay_mapped_mouse(usb, endpoint, 99, stop, counts, self.repeat)
        usb.interrupt_in.assert_called_with(0x81, 8)
        self.assertEqual(written, [PHYSICAL, down, STILL])
        self.assertEqual(counts, [1, 3])
        result = summarize(debug.layout, debug.active)
        self.assertIn("Physical reports with changed X/Y · 0 of 1", result["lines"])
        self.assertIn("Generated reports with movement · 0", result["lines"])
        self.assertEqual([control for _, control in result["controls"]], ["G8 down", "G8 up"])

    def test_receiver_keeps_reading_while_desktop_write_is_blocked(self):
        usb = Mock()
        stop = threading.Event()
        write_started = threading.Event()
        next_read = threading.Event()
        counts = [0, 0]
        endpoint = bytes((7, 5, 0x81, 3, 8, 0, 1))
        written = []
        moved = b"\x02\x00" + PHYSICAL[2:]

        def capture(_address, _size):
            call = usb.interrupt_in.call_count
            if call == 1:
                return PHYSICAL
            if call == 2 and write_started.wait(timeout=1):
                return moved
            next_read.set()
            if not stop.wait(timeout=1):
                stop.set()
            return None

        def write(_fd, packet):
            written.append(packet)
            if packet == PHYSICAL:
                write_started.set()
                if not next_read.wait(timeout=1):
                    stop.set()
            else:
                stop.set()

        usb.interrupt_in.side_effect = capture
        with patch("pi_bridge.native_passthrough.write_exact", side_effect=write):
            relay_mapped_mouse(usb, endpoint, 99, stop, counts, self.repeat)
        self.assertEqual(written, [PHYSICAL, moved])
        self.assertEqual(counts, [2, 2])

    def test_native_settings_page_updates_persisted_repeat_without_restarting(self):
        def start_server(*args, **kwargs):
            nonlocal port
            server = serve(*args, **kwargs)
            port = server.server_port
            return server

        port = None
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "native-repeat.json"
            with patch("pi_bridge.native_repeat.serve", side_effect=start_server):
                with repeat_settings(config, 0, self.repeat.layout) as repeat:
                    self.assertEqual(repeat.state.settings.cps, 13)
                    browser = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                    self.addCleanup(browser.close)
                    browser.request("GET", "/")
                    response = browser.getresponse()
                    self.assertEqual(response.status, 200)
                    page = response.read().decode()
                    self.assertIn('name="pull_pause_button"', page)
                    self.assertIn('name="pull_pause_input"', page)
                    self.assertIn('name="pull_with_repeat"', page)
                    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                    settings = {"csrf": csrf, "enabled": "1", "armed": "1", "trigger": "G7", "output": "Right",
                                "cps": "20", "variation": "10", "hold_min": "30", "hold_max": "50",
                                "pull_toggle_button": "G6", "pull_toggle_count": "4", "pull_toggle_ms": "1200",
                                "pull_down": "1", "pull_with_repeat": "1",
                                "pull_pause_button": "G9", "pull_pause_input": "block"}
                    headers = {"Content-Type": "application/x-www-form-urlencoded"}
                    browser.request("POST", "/", urlencode(settings), headers)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                    self.assertEqual(repeat.state.settings.cps, 13)
                    settings["hold_max"] = "40"
                    settings["sequence"] = "Left 20 50\nMiddle 25 40"
                    browser.request("POST", "/", urlencode(settings), headers)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 303)
                    response.read()
                    self.assertEqual(repeat.state.settings.cps, 20)
                    self.assertEqual(repeat.state.settings.trigger, "G7")
                    self.assertEqual(repeat.state.settings.steps(), [("Left", 20, 50), ("Middle", 25, 40)])
                    browser.close()
            restarted = State(config, RepeatSettings)
            self.assertEqual(restarted.settings, repeat.state.settings)
            self.assertEqual(restarted.settings.pull_pause_button, "G9")
            self.assertEqual(restarted.settings.pull_pause_input, "block")
            self.assertEqual(restarted.settings.profiles["Default"]["pull_pause_input"], "block")
            self.assertEqual(restarted.settings.pull_toggle_button, "G6")
            self.assertEqual(restarted.settings.pull_toggle_count, 4)
            self.assertEqual(restarted.settings.profiles["Default"]["pull_toggle_ms"], 1200)
            self.assertTrue(restarted.settings.pull_with_repeat)
            self.assertTrue(restarted.settings.profiles["Default"]["pull_with_repeat"])

    def test_network_dashboard_requires_credentials_and_same_origin(self):
        def start_server(*args, **kwargs):
            nonlocal port
            server = serve(*args, **kwargs)
            port = server.server_port
            return server

        port = None
        with tempfile.TemporaryDirectory() as temp, patch("pi_bridge.native_repeat.serve", side_effect=start_server):
            config = Path(temp) / "settings.native-repeat.json"
            with repeat_settings(config, 0, self.repeat.layout, listen="0.0.0.0") as repeat:
                browser = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                self.addCleanup(browser.close)
                browser.request("GET", "/api/settings")
                response = browser.getresponse()
                self.assertEqual(response.status, 401)
                response.read()
                password_file = config.with_name("web-password")
                self.assertEqual(password_file.stat().st_mode & 0o777, 0o600)
                password = password_file.read_text().strip()
                auth = "Basic " + b64encode(f"hwac:{password}".encode()).decode()
                host = f"mouse.local:{port}"
                headers = {"Host": host, "Authorization": auth, "Content-Type": "application/x-www-form-urlencoded"}
                browser.request("GET", "/", headers=headers)
                response = browser.getresponse()
                self.assertEqual(response.status, 200)
                csrf = re.search(r'name="csrf" value="([^"]+)"', response.read().decode())[1]
                form = urlencode({"csrf": csrf, "operation": "pause"})
                browser.request("POST", "/", form, {**headers, "Origin": "http://other.test"})
                response = browser.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
                self.assertTrue(repeat.state.settings.armed)
                browser.request("POST", "/", form, {**headers, "Origin": f"http://{host}"})
                response = browser.getresponse()
                self.assertEqual(response.status, 303)
                response.read()
                self.assertFalse(repeat.state.settings.armed)
                browser.close()

    def test_multi_press_counts_physical_edges_only_and_preserves_input(self):
        self.state.settings = RepeatSettings(pull_toggle_button="Middle", pull_toggle_count=2,
                                             pull_toggle_ms=500, pull_speed=1000, pull_variation=0)
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        idle = bytes(13)
        down = b"\x04" + idle[1:]
        chord = b"\x03" + idle[1:]
        both = b"\x07" + idle[1:]
        for now, packet in ((1, idle), (1.1, down), (1.2, down), (1.3, idle), (2, down), (2.1, chord)):
            self.assertEqual(repeat.mouse_reports(packet, now), (packet, None))
        self.assertFalse(repeat.settings.pull_down)
        self.assertEqual(repeat.mouse_reports(both, 2.2), (both, None))
        self.assertTrue(repeat.settings.pull_down)
        self.assertFalse(self.state.settings.pull_down)
        self.assertEqual(repeat.mouse_reports(chord, 2.3), (chord, None))
        self.assertEqual(repeat.mouse_reports(None, 2.4), (None, None))
        repeat.mouse_reports(idle, 2.5)
        repeat.mouse_reports(chord, 2.6)
        self.assertIsNotNone(repeat.mouse_reports(None, 2.61)[1])
        repeat.mouse_reports(both, 2.7)
        repeat.mouse_reports(chord, 2.8)
        self.assertEqual(repeat.mouse_reports(both, 2.9), (both, None))
        self.assertFalse(repeat.settings.pull_down)
        self.assertEqual(repeat.mouse_reports(None, 3), (None, None))

    def test_multi_press_vendor_preserves_mapping_pause_and_protocol_reset(self):
        self.state.settings = RepeatSettings(pull_toggle_button="G9", pull_toggle_count=2,
                                             button_map={"G9": "Middle"})
        idle = bytes(13)
        repeat = NativeRepeat(mouse_report(C547_DESCRIPTOR, 16), self.state, self.rng)
        repeat.mouse_reports(idle, 1)
        def press():
            self.assertEqual(repeat.vendor_report(vendor_buttons(1)), vendor_buttons())
            repeat.vendor_report(vendor_buttons(1))
            repeat.vendor_report(vendor_buttons())
        press()
        repeat.mouse_reports(None, 2)
        self.assertFalse(repeat.settings.pull_down)
        repeat.report_protocol = False
        repeat.mouse_reports(idle, 3)
        repeat.report_protocol = True
        repeat.mouse_reports(idle, 4)
        press()
        repeat.mouse_reports(None, 5)
        self.assertFalse(repeat.settings.pull_down)
        repeat.vendor_report(vendor_buttons(1))
        self.assertEqual(repeat.mouse_reports(None, 6)[1], b"\x04" + idle[1:])
        self.assertTrue(repeat.settings.pull_down)
        self.state.settings = replace(self.state.settings, armed=False)
        self.assertEqual(repeat.mouse_reports(None, 7), (None, idle))
        repeat.vendor_report(vendor_buttons())
        for _ in range(3):
            self.assertEqual(repeat.vendor_report(vendor_buttons(1)), vendor_buttons(1))
            repeat.vendor_report(vendor_buttons())
        repeat.mouse_reports(None, 8)
        self.assertFalse(repeat.settings.pull_down)
        self.assertFalse(repeat.settings.armed)

    def test_multi_press_validation_and_legacy_defaults(self):
        self.assertFalse(RepeatSettings().pull_toggle_button)
        for invalid in ({"pull_toggle_button": "Wheel"}, {"pull_toggle_count": 1},
                        {"pull_toggle_count": 2.5}, {"pull_toggle_ms": 0}, {"pull_toggle_ms": 5001}):
            with self.assertRaises(ValueError):
                RepeatSettings(**invalid).validate()


if __name__ == "__main__":
    unittest.main()
