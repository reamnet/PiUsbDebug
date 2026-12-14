from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .motion_debug import CAPTURE_SECONDS, MotionDebug
from .native_mouse import mouse_report
from .native_repeat import TRIGGERS, NativeRepeat, RepeatSettings
from .test_native_repeat import C547_DESCRIPTOR


class MotionDebugTests(unittest.TestCase):
    def setUp(self):
        self.layout = mouse_report(C547_DESCRIPTOR, 16)
        self.debug = MotionDebug(self.layout)
        self.state = SimpleNamespace(settings=RepeatSettings())
        clock = patch("pi_bridge.motion_debug.time.monotonic", return_value=100.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.debug.start(self.state, None)

    def packet(self, x=0, y=0, buttons=0, wheel=0, pan=0):
        return self.layout.overlay(bytes(self.layout.length), buttons, axes={"x": x, "y": y, "wheel": wheel, "pan": pan})

    def finish(self):
        self.clock.return_value += CAPTURE_SECONDS
        return self.debug.status()["result"]

    def test_button_changes_do_not_count_as_motion_changes(self):
        raw = self.packet(17, -22)
        clicked = self.packet(17, -22, buttons=1)
        self.debug.record(raw, clicked, 100.001, 100.002, 100.003, True)
        self.debug.record(None, self.packet(buttons=1), None, 100.004, 100.005, True)
        result = self.finish()
        self.assertIn("Physical reports with changed X/Y · 0 of 1", result["lines"])
        self.assertIn("Generated reports with movement · 0", result["lines"])
        self.assertEqual(result["peaks"], [(0.002, (17, -22), (17, -22), 1.0)])

    def test_timing_and_generated_motion_are_reported_separately(self):
        self.debug.record(self.packet(-8, 2), self.packet(-8, 5), 100.005, 100.011, 100.014, True)
        self.debug.record(None, self.packet(1), None, 100.015, 100.016, True)
        self.debug.record(b"\x00", b"\x00", 100.017, 100.018, 100.019, True)
        self.debug.queue_wait(100.005)
        self.debug.control("G8 down", 100.004, receiver=TRIGGERS["G8"][0], desktop=0)
        result = self.finish()
        self.assertIn("Physical reports with changed X/Y · 1 of 1", result["lines"])
        self.assertIn("Generated reports with movement · 1", result["lines"])
        self.assertIn("Queue-full waits · 1", result["lines"])
        self.assertIn("Unclassified reports · 1 · older samples trimmed · 0", result["lines"])
        self.assertIn("Receiver read to desktop submit: 1.00 / 6.00 / 6.00 ms (2 samples)", result["lines"])
        self.assertEqual(result["controls"], [(0.004, "G8 down")])
        self.assertEqual(result["peaks"][0], (0.011, (-8, 2), (-8, 5), 6.0))

    def test_capture_filters_out_old_reports_and_stops_after_ten_seconds(self):
        packet = self.packet(4)
        self.debug.record(packet, packet, 99.001, 99.002, 99.003, True)
        self.debug.record(packet, packet, 110.001, 110.002, 110.003, True)
        self.debug.record(packet, packet, 100.001, 100.002, 100.003, False)
        with self.assertRaisesRegex(ValueError, "already running"):
            self.debug.start(self.state, None)
        result = self.finish()
        self.assertEqual(result["peaks"], [])
        self.assertIn("Unclassified reports · 1 · older samples trimmed · 0", result["lines"])
        self.assertEqual(self.debug.status()["result"], result)

    def test_long_gaps_are_visible_separately_from_active_motion_timing(self):
        packet = self.packet(4)
        self.debug.record(packet, packet, 100.001, 100.002, 100.003, True)
        self.debug.record(packet, packet, 100.151, 100.202, 100.203, True)
        result = self.finish()
        self.assertIn("Receiver motion gap: waiting for samples", result["lines"])
        self.assertIn("Motion gaps over 100 ms, including pauses · receiver 1 (max 150.00 ms), "
                      "desktop 1 (max 200.00 ms)", result["lines"])

    def test_timeline_exports_mouse_and_logitech_input_only_after_capture(self):
        vendor_bits = {name: bit for name, (bit, _, _) in TRIGGERS.items()}
        self.state.motion_debug = self.debug
        repeat = NativeRepeat(self.layout, self.state, None)
        # G7 passes through and G8 is suppressed by the default repeat binding.
        notification = bytes.fromhex("11 01 0c 00 06") + bytes(15)
        repeat.vendor_report(notification)
        raw = self.packet(10, -4, buttons=1, wheel=-2, pan=1)
        sent = self.packet(12, -3, buttons=2, wheel=2, pan=-1)
        self.debug.record(raw, sent, 100.001, 100.0015, 100.00175, True)
        self.debug.record(None, self.packet(buttons=4), None, 100.002, 100.003, True)
        self.debug.record(b"\0", b"\0", 100.003, 100.004, 100.005, False)
        self.assertIsNone(self.debug.timeline(vendor_bits))
        result = self.finish()
        self.assertNotIn("reports", result)
        timeline = self.debug.timeline(vendor_bits)
        self.assertEqual(timeline["id"], result["id"])
        self.assertEqual(timeline["reports"], [(1000, 1500, 1750, (10, -4, -2, 1, 1), (12, -3, 2, -1, 2)),
                                               (None, 2000, 3000, None, (0, 0, 0, 0, 4)),
                                               (3000, 4000, 5000, None, None)])
        self.assertEqual(timeline["vendor"], [(0, 0b0110, 0b0010)])
        self.assertEqual(timeline["vendor_buttons"]["G8"], 0b0100)
        self.debug.start(self.state, None)
        self.assertIsNone(self.debug.timeline(vendor_bits))

    def test_graph_capture_keeps_only_bounded_samples_and_tracks_trim_counts(self):
        self.finish()
        with patch("pi_bridge.motion_debug.MAX_REPORTS", 2), patch("pi_bridge.motion_debug.MAX_VENDOR_REPORTS", 2):
            self.debug.start(self.state, None)
            for offset in (0.001, 0.002, 0.003):
                now = self.clock.return_value + offset
                packet = self.packet(5)
                self.debug.record(packet, packet, now, now, now, True)
                self.debug.control("", now, receiver=0, desktop=0)
        self.finish()
        timeline = self.debug.timeline({})
        self.assertEqual([row[0] for row in timeline["reports"]], [2000, 3000])
        self.assertEqual([row[0] for row in timeline["vendor"]], [2000, 3000])
        self.assertEqual((timeline["trimmed"], timeline["vendor_trimmed"]), (1, 1))
