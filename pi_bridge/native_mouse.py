"""Find the physical mouse's report and change only its button bits."""

from dataclasses import dataclass
from functools import cached_property

from .bridge import BUTTONS

MOUSE = 0x00010002
AXIS_USAGES = {0x00010030: "x", 0x00010031: "y", 0x00010038: "wheel", 0x000C0238: "pan"}
BUTTON_PAGE = 0x0009
LIGHTSPEED_AUXILIARY = 0xFF0000F1


@dataclass(frozen=True)
class MouseAxis:
    position: int
    width: int
    minimum: int
    maximum: int

    @cached_property
    def mask(self):
        return (1 << self.width) - 1

    def read(self, bits):
        value = bits >> self.position & self.mask
        if self.minimum < 0 and value & (1 << (self.width - 1)):
            value -= 1 << self.width
        return value

    def write(self, bits, value):
        value = max(self.minimum, min(self.maximum, value))
        return bits & ~(self.mask << self.position) | (value & self.mask) << self.position


@dataclass(frozen=True)
class MouseReport:
    report_id: int
    length: int
    relative_bits: int
    buttons: dict[str, int]
    axes: dict[str, MouseAxis]

    @cached_property
    def button_mask(self):
        return sum(self.buttons.values())

    def matches(self, packet):
        return len(packet) == self.length and (not self.report_id or packet[0] == self.report_id)

    def overlay(self, packet, button, *, stationary=False, clear=0, axes=None):
        bits = int.from_bytes(packet, "little")
        if stationary:
            bits &= ~self.relative_bits
        bits = bits & ~clear | button
        if axes:
            for name, value in axes.items():
                bits = self.axes[name].write(bits, value)
        return bits.to_bytes(self.length, "little")


def mouse_report(descriptor, packet_size):
    """Read HID short items and locate a single relative mouse input report."""
    globals_ = {}
    stack = []
    collections = []
    usages = []
    first_usage = None
    lengths = {}
    relative_bits = {}
    axes = {}
    buttons = {}
    shared = set()
    offset = 0
    while offset < len(descriptor):
        prefix = descriptor[offset]
        offset += 1
        size = (0, 1, 2, 4)[prefix & 3]
        if prefix == 0xFE or offset + size > len(descriptor):
            raise ValueError("Unsupported item in the receiver's mouse HID descriptor.")
        value = int.from_bytes(descriptor[offset:offset + size], "little")
        offset += size
        tag = prefix & 0xFC
        kind = prefix & 0x0C

        if kind == 0x04:  # Global items.
            if tag == 0xA4:  # Push.
                stack.append(globals_.copy())
            elif tag == 0xB4:  # Pop.
                if not stack:
                    raise ValueError("Unbalanced HID global items.")
                globals_ = stack.pop()
            else:
                if tag == 0x84 and not 1 <= value <= 255:
                    raise ValueError("Invalid HID report ID.")
                if tag == 0x14 or (tag == 0x24 and globals_.get(0x14, 0) < 0):
                    value = int.from_bytes(descriptor[offset - size:offset], "little", signed=True)
                globals_[tag] = value
            continue
        if kind == 0x08:  # Local usage assignments.
            usage = value if size == 4 else globals_.get(0x04, 0) << 16 | value
            if tag == 0x08:
                usages.append(usage)
            elif tag == 0x18:
                first_usage = usage
            elif tag == 0x28:
                if first_usage is None or not first_usage <= usage <= first_usage + 65535:
                    raise ValueError("Invalid HID usage range.")
                # A report cannot address more bits than its endpoint has.
                usages.extend(range(first_usage, min(usage + 1, first_usage + packet_size * 8)))
                first_usage = None
            elif tag == 0xA8:  # Alternative usage sets.
                raise ValueError("Alternative HID usage sets are unsupported for native mappings.")
            continue
        if kind != 0:
            continue

        if tag == 0xA0:  # Collection.
            collections.append(collections[-1] if collections else value == 1 and usages == [MOUSE])
        elif tag == 0xC0:
            if not collections:
                raise ValueError("Unbalanced HID collections.")
            collections.pop()
        elif tag == 0x80:  # Input. Output and Feature have separate bit offsets.
            report_id = globals_.get(0x84, 0)
            position = lengths.get(report_id, 8 if report_id else 0)
            width, count = globals_.get(0x74, 0), globals_.get(0x94, 0)
            end = position + width * count
            if not width or not count or end > packet_size * 8:
                raise ValueError("A mouse HID input report does not fit its interrupt endpoint.")
            lengths[report_id] = end
            if not value & 1:  # Constant fields only affect the length.
                if not collections or not collections[-1]:
                    shared.add(report_id)
                elif not value & 2:
                    # LIGHTSPEED 1.3 adds an absolute vendor array to the mouse
                    # application. Stationary reports retain its latest bytes.
                    if not (len(collections) == 1 and value == 0 and usages == [LIGHTSPEED_AUXILIARY]
                            and width == 8 and count == 5 and globals_.get(0x14) == 0
                            and globals_.get(0x24) == 255):
                        shared.add(report_id)
                elif value & 4:
                    relative_bits[report_id] = relative_bits.get(report_id, 0) | ((1 << end) - (1 << position))
                    assigned = axes.setdefault(report_id, {})
                    minimum, maximum = globals_.get(0x14, 0), globals_.get(0x24, 0)
                    for i, usage in enumerate(usages[:count]):
                        if usage in AXIS_USAGES and minimum < 0 < maximum:
                            assigned[AXIS_USAGES[usage]] = MouseAxis(position + i * width, width, minimum, maximum)
                elif width == 1 and globals_.get(0x14) == 0 and globals_.get(0x24) == 1:
                    assigned = buttons.setdefault(report_id, {})
                    for i, usage in enumerate(usages[:count]):
                        number = usage & 0xFFFF
                        if usage >> 16 == BUTTON_PAGE and 1 <= number <= len(BUTTONS):
                            name = BUTTONS[number - 1]
                            if name in assigned:
                                raise ValueError("A mouse button has multiple HID bit positions.")
                            assigned[name] = 1 << (position + i * width)
        usages.clear()
        first_usage = None

    candidates = [report_id for report_id, assigned in buttons.items()
                  if "Left" in assigned and {"x", "y"} <= axes.get(report_id, {}).keys() and report_id not in shared]
    if collections or stack or len(candidates) != 1 or (0 in lengths and len(lengths) != 1):
        raise ValueError("Could not identify one supported relative mouse report in the receiver's HID descriptor.")
    report_id = candidates[0]
    return MouseReport(report_id, (lengths[report_id] + 7) // 8, relative_bits[report_id], buttons[report_id],
                       axes[report_id])
