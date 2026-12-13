"""Opt-in decoder for the captured G502 X RGB and C547 receiver profile."""

import errno
import os

from .bridge import INPUT_BUTTONS, LOGITECH_BUTTONS
from .logitech_capture import vendor_hidraw_nodes

# This feature index and slot were observed on the user's G502 X receiver.
# Other mice can use the same receiver VID/PID with different report layouts.
HEADER = bytes.fromhex("11 01 0c 00")
BUTTON_BITS = tuple(1 << INPUT_BUTTONS.index(name) for name in LOGITECH_BUTTONS)
BUTTON_LOCATIONS = ((6, 0x10), (4, 0x04), (4, 0x02), (4, 0x01))


def decode_buttons(report):
    if len(report) != 20 or not report.startswith(HEADER):
        return None
    return sum(bit for bit, (offset, mask) in zip(BUTTON_BITS, BUTTON_LOCATIONS) if report[offset] & mask)


class LogitechControls:
    def __init__(self, event_name):
        paths = vendor_hidraw_nodes(event_name)
        if len(paths) != 1:
            raise ValueError("Expected one vendor HID node for the selected C547 receiver.")
        self.fd = os.open(paths[0], os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.buttons = 0

    def read(self):
        for _ in range(16):
            try:
                report = os.read(self.fd, 64)
            except BlockingIOError:
                return
            if not report:
                raise OSError(errno.ENODEV, "Logitech receiver disconnected")
            buttons = decode_buttons(report)
            if buttons is not None and buttons != self.buttons:
                previous, self.buttons = self.buttons, buttons
                yield previous, buttons

    def close(self):
        os.close(self.fd)
