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

    def test_delayed_timed_capture_uses_the_selected_window(self):
        self.finish()
        self.debug.start(self.state, {"capture_seconds": "30", "capture_delay": "10"}.get)
        self.assertEqual(self.debug.status()["starts_in"], 10)
        start = self.debug.active.start
        packet = self.packet(3)
        for offset in (-1, 0.5, 25, 31):
            ts = start + offset
            self.debug.record(packet, packet, ts, ts, ts, True)
        self.clock.return_value = start + 30
        self.assertEqual(self.debug.status()["result"]["duration"], 30)
        timeline = self.debug.timeline({})
        self.assertEqual(timeline["duration_us"], 30_000_000)
        self.assertEqual([report[0] for report in timeline["reports"]], [500_000, 25_000_000])

    def test_rolling_capture_keeps_recent_samples_and_can_cancel_a_delay(self):
        self.finish()
        options = {"capture_action": "rolling", "capture_delay": "5"}
        self.debug.start(self.state, options.get)
        self.debug.stop()
        self.assertIsNone(self.debug.status()["result"])
        self.debug.start(self.state, options.get)
        start = self.debug.active.start
        self.clock.return_value = start + 18
        self.assertEqual(self.debug.status()["rolling"], 10)
        packet = self.packet(6)
        for offset in (1, 8.5, 17):
            ts = start + offset
            self.debug.record(packet, packet, ts, ts, ts, True)
            self.debug.queue_wait(ts)
            self.debug.control("G8 down", ts, receiver=1, desktop=0)
        self.debug.stop()
        result = self.debug.status()["result"]
        self.assertIn("Queue-full waits · 2", result["lines"])
        self.assertEqual(result["controls"], [(0.5, "G8 down"), (9.0, "G8 down")])
        timeline = self.debug.timeline({"G8": 1})
        self.assertEqual([report[0] for report in timeline["reports"]], [500_000, 9_000_000])
        self.assertEqual([report[0] for report in timeline["vendor"]], [500_000, 9_000_000])

    def test_live_partial_replacements_independent_clients_and_export(self):
        vendor = {"G8": TRIGGERS["G8"][0]}
        packet = self.packet(-12, 2, buttons=1, wheel=2)
        self.clock.return_value = 100.02
        self.debug.record(packet, packet, 100.001, 100.002, 100.003, True)
        self.debug.control("", 100.01, receiver=vendor["G8"], desktop=0)
        first = self.debug.live(vendor)
        self.assertEqual(first["bins"][0]["vendor:G8"], [1, 0])
        self.assertEqual(first["bins"][0]["timing"], [1, 1])
        self.assertEqual(self.debug.live(vendor, first["cursor"])["bins"], {})
        self.debug.record(packet, packet, 100.011, 100.012, 100.013, True)
        change = self.debug.live(vendor, first["cursor"])
        self.assertFalse(change["reset"])
        self.assertEqual(first["bins"][0]["reports"], [1, 1])
        row = change["bins"][0]
        self.assertEqual(row["reports"], [2, 2])
        self.assertEqual(row["wheel"], [4, 4])
        self.assertEqual(row["x"], [-12, -12])
        self.assertEqual(row["button:Left"], [1, 1])
        self.assertEqual(self.debug.live(vendor)["bins"], change["bins"])
        self.finish()
        self.assertIsNone(self.debug.live(vendor))
        self.assertEqual(len(self.debug.timeline(vendor)["reports"]), 2)

    def test_live_rolling_windows_idle_expiry_and_restart(self):
        self.finish()
        cursor = ""
        for duration in (10, 30, 60):
            self.debug.start(self.state, {"capture_action": "rolling", "capture_seconds": duration,
                                          "capture_delay": 1}.get)
            self.assertIsNone(self.debug.live({}))
            start = self.debug.active.start
            packet = self.packet(5)
            for i in range(duration * 100):
                at = start + i / 100
                self.debug.record(packet, packet, at, at, at, True)
            self.clock.return_value = start + duration
            page = self.debug.live({}, cursor)
            self.assertTrue(page["reset"])
            self.assertLessEqual(len(page["bins"]), 400)
            cursor = page["cursor"]
            self.clock.return_value += duration + 1
            self.assertEqual(self.debug.live({}, cursor)["bins"], {})
            self.assertEqual(self.debug.live({})["bins"], {})
            self.debug.stop()
            self.debug.status()

    def test_concurrent_live_readers_share_decode_and_track_distinct_packets(self):
        from concurrent.futures import ThreadPoolExecutor

        self.clock.return_value = 100.2
        raw = self.packet(x=1, buttons=1, wheel=2)
        sent = self.packet(x=5, buttons=2, wheel=-1)
        self.debug.record(raw, sent, 100.01, 100.02, 100.04, True)
        self.debug.record(None, sent, None, 100.06, 100.07, True)
        self.debug.record(raw, sent, 100.11, 100.12, 100.13, False)
        with ThreadPoolExecutor(max_workers=4) as workers:
            pages = list(workers.map(self.debug.live, [{}] * 4))
        for page in pages:
            rows = page["bins"]
            self.assertEqual(rows[0]["button:Left"], [1, 0])
            self.assertEqual(rows[0]["button:Right"], [0, 1])
            self.assertEqual(rows[0]["wheel"], [2, -1])
            self.assertEqual(rows[0]["x"], [1, 5])
            self.assertEqual(rows[1]["x"], [None, 5])
            self.assertEqual(rows[1]["reports"], [0, 1])
            self.assertNotIn("button:Right", rows[1])
            self.assertNotIn("x", rows[2])
            self.assertEqual(self.debug.live({}, page["cursor"])["bins"], {})

    def test_catch_up_after_raw_ring_overflow_is_bounded(self):
        self.finish()
        with patch("pi_bridge.motion_debug.MAX_REPORTS", 3):
            self.debug.start(self.state, {"capture_action": "rolling"}.get)
        initial = self.debug.live({})
        packet = self.packet(1)
        for i in range(20):
            self.clock.return_value += .001
            now = self.clock.return_value
            self.debug.record(packet, packet, now, now, now, True)
        page = self.debug.live({}, initial["cursor"])
        self.assertEqual(page["trimmed"], (17, 0))
        self.assertEqual(page["bins"][0]["reports"], [3, 3])
        self.assertTrue(self.debug.live({}, "unrelated.3")["reset"])
        self.assertEqual(self.debug.live({}, page["cursor"])["bins"], {})

    def test_backfill_after_idle_preserves_edges_and_exact_window(self):
        self.finish()
        self.debug.start(self.state, {"capture_action": "rolling"}.get)
        start = self.debug.active.start
        held = self.packet(buttons=1)
        for i in range(1000):
            at = start + i / 1000
            self.debug.record(held, held, at, at, at, True)
        self.debug.record(None, held, None, start + 2, start + 2, True)
        self.clock.return_value = start + 30
        for offset in (20.001, 29.999):
            at = start + offset
            self.debug.record(held, held, at, at, at, True)
        with patch.object(type(self.layout), "matches", return_value=True) as matches:
            rows = self.debug.live({})["bins"]
            self.assertLess(matches.call_count, 12)
        self.assertEqual(list(rows), [400, 599])
        self.assertNotIn("button:Left", rows[400])
