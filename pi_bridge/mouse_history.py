"""Persist mouse report totals without putting disk writes on the USB path."""

from datetime import datetime, timezone
import json
import threading
import time

from .service import write_settings_file


METRICS = ("receiver_reports", "desktop_reports", "queue_waits")
HISTORY_DAYS = 30
SAMPLE_SECONDS = 60
SAVE_SECONDS = 300


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


def valid_counts(row):
    return (isinstance(row, dict) and row.keys() == set(METRICS)
            and all(type(value) is int and value >= 0 for value in row.values()))


class MouseHistory:
    def __init__(self, filename, state):
        self.filename = filename
        self.state = state
        self.lock = threading.Lock()
        self.enabled = False
        self.totals = dict.fromkeys(METRICS, 0)
        self.days = {}
        self.previous = self.counts()
        self.last_save = time.monotonic()
        self.dirty = False
        self.load_error = False
        self.error = ""
        try:
            data = json.loads(filename.read_text())
            days = data["days"]
            if (type(data["enabled"]) is not bool or not valid_counts(data["totals"])
                    or not isinstance(days, dict) or any(not valid_counts(row) for row in days.values())):
                raise ValueError("Invalid mouse history")
            self.enabled, self.totals = data["enabled"], data["totals"]
            self.days = dict(sorted(days.items())[-HISTORY_DAYS:])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError):
            self.load_error = True
            self.error = "Could not read the lifetime log. The existing file was preserved."

    def counts(self):
        received, written = getattr(self.state, "report_counts", (0, 0))
        return received, written, getattr(self.state, "queue_waits", 0)

    def sample(self):
        if not self.enabled:
            return
        current = self.counts()
        changes = [value - before if value >= before else value for value, before in zip(current, self.previous)]
        self.previous = current
        if any(changes):
            today = utc_day()
            row = self.days.setdefault(today, dict.fromkeys(METRICS, 0))
            for name, change in zip(METRICS, changes):
                self.totals[name] += change
                row[name] += change
            if len(self.days) > HISTORY_DAYS:
                del self.days[min(self.days)]
            self.dirty = True

    def save(self):
        write_settings_file(self.filename, {"enabled": self.enabled, "totals": self.totals, "days": self.days})
        self.last_save = time.monotonic()
        self.dirty = False
        self.error = ""

    def configure(self, _state, value):
        action = value("history_action")
        if action not in ("enable", "disable"):
            raise ValueError("Choose whether to record lifetime mouse totals.")
        with self.lock:
            if self.load_error:
                raise ValueError(self.error)
            enabled = action == "enable"
            if enabled == self.enabled:
                return
            self.sample()
            self.previous = self.counts()
            self.enabled = enabled
            try:
                self.save()
            except OSError:
                self.enabled = not enabled
                self.error = "Could not save the lifetime log."
                raise

    def checkpoint(self, *, force=False):
        with self.lock:
            self.sample()
            if self.dirty and (force or time.monotonic() - self.last_save >= SAVE_SECONDS):
                try:
                    self.save()
                except OSError:
                    self.error = "Could not save the lifetime log."

    def run(self, stop):
        while not stop.wait(SAMPLE_SECONDS):
            self.checkpoint()

    def status(self):
        with self.lock:
            self.sample()
            return {"enabled": self.enabled, "totals": self.totals.copy(), "error": self.error,
                    "days": {day: row.copy() for day, row in sorted(self.days.items())}}
