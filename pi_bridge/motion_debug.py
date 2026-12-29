"""Capture receiver and desktop mouse reports for a short diagnostic window."""

from collections import deque
from dataclasses import dataclass
from heapq import nlargest
from math import ceil
import threading
import time

from .live_graph import LiveGraph
from .timing import MotionTiming

CAPTURE_SECONDS = 10
CAPTURE_LENGTHS = (10, 30, 60)
MAX_DELAY_SECONDS = 3600
MAX_REPORTS = 16000
MAX_VENDOR_REPORTS = 4096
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
    def __init__(self, start, settings, *, duration, rolling):
        self.start = start
        self.duration = duration
        self.rolling = rolling
        self.end = float("inf") if rolling else start + duration
        scale = duration // CAPTURE_SECONDS
        self.reports = deque(maxlen=MAX_REPORTS * scale)
        self.graph = LiveGraph(duration)
        self.report_count = self.vendor_count = 0
        self.controls = deque(maxlen=64)
        self.vendor = deque(maxlen=MAX_VENDOR_REPORTS * scale)
        self.queue_waits = deque(maxlen=self.reports.maxlen)
        self.lost = self.lost_vendor = 0
        self.last_lost = self.last_vendor_lost = float("-inf")
        self.helpers = [name for name, enabled in (("pull-down", settings.pull_down), ("cursor wiggle", settings.wiggle))
                        if settings.armed and enabled]

    def freeze(self):
        if self.rolling:
            self.start = max(self.start, self.end - self.duration)
            while self.reports and self.reports[0].submitted_at < self.start:
                self.reports.popleft()
            self.vendor = [row for row in self.vendor if row[0] >= self.start]
            self.controls = [row for row in self.controls if row[0] >= self.start]
            self.queue_waits = [stamp for stamp in self.queue_waits if stamp >= self.start]
            if self.last_lost < self.start:
                self.lost = 0
            if self.last_vendor_lost < self.start:
                self.lost_vendor = 0


def effective_settings(state):
    stored = state.settings
    source, override = getattr(state, "pull_override", (None, None))
    return override if source is stored else stored


class MotionDebug:
    def __init__(self, layout):
        self.layout = layout
        self.active = None
        self.completed = None
        self.processing = False
        self.capture_id = 0
        self.result = None
        self.lock = threading.Lock()

    def start(self, state, value):
        action = value("capture_action", "timed") if value is not None else "timed"
        if action == "stop":
            self.stop()
            return
        duration = int(value("capture_seconds", str(CAPTURE_SECONDS))) if value is not None else CAPTURE_SECONDS
        delay = int(value("capture_delay", "0")) if value is not None else 0
        if action not in ("timed", "rolling") or duration not in CAPTURE_LENGTHS or not 0 <= delay <= MAX_DELAY_SECONDS:
            raise ValueError("Choose a capture length and a delay from 0 to 3,600 seconds.")
        now = time.monotonic()
        with self.lock:
            if self.processing or (self.active is not None and now < self.active.end):
                raise ValueError("The motion capture is already running.")
            settings = effective_settings(state)
            self.active = Capture(now + delay, settings, duration=duration, rolling=action == "rolling")
            self.capture_id += 1
            self.completed = None
            self.result = None

    def stop(self):
        now = time.monotonic()
        with self.lock:
            capture = self.active
            if capture is None:
                return
            if now <= capture.start:
                self.active = None
            else:
                capture.end = min(capture.end, now)

    def record(self, receiver, desktop, received_at, submitted_at, completed_at, report_protocol):
        capture = self.active
        if capture is None or not capture.start <= submitted_at < capture.end:
            return
        with self.lock:
            if capture is self.active and submitted_at < capture.end:
                if len(capture.reports) == capture.reports.maxlen:
                    capture.last_lost = capture.reports[0].submitted_at
                    capture.lost += not capture.rolling or capture.last_lost >= submitted_at - capture.duration
                capture.report_count += 1
                capture.reports.append(Report(receiver, desktop, received_at, submitted_at, completed_at, report_protocol))

    def queue_wait(self, received_at):
        with self.lock:
            capture = self.active
            if capture is not None and capture.start <= received_at < capture.end:
                capture.queue_waits.append(received_at)

    def control(self, description, now, *, receiver, desktop):
        with self.lock:
            capture = self.active
            if capture is not None and capture.start <= now < capture.end:
                if description:
                    capture.controls.append((now, description))
                if len(capture.vendor) == capture.vendor.maxlen:
                    capture.last_vendor_lost = capture.vendor[0][0]
                    capture.lost_vendor += not capture.rolling or capture.last_vendor_lost >= now - capture.duration
                capture.vendor_count += 1
                capture.vendor.append((now, receiver, desktop))

    def live(self, vendor_buttons, cursor=""):
        capture = self.active
        return capture.graph.read(self, capture, vendor_buttons, cursor) if capture else None

    def status(self):
        with self.lock:
            capture = self.active
            if capture is None:
                return {"remaining": 0, "processing": self.processing, "result": self.result}
            now = time.monotonic()
            if now < capture.start:
                return {"remaining": 0, "starts_in": ceil(capture.start - now), "result": None}
            if capture.end == float("inf"):
                return {"remaining": 0, "rolling": capture.duration, "result": None}
            remaining = capture.end - now
            if remaining > 0:
                return {"remaining": ceil(remaining), "result": None}
            self.active = None
            self.processing = True
        if len(capture.reports) > MAX_REPORTS:
            threading.Thread(target=self.finish, args=(capture,), daemon=True, name="mouse-capture-summary").start()
            return {"remaining": 0, "processing": True, "result": None}
        self.finish(capture)
        return {"remaining": 0, "result": self.result}

    def finish(self, capture):
        try:
            capture.freeze()
            result = {**summarize(self.layout, capture), "id": self.capture_id,
                      "duration": round(capture.end - capture.start, 2)}
        except Exception:
            with self.lock:
                self.processing = False
            raise
        with self.lock:
            self.result = result
            self.completed = capture
            self.processing = False

    @staticmethod
    def elapsed_us(capture, timestamp):
        return round((timestamp - capture.start) * 1_000_000)

    def timeline(self, vendor_buttons):
        """Decode a frozen capture only when the dashboard requests its graphs."""
        with self.lock:
            capture, capture_id = self.completed, self.capture_id
        if capture is None:
            return None

        axis_names = ("x", "y", "wheel", "pan")
        axes = tuple(self.layout.axes.get(name) for name in axis_names)
        buttons, mouse_bits = timeline_buttons(self.layout.buttons)
        vendor_buttons, vendor_bits = timeline_buttons(vendor_buttons)

        def decode(packet):
            if packet is None or not self.layout.matches(packet):
                return None
            bits = int.from_bytes(packet, "little")
            return (*(axis.read(bits) if axis is not None else None for axis in axes), mouse_bits(bits))

        reports = []
        for report in capture.reports:
            raw = sent = None
            if report.report_protocol:
                sent = decode(report.desktop)
                raw = sent if report.receiver == report.desktop else decode(report.receiver)
            reports.append((self.elapsed_us(capture, report.received_at) if report.received_at is not None else None,
                            self.elapsed_us(capture, report.submitted_at), self.elapsed_us(capture, report.completed_at),
                            raw, sent))
        return {"id": capture_id, "duration_us": max(1, self.elapsed_us(capture, capture.end)),
                "report_columns": ("receiver_us", "submit_us", "complete_us", "receiver", "desktop"),
                "input_columns": (*axis_names, "buttons"), "buttons": buttons,
                "vendor_columns": ("read_us", "receiver_buttons", "desktop_buttons"),
                "vendor_buttons": vendor_buttons,
                "reports": reports, "vendor": [(self.elapsed_us(capture, at), vendor_bits(raw), vendor_bits(sent))
                                              for at, raw, sent in capture.vendor], "trimmed": capture.lost,
                "vendor_trimmed": capture.lost_vendor}


def timeline_buttons(buttons):
    # Normalize report positions to small masks that JavaScript can read exactly.
    masks = {name: 1 << index for index, name in enumerate(buttons)}
    if masks == buttons:
        mask = sum(masks.values())
        return masks, lambda bits: bits & mask
    pairs = tuple((raw, masks[name]) for name, raw in buttons.items())
    return masks, lambda bits: sum(mask for raw, mask in pairs if bits & raw)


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
             f"Queue-full waits · {len(capture.queue_waits)}"]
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
            "controls": [(round(at - capture.start, 3), text) for at, text in capture.controls]}
