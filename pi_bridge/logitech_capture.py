"""Observe unsolicited HID++ notifications from a selected Logitech receiver."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import selectors
import sys
import time

from .receiver_info import attribute, usb_input_path

RECEIVER_ID = ("046d", "c547")
REPORT_LENGTHS = {0x10: 7, 0x11: 20}


def vendor_hidraw_nodes(event_name, sys_input=Path("/sys/class/input"),
                        sys_hidraw=Path("/sys/class/hidraw"), dev=Path("/dev")):
    _, receiver = usb_input_path(event_name, sys_input)
    if receiver is None:
        raise ValueError("The selected mouse event device is unavailable or is not USB.")
    if tuple(attribute(receiver / attr).lower() for attr in ("idVendor", "idProduct")) != RECEIVER_ID:
        raise ValueError("Select the mouse input on the Logitech 046d:c547 receiver.")

    vendor_interfaces = {
        interface for interface in receiver.glob("*:*")
        if tuple(attribute(interface / attr) for attr in (
            "bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol",
        )) == ("03", "00", "00")
    }
    paths = []
    for node in sorted(sys_hidraw.glob("hidraw*")):
        try:
            device = (node / "device").resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if vendor_interfaces.intersection(device.parents):
            paths.append(dev / node.name)
    return paths


def is_notification(report):
    # HID++ 2.0 device notifications use a zero software ID. Ignore replies,
    # HID keyboard/mouse input and receiver-level traffic.
    return (
        bool(report)
        and len(report) == REPORT_LENGTHS.get(report[0])
        and 1 <= report[1] <= 6
        and 0 < report[2] < 0x40
        and not report[3] & 0x0F
    )


def observe(paths, seconds):
    start = time.monotonic()
    deadline = start + seconds
    seen = {}
    count = 0
    with ExitStack() as stack, selectors.DefaultSelector() as selector:
        for path in paths:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            selector.register(fd, selectors.EVENT_READ, path.name)
        print(f"Listening for {seconds:g} seconds on " + ", ".join(path.name for path in paths) + ".", flush=True)
        print("Press and release the controls one at a time, leaving a pause between them.", flush=True)
        while (remaining := deadline - time.monotonic()) > 0:
            for key, _ in selector.select(remaining):
                try:
                    report = os.read(key.fd, max(REPORT_LENGTHS.values()) + 1)
                except BlockingIOError:
                    continue
                if not report:
                    raise OSError("Receiver disconnected. Reconnect it and restart capture.")
                if not is_notification(report):
                    continue
                stream = (key.data, report[1], report[2], report[3])
                if seen.get(stream) != report:
                    seen[stream] = report
                    count += 1
                    print(f"{time.monotonic() - start:6.2f}s {key.data} {report.hex(' ')}", flush=True)
    print(f"{count} changed device notifications captured.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/hwac-pi/settings.json")
    parser.add_argument("--seconds", type=float, default=45)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 120:
        parser.error("Use a capture duration between 1 and 120 seconds.")
    try:
        receiver = json.loads(args.config.read_text()).get("receiver")
        if not receiver:
            raise ValueError("Select the Logitech receiver in the bridge settings first.")
        paths = vendor_hidraw_nodes(Path(receiver).resolve().name)
        if not paths:
            raise ValueError("Linux has not exposed a vendor HID raw device for this receiver.")
        observe(paths, args.seconds)
    except PermissionError as error:
        print(f"Capture permission denied for {error.filename}. Use the guide's sudo command if needed.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"Capture unavailable: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
