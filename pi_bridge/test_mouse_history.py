from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .mouse_history import MouseHistory


class MouseHistoryTests(unittest.TestCase):
    def test_logging_checkpoints_restart_and_pause_without_counting_disabled_traffic(self):
        log = TemporaryDirectory()
        self.addCleanup(log.cleanup)
        filename = Path(log.name) / "history.json"
        state = SimpleNamespace(report_counts=[100, 110], queue_waits=1)
        with patch("pi_bridge.mouse_history.utc_day", return_value="2026-12-14"):
            history = MouseHistory(filename, state)
            self.assertFalse(history.status()["enabled"])
            history.checkpoint(force=True)
            self.assertFalse(filename.exists())
            history.configure(state, {"history_action": "enable"}.get)
            state.report_counts[:] = [130, 150]
            state.queue_waits = 3
            self.assertEqual(history.status()["totals"], {"receiver_reports": 30, "desktop_reports": 40, "queue_waits": 2})
            history.checkpoint(force=True)

            state.report_counts[:] = [0, 0]
            state.queue_waits = 0
            restarted = MouseHistory(filename, state)
            self.assertTrue(restarted.status()["enabled"])
            state.report_counts[:] = [7, 8]
            restarted.configure(state, {"history_action": "disable"}.get)
            state.report_counts[:] = [200, 200]
            paused = MouseHistory(filename, state).status()
            self.assertFalse(paused["enabled"])
            self.assertEqual(paused["totals"], {"receiver_reports": 37, "desktop_reports": 48, "queue_waits": 2})
            self.assertEqual(paused["days"], {"2026-12-14": paused["totals"]})

    def test_daily_retention_keeps_all_time_totals_and_throttles_saves(self):
        log = TemporaryDirectory()
        self.addCleanup(log.cleanup)
        filename = Path(log.name) / "history.json"
        state = SimpleNamespace(report_counts=[0, 0], queue_waits=0)
        with patch("pi_bridge.mouse_history.time.monotonic", return_value=0) as now:
            history = MouseHistory(filename, state)
            history.configure(state, {"history_action": "enable"}.get)
            initial = filename.read_bytes()
            for day in range(1, 32):
                state.report_counts[:] = [day, day]
                with patch("pi_bridge.mouse_history.utc_day", return_value=f"2026-12-{day:02}"):
                    history.checkpoint()
            self.assertEqual(filename.read_bytes(), initial)
            now.return_value = 300
            history.checkpoint()
        saved = MouseHistory(filename, state).status()
        self.assertEqual(len(saved["days"]), 30)
        self.assertNotIn("2026-12-01", saved["days"])
        self.assertEqual(saved["totals"]["receiver_reports"], 31)
