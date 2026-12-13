"""Mouse state and timing shared by the Pi service and host-side tests."""

from collections import deque
from dataclasses import dataclass, field
import struct

BUTTONS = ("Left", "Right", "Middle", "Side", "Extra", "Forward", "Back", "Task")
INPUT_BUTTONS = tuple("BTN_" + name.upper() for name in BUTTONS) + (
    tuple(f"BTN_{i}" for i in range(10)) + tuple(f"BTN_TRIGGER_HAPPY{i}" for i in range(1, 41))
)
LOGITECH_BUTTONS = ("LOGITECH_G6", "LOGITECH_G7", "LOGITECH_G8", "LOGITECH_G9")
INPUT_BUTTONS += LOGITECH_BUTTONS
WHEEL_DIRECTIONS = ("Up", "Down", "Right", "Left")
SCROLL_ACTIONS = tuple(f"Scroll {direction}" for direction in WHEEL_DIRECTIONS)
LEFT, RIGHT = 1, 2
REPORT_SIZE = 5
MAX_REPORTS = 8
# Keep at most two reports' worth of movement between button transitions.
MAX_PENDING_DELTA = 2 * 127


@dataclass(frozen=True)
class PendingReport:
    data: bytes
    motion_read_at: float | None = None


@dataclass(frozen=True)
class Settings:
    receiver: str = ""
    repeat: bool = False
    trigger: int = 3
    output: int = 0
    suppress_trigger: bool = False
    hold_min: int = 40
    hold_max: int = 60
    interval_min: int = 110
    interval_max: int = 160
    pull_down: bool = False
    pull_speed: int = 30
    logitech_g502: bool = False
    button_map: dict[str, str] = field(default_factory=dict)
    wheel_map: dict[str, str] = field(default_factory=dict)

    def validate(self):
        if not (0 <= self.trigger < len(INPUT_BUTTONS) and 0 <= self.output < len(BUTTONS)):
            raise ValueError("Select valid trigger and output buttons.")
        target = self.button_map.get(INPUT_BUTTONS[self.trigger]) if isinstance(self.button_map, dict) else None
        if self.repeat and not self.suppress_trigger and (
            target == BUTTONS[self.output] or (target is None and self.trigger == self.output)
        ):
            raise ValueError("Enable trigger suppression to repeat the same button you hold.")
        if not 1 <= self.hold_min <= self.hold_max <= 1000:
            raise ValueError("Enter an ordered hold range from 1 to 1000 ms.")
        if not self.hold_max + 1 <= self.interval_min <= self.interval_max <= 10000:
            raise ValueError("The repeat interval needs 1 ms of release time after the longest hold.")
        if not 1 <= self.pull_speed <= 1000:
            raise ValueError("Pull-down speed must be 1–1000 counts per second.")
        if not isinstance(self.button_map, dict) or any(
            key not in INPUT_BUTTONS or value not in (*BUTTONS, *SCROLL_ACTIONS, "Ignore")
            for key, value in self.button_map.items()
        ):
            raise ValueError("Select valid mouse button mappings.")
        if not isinstance(self.wheel_map, dict) or any(
            key not in WHEEL_DIRECTIONS or value not in (*WHEEL_DIRECTIONS, "Ignore")
            for key, value in self.wheel_map.items()
        ):
            raise ValueError("Select valid wheel mappings.")
        return self


def pressed_buttons(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def add_wheel(axes, direction, steps):
    if direction in ("Up", "Down"):
        axes[2] += steps if direction == "Up" else -steps
    elif direction in ("Right", "Left"):
        axes[3] += steps if direction == "Right" else -steps


def motion_reports(buttons, axes):
    remaining = list(axes)
    while any(remaining):
        step = [max(-127, min(127, value)) for value in remaining]
        yield struct.pack("<Bbbbb", buttons, *step)
        remaining = [value - sent for value, sent in zip(remaining, step)]


class MouseBridge:
    """Input state is owned by the event loop, even when the web server is active."""

    def __init__(self, settings, random):
        self.settings = settings
        self.random = random
        self.reports = deque()
        self.physical = self.generated = 0
        self.last_buttons = None
        self.repeat_active = self.pull_active = False
        self.pull_fraction = 0.0
        self.last_tick = 0.0
        self.release_at = self.next_press = 0.0
        self.dropped = 0
        self.clipped = 0

    def connect_output(self):
        self.reports.clear()
        self.stop_automation()
        self.last_buttons = None
        self.emit()

    def configure(self, settings):
        self.settings = settings
        self.resync(self.physical)

    def resync(self, buttons):
        self.physical = buttons
        self.connect_output()

    def stop_automation(self):
        self.generated = 0
        self.repeat_active = self.pull_active = False
        self.pull_fraction = 0.0

    def button_mask(self):
        buttons = self.physical
        if self.settings.repeat and self.settings.suppress_trigger:
            buttons &= ~(1 << self.settings.trigger)
        if not self.settings.button_map:
            return (buttons & 0xFF) | self.generated
        output = self.generated
        for i in pressed_buttons(buttons):
            target = self.settings.button_map.get(INPUT_BUTTONS[i])
            if target is None and i < len(BUTTONS):
                output |= 1 << i
            elif target in BUTTONS:
                output |= 1 << BUTTONS.index(target)
        return output

    def mapped_axes(self, axes, newly_pressed):
        if not self.settings.button_map and not self.settings.wheel_map:
            return axes
        x, y, vertical, horizontal = axes
        output = [x, y, 0, 0]
        if vertical:
            direction = "Up" if vertical > 0 else "Down"
            add_wheel(output, self.settings.wheel_map.get(direction, direction), abs(vertical))
        if horizontal:
            direction = "Right" if horizontal > 0 else "Left"
            add_wheel(output, self.settings.wheel_map.get(direction, direction), abs(horizontal))
        if self.settings.repeat and self.settings.suppress_trigger:
            newly_pressed &= ~(1 << self.settings.trigger)
        for i in pressed_buttons(newly_pressed):
            target = self.settings.button_map.get(INPUT_BUTTONS[i])
            if target in SCROLL_ACTIONS:
                add_wheel(output, target.removeprefix("Scroll "), 1)
        return output

    def emit(self, axes=(0, 0, 0, 0), motion_read_at=None):
        buttons = self.button_mask()
        changed = buttons != self.last_buttons
        self.last_buttons = buttons
        if not any(axes):
            if changed:
                self.enqueue(struct.pack("<Bbbbb", buttons, 0, 0, 0, 0))
            return

        # The receiver can produce several samples while the desktop is waiting
        # to poll USB. Combine them within one button state, preserving edges.
        totals = list(axes)
        while self.reports and self.reports[-1].data[0] == buttons:
            previous = self.reports[-1]
            _, x, y, wheel, pan = struct.unpack("<Bbbbb", previous.data)
            if totals[2] * wheel < 0 or totals[3] * pan < 0:
                break  # Wheel steps in opposite directions are separate actions.
            self.reports.pop()
            totals = [new + old for new, old in zip(totals, (x, y, wheel, pan))]
            # Entries come out newest first. Keep the earliest physical sample
            # represented in the combined report.
            if previous.motion_read_at is not None:
                motion_read_at = previous.motion_read_at
        bounded = [max(-MAX_PENDING_DELTA, min(MAX_PENDING_DELTA, value)) for value in totals]
        if totals != bounded:
            self.clipped += 1
        if not any(bounded):
            # Opposite movement can cancel, but the pending button state still matters.
            self.enqueue(struct.pack("<Bbbbb", buttons, 0, 0, 0, 0))
            return
        for report in motion_reports(buttons, bounded):
            if not self.enqueue(report, motion_read_at):
                return

    def enqueue(self, report, motion_read_at=None):
        if len(self.reports) < MAX_REPORTS:
            self.reports.append(PendingReport(report, motion_read_at))
            return True
        self.dropped += 1
        self.reports.clear()
        self.stop_automation()
        self.last_buttons = self.button_mask()
        self.reports.append(PendingReport(struct.pack("<Bbbbb", self.last_buttons, 0, 0, 0, 0)))
        return False

    def frame(self, buttons, axes, now, online):
        previous, self.physical = self.physical, buttons
        trigger = 1 << self.settings.trigger
        if not buttons & trigger:
            self.repeat_active = False
            self.generated = 0
        elif online and self.settings.repeat and not previous & trigger:
            self.repeat_active = True
            self.press(now)
        chord = LEFT | RIGHT
        if buttons & chord != chord:
            self.pull_active = False
            self.pull_fraction = 0.0
        elif online and self.settings.pull_down and previous & chord != chord:
            self.pull_active = True
            self.last_tick = now
        self.emit(self.mapped_axes(axes, buttons & ~previous), now if axes[0] or axes[1] else None)

    def press(self, now):
        s = self.settings
        hold = self.random.randint(s.hold_min, s.hold_max)
        interval = self.random.randint(s.interval_min, s.interval_max)
        self.generated = 1 << s.output
        self.release_at = now + hold / 1000
        self.next_press = now + interval / 1000

    def tick(self, now):
        if self.generated and now >= self.release_at:
            self.generated = 0
            self.next_press = max(self.next_press, now + 0.001)
            self.emit()
        elif self.repeat_active and not self.generated and now >= self.next_press:
            self.press(now)
            self.emit()
        if self.pull_active:
            elapsed = min(now - self.last_tick, 0.008)
            self.last_tick = now
            self.pull_fraction += elapsed * self.settings.pull_speed
            distance = int(self.pull_fraction)
            self.pull_fraction -= distance
            self.emit((0, distance, 0, 0))

    def next_timeout(self, now):
        deadline = self.release_at if self.generated else self.next_press
        wait = max(0.0, deadline - now) if self.repeat_active else 0.25
        return min(wait, 0.004) if self.pull_active else min(wait, 0.25)
