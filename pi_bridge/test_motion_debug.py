from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .motion_debug import CAPTURE_SECONDS, MotionDebug
from .native_mouse import mouse_report
from .native_repeat import RepeatSettings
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

    def packet(self, x=0, y=0, buttons=0):
        return self.layout.overlay(bytes(self.layout.length), buttons, axes={"x": x, "y": y})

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
        self.debug.control("G8 down", 100.004)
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
