"""Run the native dashboard against an in-memory C547. No device I/O."""

import argparse
from contextlib import contextmanager
import math
from pathlib import Path
import tempfile
import threading
import time

from pi_bridge.native_mouse import mouse_report
from pi_bridge.native_repeat import repeat_settings
from pi_bridge.test_native_repeat import C547_DESCRIPTOR, vendor_buttons
from pi_bridge.timing import MotionTiming


def feed(repeat, stop):
    state = repeat.state
    layout = repeat.layout
    timing = state.native_timing = MotionTiming()
    counts = state.report_counts = [0, 0]
    blank = bytes(layout.length)
    tick = 0
    while not stop.wait(.004):
        now = time.monotonic()
        timing.received(now, now, False)
        phase = tick % 1500
        if phase in (250, 300, 350):
            repeat.vendor_report(vendor_buttons(1))
        elif phase in (260, 310, 360):
            repeat.vendor_report(vendor_buttons())
        buttons = 3 if 650 <= phase < 840 else 4 if tick % 100 < 10 else 0
        packet = layout.overlay(blank, buttons, axes={
            "x": round(18 * math.sin(tick / 36)), "y": round(9 * math.cos(tick / 24)),
            "wheel": int(tick % 200 == 0), "pan": -int(tick % 350 == 0)})
        sent, _ = repeat.mouse_reports(packet, now)
        state.status = "WSL simulation · synthetic C547 input · no USB output"
        counts[0] += 1
        counts[1] += 1
        queue = .00012 + .00001 * (tick % 13)
        write = .0012 if tick % 777 == 0 else .00015
        timing.submit_delays.append(queue)
        timing.gadget_delays.append(write)
        state.motion_debug.record(packet, sent, now - queue - write, now - write, now, True)
        tick += 1


@contextmanager
def simulate(port=0, *, auth=False):
    with tempfile.TemporaryDirectory(prefix="piusbdebug-sim-") as folder:
        config = Path(folder) / "settings.native-repeat.json"
        with repeat_settings(config, port, mouse_report(C547_DESCRIPTOR, 16), require_password=auth) as repeat:
            stop = threading.Event()
            worker = threading.Thread(target=feed, args=(repeat, stop), daemon=True)
            worker.start()
            try:
                yield f"http://127.0.0.1:{repeat.state.dashboard_port}", config
            finally:
                stop.set()
                worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8876)
    parser.add_argument("--auth", action="store_true", help="Exercise the network login policy on loopback")
    args = parser.parse_args()
    with simulate(args.port, auth=args.auth) as (url, _):
        print(f"Temporary simulation at {url}/#diagnostics — Ctrl+C to stop", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
