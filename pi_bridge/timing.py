"""Bounded timing samples for the Pi's physical mouse input path."""

from collections import deque
from math import ceil


class MotionTiming:
    def __init__(self):
        self.intervals = deque(maxlen=512)
        self.read_delays = deque(maxlen=512)
        self.submit_delays = deque(maxlen=512)
        self.gadget_delays = deque(maxlen=512)
        self.last_event = None

    def received(self, timestamp, now, monotonic_clock):
        if self.last_event is not None:
            gap = timestamp - self.last_event
            # Long idle gaps do not describe polling while the mouse moves.
            if 0 < gap < 0.250:
                self.intervals.append(gap)
        self.last_event = timestamp
        if monotonic_clock and timestamp <= now:
            self.read_delays.append(now - timestamp)

    @staticmethod
    def describe(label, samples):
        if not samples:
            return f"{label}: waiting for samples"
        values = sorted(samples)
        p50 = values[ceil(len(values) * 0.50) - 1]
        p95 = values[ceil(len(values) * 0.95) - 1]
        return f"{label}: {p50 * 1000:.2f} / {p95 * 1000:.2f} / {values[-1] * 1000:.2f} ms ({len(values)} samples)"

    def summary(self):
        return (
            self.describe("Receiver event interval", self.intervals),
            self.describe("Linux event to bridge read", self.read_delays),
            self.describe("Bridge read to HID submit", self.submit_delays),
            self.describe("HID submit to writable again", self.gadget_delays),
        )
