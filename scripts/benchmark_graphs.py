"""Accelerated WSL simulation. Measures CPU for graph generation and compact JSON only."""

import json
import resource
import subprocess
import sys
from time import process_time_ns, sleep
from types import SimpleNamespace
from unittest.mock import patch

from pi_bridge.motion_debug import MotionDebug
from pi_bridge.native_mouse import mouse_report
from pi_bridge.native_repeat import RepeatSettings, TRIGGERS
from pi_bridge.test_native_repeat import C547_DESCRIPTOR


def benchmark(seconds, duration=None, clients=2):
    layout = mouse_report(C547_DESCRIPTOR, 16)
    debug = MotionDebug(layout)
    vendor = {name: bit for name, (bit, _, _) in TRIGGERS.items()}
    packets = [layout.overlay(bytes(layout.length), int(i % 90 < 22), axes={
        "x": i % 27 - 13, "y": i % 19 - 9, "wheel": int(i % 137 == 0)}) for i in range(1000)]
    desktop = [layout.overlay(packet, 0, axes={"y": 11}) if i % 20 == 0 else packet
               for i, packet in enumerate(packets)]
    now = 0
    clock = SimpleNamespace(monotonic=lambda: now, sleep=sleep)
    cursors = [""] * clients
    cpu = [0.0] * clients
    size = capture_cpu = 0
    total = duration or 3 * seconds
    samples = total - seconds
    if samples <= 0 or clients < 1:
        raise ValueError("Use a run longer than the window and at least one client.")
    baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    with patch("pi_bridge.motion_debug.time", clock), patch("pi_bridge.live_graph.time", clock):
        debug.start(SimpleNamespace(settings=RepeatSettings()),
                    {"capture_action": "rolling", "capture_seconds": seconds}.get)
        for second in range(total):
            before = process_time_ns()
            for i, packet in enumerate(packets):
                stamp = second + i / 1000
                raw = memoryview(packet).tobytes()
                sent = raw if desktop[i] is packet else memoryview(desktop[i]).tobytes()
                debug.record(raw, sent, stamp, stamp + .0001, stamp + .0003, True)
                if i % 250 == 0:
                    debug.control("", stamp, receiver=vendor["G8"] if i % 500 else 0, desktop=0)
            capture_cpu += (process_time_ns() - before) / 1e6
            now = second + 1
            if now < seconds:
                continue
            for client in range(clients):
                before = process_time_ns()
                page = debug.live(vendor, cursors[client])
                encoded = json.dumps(page, separators=(",", ":")).encode()
                elapsed = (process_time_ns() - before) / 1e6
                cursors[client] = page["cursor"]
                assert len(page["bins"]) <= debug.active.graph.capacity
                if now == seconds:
                    if client == 0:
                        cold = elapsed, len(encoded)
                else:
                    cpu[client] += elapsed
                    if client == 0:
                        size += len(encoded)
                    assert len(page["bins"]) <= 22
            assert len(debug.active.reports) <= seconds * 1600
            if duration and now % 600 == 0:
                print(f"{now}s, {clients} clients, {len(debug.active.reports)} raw, "
                      f"{len(debug.active.graph.bins)} bins, peak RSS "
                      f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.1f} MiB, {sys.getallocatedblocks()} allocated blocks", flush=True)
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(f"{seconds}s cold {cold[0]:.2f} ms / {cold[1]} B, steady mean {cpu[0] / samples:.2f} ms "
              f"/ {size / samples:.0f} B, other clients combined {sum(cpu[1:]) / samples:.2f} ms, "
              f"capture loop {capture_cpu / total:.2f} ms/s, peak RSS {peak / 1024:.1f} MiB (+{(peak - baseline) / 1024:.1f})")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for window in (10, 30, 60):
            subprocess.run([sys.executable, "-m", "scripts.benchmark_graphs", str(window)], check=True)
    else:
        benchmark(*map(int, sys.argv[1:]))
