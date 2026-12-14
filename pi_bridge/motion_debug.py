"""Capture receiver and desktop motion reports for a short diagnostic window."""

from collections import deque
from dataclasses import dataclass
from heapq import nlargest
from math import ceil
import threading
import time

from .timing import MotionTiming

CAPTURE_SECONDS = 10
MAX_REPORTS = 16000
IDLE_GAP = 0.100


@dataclass(frozen=True, slots=True)
class Report:
    receiver: bytes | None
    desktop: bytes
    received_at: float | None
    submitted_at: float
    completed_at: float
    report_protocol: bool


class Capture:
    def __init__(self, now, settings):
        self.start, self.end = now, now + CAPTURE_SECONDS
        self.reports = deque(maxlen=MAX_REPORTS)
        self.controls = deque(maxlen=64)
        self.lost = self.queue_waits = 0
        self.helpers = [name for name, enabled in (("pull-down", settings.pull_down), ("cursor wiggle", settings.wiggle))
                        if settings.armed and enabled]


class MotionDebug:
    def __init__(self, layout):
        self.layout = layout
        self.active = None
        self.result = None
        self.lock = threading.Lock()

    def start(self, state, _value):
        now = time.monotonic()
        with self.lock:
            if self.active is not None and now < self.active.end:
                raise ValueError("The motion capture is already running.")
            self.active = Capture(now, state.settings)
            self.result = None

    def record(self, receiver, desktop, received_at, submitted_at, completed_at, report_protocol):
        with self.lock:
            capture = self.active
            if capture is not None and capture.start <= submitted_at < capture.end:
                capture.lost += len(capture.reports) == MAX_REPORTS
                capture.reports.append(Report(receiver, desktop, received_at, submitted_at, completed_at, report_protocol))

    def queue_wait(self, received_at):
        with self.lock:
            capture = self.active
            if capture is not None and capture.start <= received_at < capture.end:
                capture.queue_waits += 1

    def control(self, description, now):
        with self.lock:
            capture = self.active
            if capture is not None and capture.start <= now < capture.end:
                capture.controls.append((round(now - capture.start, 3), description))

    def status(self):
        with self.lock:
            capture = self.active
            if capture is None:
                return {"remaining": 0, "result": self.result}
            remaining = capture.end - time.monotonic()
            if remaining > 0:
                return {"remaining": ceil(remaining), "result": None}
            self.active = None
        result = summarize(self.layout, capture)
        with self.lock:
            if self.active is None and self.result is None:
                self.result = result
        return {"remaining": 0, "result": result}


class MotionSamples:
    def __init__(self):
        self.last = None
        self.gaps = []
        self.long_gaps = 0
        self.longest_gap = 0.0
        self.packets = 0
        self.x = self.y = self.abs_x = self.abs_y = 0

    def record(self, delta, now):
        x, y = delta
        if not (x or y):
            return
        if self.last is not None:
            gap = now - self.last
            if 0 < gap <= IDLE_GAP:
                self.gaps.append(gap)
            elif gap > IDLE_GAP:
                self.long_gaps += 1
                self.longest_gap = max(self.longest_gap, gap)
        self.last = now
        self.packets += 1
        self.x += x
        self.y += y
        self.abs_x += abs(x)
        self.abs_y += abs(y)

    def describe(self, label):
        return (f"{label} · {self.packets} motion reports · signed X/Y {self.x}/{self.y} · "
                f"absolute X/Y {self.abs_x}/{self.abs_y} HID counts")


def summarize(layout, capture):
    def axes(packet):
        if not layout.matches(packet):
            return None
        bits = int.from_bytes(packet, "little")
        return layout.axes["x"].read(bits), layout.axes["y"].read(bits)

    receiver, desktop = MotionSamples(), MotionSamples()
    changed = generated = unknown = compared = 0
    queue_delays, writes, peaks = [], [], []
    for report in capture.reports:
        queue_ms = None
        if report.received_at is not None:
            delay = report.submitted_at - report.received_at
            queue_delays.append(delay)
            queue_ms = round(delay * 1000, 2)
        writes.append(report.completed_at - report.submitted_at)
        if not report.report_protocol:
            unknown += 1
            continue
        sent = axes(report.desktop)
        raw = (sent if report.receiver == report.desktop else axes(report.receiver)) if report.receiver is not None else None
        if sent is None or (report.receiver is not None and raw is None):
            unknown += 1
            continue
        if raw is not None:
            compared += 1
            changed += raw != sent
            receiver.record(raw, report.received_at)
        elif any(sent):
            generated += 1
        desktop.record(sent, report.completed_at)
        size = max(sum(map(abs, raw or (0, 0))), sum(map(abs, sent)))
        if size:
            peaks.append((size, round(report.submitted_at - capture.start, 3), raw, sent, queue_ms))

    lines = [receiver.describe("Receiver"), desktop.describe("Desktop USB"),
             f"Physical reports with changed X/Y · {changed} of {compared}",
             f"Generated reports with movement · {generated}",
             f"Queue-full waits · {capture.queue_waits}"]
    if unknown or capture.lost:
        lines.append(f"Unclassified reports · {unknown} · older samples trimmed · {capture.lost}")
    lines.extend(MotionTiming.describe(label, values) for label, values in (
        ("Receiver motion gap", receiver.gaps), ("Desktop motion gap", desktop.gaps),
        ("Receiver read to desktop submit", queue_delays), ("Desktop write duration", writes),
    ))
    lines.append(f"Motion gaps over 100 ms, including pauses · receiver {receiver.long_gaps} "
                 f"(max {receiver.longest_gap * 1000:.2f} ms), desktop {desktop.long_gaps} "
                 f"(max {desktop.longest_gap * 1000:.2f} ms)")
    lines.append("Movement helpers enabled at start · " + (", ".join(capture.helpers) or "none"))
    return {"lines": lines, "peaks": [peak[1:] for peak in nlargest(8, peaks, key=lambda row: row[0])],
            "controls": list(capture.controls)}
