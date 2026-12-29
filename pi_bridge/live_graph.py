"""Shared, demand-driven summaries. Only HTTP readers take the graph lock."""

from bisect import bisect_right
from itertools import islice
import secrets
import threading
import time


class LiveGraph:
    def __init__(self, duration):
        self.token = secrets.token_hex(12)
        self.lock = threading.Lock()
        self.width = {10: 50000, 30: 100000, 60: 150000}[duration]
        self.capacity = duration * 1000000 // self.width
        self.reports = self.vendor = self.revision = 0
        self.bins = {}
        self.previous = {}

    def read(self, debug, capture, vendor_buttons, cursor):
        with self.lock:
            # Copy only new references under the writer lock. Decode outside it.
            with debug.lock:
                now = time.monotonic()
                if debug.active is not capture or not capture.start <= now < capture.end:
                    return None
                start = capture.start
                reports = list(islice(reversed(capture.reports), capture.report_count - self.reports))
                vendor = list(islice(reversed(capture.vendor), capture.vendor_count - self.vendor))
                counts = capture.report_count, capture.vendor_count
                trimmed = capture.lost, capture.lost_vendor
            # At an exact boundary the last completed bin still belongs to
            # this window. Do not drop it in favor of an empty trailing bin.
            elapsed = round((now - start) * 1000000)
            last = max(0, elapsed - 1) // self.width
            first = max(0, last - self.capacity + 1)
            # After an idle interval only the last known button state before
            # the visible window is useful. Keep the latest valid packet for
            # each side, even when a generated report followed a physical one.
            cutoff = start + first * self.width / 1000000
            if reports and reports[-1].completed_at < cutoff:
                end = bisect_right(reports, -cutoff, key=lambda r: -r.completed_at)
                for index in range(end, len(reports)):
                    previous = reports[index]
                    if (previous.report_protocol and previous.receiver is not None
                            and debug.layout.matches(previous.receiver) and debug.layout.matches(previous.desktop)):
                        del reports[index + 1:]
                        break
            self.revision += 1
            for index in tuple(self.bins):
                if index < first:
                    del self.bins[index]

            def bucket(at):
                index = min(last, max(0, int((at - start) * 1000000) // self.width))
                if index < first:
                    return None
                if index not in self.bins:
                    self.bins[index] = [0, {}]
                row = self.bins[index]
                if row[0] != self.revision:
                    # A previous response may still be serializing on another thread.
                    row[1] = {key: pair.copy() for key, pair in row[1].items()}
                    row[0] = self.revision
                return row[1]

            def presses(row, kind, side, bits, mapping):
                key = kind, side
                changed = bits & ~self.previous.get(key, 0)
                self.previous[key] = bits
                if row is not None and changed:
                    for name, mask in mapping.items():
                        if changed & mask:
                            add(row, kind + name, side, 1)

            layout = debug.layout
            axes = [(name, axis) for name, axis in layout.axes.items() if name in ("x", "y", "wheel", "pan")]
            for n, report in enumerate(reversed(reports)):
                if n and n % 512 == 0:
                    # Give the USB threads a scheduling opportunity during backfill.
                    time.sleep(0)

                submit = report.submitted_at
                read = report.received_at
                row = bucket(submit)
                if row is not None:
                    if read is not None:
                        peak(row, "timing", 0, round((submit - read) * 1000, 3))
                    peak(row, "timing", 1, round((report.completed_at - submit) * 1000, 3))
                raw = bucket(read) if read is not None else None
                sent = bucket(report.completed_at)
                if raw is not None:
                    add(raw, "reports", 0, 1)
                if sent is not None:
                    add(sent, "reports", 1, 1)
                if not report.report_protocol:
                    continue
                # Most physical packets pass through unchanged. Decode them once.
                if (raw is not None and sent is not None and report.receiver == report.desktop
                        and layout.matches(report.desktop)):
                    bits = int.from_bytes(report.desktop, "little")
                    held = bits & layout.button_mask
                    presses(raw, "button:", 0, held, layout.buttons)
                    presses(sent, "button:", 1, held, layout.buttons)
                    for name, axis in axes:
                        value = axis.read(bits)
                        record = peak if name in ("x", "y") else add
                        record(raw, name, 0, value)
                        record(sent, name, 1, value)
                    continue
                for side, row, packet in ((0, raw, report.receiver), (1, sent, report.desktop)):
                    if packet is not None and layout.matches(packet):
                        bits = int.from_bytes(packet, "little")
                        presses(row, "button:", side, bits & layout.button_mask, layout.buttons)
                        if row is not None:
                            for name, axis in axes:
                                record = peak if name in ("x", "y") else add
                                record(row, name, side, axis.read(bits))
            for at, raw, sent in reversed(vendor):
                row = bucket(at)
                presses(row, "vendor:", 0, raw, vendor_buttons)
                presses(row, "vendor:", 1, sent, vendor_buttons)
            self.reports, self.vendor = counts
            token, _, number = cursor.partition(".")
            since = int(number) if token == self.token and number.isascii() and number.isdigit() and len(number) < 20 else 0
            if since > self.revision - 1:
                since = 0
            # Each changed bin replaces its previous value, including partial bins.
            return {"cursor": f"{self.token}.{self.revision}", "reset": not since,
                    "width": self.width, "first": first, "last": last,
                    "buttons": list(layout.buttons), "vendor": list(vendor_buttons), "trimmed": trimmed,
                    "bins": {i: row for i, (rev, row) in self.bins.items() if rev > since}}


def add(row, key, side, value):
    if key not in row:
        row[key] = [0, 0]
    row[key][side] += value


def peak(row, key, side, value):
    if key not in row:
        row[key] = [None, None]
    old = row[key][side]
    if old is None or abs(value) > abs(old):
        row[key][side] = value
