"""Hold-to-repeat mappings for the native G502 X receiver relay."""

from collections import deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
import json
from math import cos, radians, sin
import os
from pathlib import Path
from random import Random
import secrets
import threading
import time

from .bridge import BUTTONS, LOGITECH_BUTTONS, WHEEL_DIRECTIONS
from .dashboard_auth import DashboardPassword
from .logitech_controls import BUTTON_BITS, BUTTON_LOCATIONS, decode_buttons
from .motion_debug import MotionDebug
from .mouse_history import MouseHistory
from .service import State, serve

TRIGGERS = {name.removeprefix("LOGITECH_"): (bit, position, mask)
            for name, bit, (position, mask) in zip(LOGITECH_BUTTONS, BUTTON_BITS, BUTTON_LOCATIONS)}
CLICK_MODES = {"repeat": "Repeat while held", "tap": "Once per press", "hold": "Hold until release"}
PULL_PAUSE_INPUT = {"mapping": "Follow existing mapping", "pass": "Pass through", "block": "Block"}
TAP_ACTIONS = {f"Click {button}": button for button in BUTTONS}
WIGGLE_STEP = 0.004


@dataclass(frozen=True)
class RepeatSettings:
    enabled: bool = True
    trigger: str = "G8"
    output: str = "Left"
    cps: float = 13.0
    variation: float = 10.0
    hold_min: int = 35
    hold_max: int = 50
    suppress: bool = True
    sequence: str = ""
    armed: bool = True
    mode: str = "repeat"
    button_map: dict[str, str] = field(default_factory=dict)
    wheel_map: dict[str, str] = field(default_factory=dict)
    pull_down: bool = False
    pull_with_repeat: bool = False
    pull_speed: int = 30
    pull_variation: float = 15.0
    pull_angle: float = 3.0
    pull_pause_button: str = ""
    pull_pause_input: str = "mapping"
    pull_toggle_button: str = ""
    pull_toggle_count: int = 3
    pull_toggle_ms: int = 600
    wiggle: bool = False
    profile: str = "Default"
    profiles: dict[str, dict] = field(default_factory=dict)
    motion_presets: dict[str, dict] = field(default_factory=dict)

    @property
    def pull_pause_override(self):
        if self.pull_down and self.pull_pause_input != "mapping":
            return self.pull_pause_button
        return ""

    def snapshot(self):
        values = asdict(self)
        del values["profile"], values["profiles"], values["motion_presets"]
        return values

    def steps(self):
        lines = self.sequence.strip().splitlines()
        if len(lines) > 32:
            raise ValueError("A mouse sequence can contain up to 32 steps.")
        steps = []
        for line in lines:
            if not line.strip():
                continue
            name, hold, gap = line.split()
            hold, gap = int(hold), int(gap)
            if name not in BUTTONS or not 1 <= hold <= 1000 or not 4 <= gap <= 10000:
                raise ValueError("Each step needs a mouse button, a hold of 1–1,000 ms, and a gap of 4–10,000 ms.")
            steps.append((name, hold, gap))
        return steps

    def validate(self):
        if self.trigger not in (*TRIGGERS, *BUTTONS) or self.output not in BUTTONS or self.mode not in CLICK_MODES:
            raise ValueError("Select a supported trigger and mouse button.")
        if not 1 <= self.cps <= 50 or not 0 <= self.variation <= 50:
            raise ValueError("Use 1–50 clicks per second and 0–50% variation.")
        if not 1 <= self.hold_min <= self.hold_max <= 1000:
            raise ValueError("Enter an ordered hold range from 1 to 1,000 ms.")
        steps = self.steps()
        if steps and self.mode == "hold":
            raise ValueError("A mouse sequence needs repeat or once-per-press mode.")
        gap = 12 if self.wiggle else 4
        if not steps and self.mode == "repeat" and self.hold_max + gap > 1000 / (self.cps * (1 + self.variation / 100)):
            raise ValueError(f"Lower the rate or hold time to leave at least {gap} ms between clicks.")
        if not isinstance(self.button_map, dict) or any(
            key not in (*BUTTONS, *TRIGGERS) or action not in (*BUTTONS, *TAP_ACTIONS, "Ignore")
            for key, action in self.button_map.items()
        ):
            raise ValueError("Select valid button mappings.")
        if not isinstance(self.wheel_map, dict) or any(
            direction not in WHEEL_DIRECTIONS or action not in (*WHEEL_DIRECTIONS, "Ignore")
            for direction, action in self.wheel_map.items()
        ):
            raise ValueError("Select valid wheel mappings.")
        if not 1 <= self.pull_speed <= 1000 or not 0 <= self.pull_variation <= 50 or not 0 <= self.pull_angle <= 15:
            raise ValueError("Pull-down needs 1–1,000 counts/s, 0–50% speed variation, and 0–15° angle variation.")
        if (self.pull_pause_button not in ("", *BUTTONS, *TRIGGERS)
                or self.pull_pause_input not in tuple(PULL_PAUSE_INPUT)):
            raise ValueError("Select a supported pull-down pause button and input action.")
        if (self.pull_toggle_button not in ("", *BUTTONS, *TRIGGERS)
                or type(self.pull_toggle_count) is not int or not 2 <= self.pull_toggle_count <= 8
                or type(self.pull_toggle_ms) is not int or not 100 <= self.pull_toggle_ms <= 5000):
            raise ValueError("Select a toggle button, 2–8 presses and a 100–5,000 ms window.")
        if (not valid_profile_name(self.profile) or not isinstance(self.profiles, dict)
                or len({self.profile, *self.profiles}) > 12):
            raise ValueError("Use up to 12 profiles with names of 1–40 printable characters.")
        for name, settings in self.profiles.items():
            if (not valid_profile_name(name) or not isinstance(settings, dict)
                    or {"profile", "profiles", "motion_presets"} & settings.keys()):
                raise ValueError("Invalid saved profile.")
            RepeatSettings(**settings).validate()
        if not isinstance(self.motion_presets, dict) or len(self.motion_presets) > 12:
            raise ValueError("Use up to 12 pull-down presets.")
        for name, settings in self.motion_presets.items():
            if (not valid_profile_name(name) or not isinstance(settings, dict)
                    or settings.keys() != {"pull_speed", "pull_variation", "pull_angle"}):
                raise ValueError("Invalid pull-down preset.")
            RepeatSettings(**settings).validate()
        return self


def valid_profile_name(name):
    return isinstance(name, str) and name == name.strip() and 1 <= len(name) <= 40 and name.isprintable()


class PullDown:
    def __init__(self, rng):
        self.rng = rng
        self.last = None
        self.x = self.y = 0.0
        self.speed = self.angle = 0.0
        self.target_speed = self.target_angle = self.target_at = 0.0
        self.wait_for_release = False

    def sample(self, now, settings, active, *, paused=False):
        if not active:
            self.wait_for_release = False
        if not active or not settings.armed or not settings.pull_down or self.wait_for_release or paused:
            self.last = None
            self.x = self.y = 0.0
            return {}
        if self.last is None:
            self.last = now
            self.speed, self.angle, self.target_at = settings.pull_speed, 0.0, now
            return {}
        elapsed = min(now - self.last, 0.008)
        self.last = now
        if now >= self.target_at:
            spread = settings.pull_variation / 100
            self.target_speed = settings.pull_speed * self.rng.uniform(1 - spread, 1 + spread)
            self.target_angle = radians(self.rng.uniform(-settings.pull_angle, settings.pull_angle))
            self.target_at = now + 0.12
        portion = elapsed / 0.12
        self.speed += (self.target_speed - self.speed) * portion
        self.angle += (self.target_angle - self.angle) * portion
        self.x += self.speed * sin(self.angle) * elapsed
        self.y += self.speed * cos(self.angle) * elapsed
        x, y = int(self.x), int(self.y)
        self.x -= x
        self.y -= y
        return {"x": x, "y": y} if x or y else {}


class NativeRepeat:
    def __init__(self, layout, state, rng):
        self.layout = layout
        self.state = state
        self.rng = rng
        self.vendor_buttons = 0
        self.report_protocol = True
        self.physical = None
        self.raw_buttons = 0
        self.output_buttons = 0
        self.synthetic = 0
        self.next_press = 0
        self.release_at = 0
        self.release_gap = 0.004
        self.configured = self.settings = state.settings
        self.toggle_times = deque(maxlen=8)
        self.vendor_presses = deque(maxlen=8)
        self.steps = self.settings.steps()
        self.step_index = 0
        self.wait_for_release = False
        self.trigger_held = self.running = False
        self.pull = PullDown(rng)
        self.pull.wait_for_release = True
        self.remap_sources = 0
        self.remap_taps = {}
        self.wiggle_phase = 0
        self.wiggle_delta = 0

    def button_held(self, name):
        if name in TRIGGERS:
            return bool(self.vendor_buttons & TRIGGERS[name][0])
        return bool(self.raw_buttons & self.layout.buttons.get(name, 0))

    def record_control(self, description, pressed=""):
        self.state.last_control = description
        if pressed:
            self.state.last_pressed = pressed
        history = getattr(self.state, "input_history", None)
        if history is not None:
            history.append(description)

    def vendor_report(self, report):
        buttons = decode_buttons(report)
        if buttons is None:
            return report
        description = ""
        changes = self.vendor_buttons ^ buttons
        if changes:
            description = ", ".join(
                f"{name} {'down' if buttons & bit else 'up'}"
                for name, (bit, _, _) in TRIGGERS.items() if changes & bit
            )
            self.record_control(description, next((name for name, (bit, _, _) in TRIGGERS.items()
                                                   if changes & buttons & bit), ""))
        self.vendor_buttons = buttons
        forwarded = buttons
        settings = self.state.settings
        if settings.pull_toggle_button and self.report_protocol and settings.armed:
            trigger = TRIGGERS.get(settings.pull_toggle_button)
            if trigger and changes & buttons & trigger[0]:
                self.vendor_presses.append((settings, time.monotonic()))
        if self.report_protocol and settings.armed and buttons:
            effective = self.settings if settings is self.configured else settings
            override = effective.pull_pause_override
            for name, (bit, position, mask) in TRIGGERS.items():
                if not buttons & bit:
                    continue
                if name == override:
                    suppress = settings.pull_pause_input == "block"
                else:
                    suppress = name in settings.button_map or (settings.enabled and settings.suppress
                                                               and settings.trigger == name)
                if suppress:
                    forwarded &= ~bit
                    report = report[:position] + bytes([report[position] & ~mask]) + report[position + 1:]
        debug = getattr(self.state, "motion_debug", None)
        if debug is not None and debug.active is not None:
            debug.control(description, time.monotonic(), receiver=buttons, desktop=forwarded)
        return report

    def toggle_press(self, now):
        # Only the mouse writer changes the runtime setting. No disk I/O or
        # configuration lock on either USB thread.
        settings = self.settings
        while self.toggle_times and now - self.toggle_times[0] > settings.pull_toggle_ms / 1000:
            self.toggle_times.popleft()
        self.toggle_times.append(now)
        if len(self.toggle_times) == settings.pull_toggle_count:
            self.toggle_times.clear()
            self.settings = replace(settings, pull_down=not settings.pull_down)
            self.state.pull_override = (self.configured, self.settings)
            self.pull.wait_for_release = True
            self.record_control("Pull-down enabled" if self.settings.pull_down else "Pull-down disabled")

    def advance(self, now, down=0):
        configured = self.state.settings
        changed = configured is not self.configured
        previous = self.settings
        if changed:
            self.toggle_times.clear()
            self.configured = self.settings = configured
            self.state.pull_override = (None, None)
        if configured.armed and configured.pull_toggle_button:
            if down & self.layout.buttons.get(configured.pull_toggle_button, 0):
                self.toggle_press(now)
            while self.vendor_presses:
                source, stamp = self.vendor_presses.popleft()
                if source is configured:
                    self.toggle_press(stamp)
        settings = self.settings
        held = self.button_held(settings.trigger)
        pressed, self.trigger_held = held and not self.trigger_held, held
        self.wiggle_delta = 0
        if changed and settings != previous:
            self.steps = settings.steps()
            self.wait_for_release = held
            self.pull.wait_for_release = True
            self.running = False
            self.remap_sources = self.raw_buttons | self.vendor_buttons
            self.remap_taps.clear()
            self.wiggle_phase = 0
        if not held:
            self.wait_for_release = False
        if pressed and not self.running:
            self.running = True
            self.step_index = 0
            self.next_press = 0
        if (not settings.armed or not settings.enabled or self.wait_for_release or not self.running
                or (not held and settings.mode != "tap")):
            self.synthetic = 0
            self.next_press = 0
            self.step_index = 0
            self.running = False
            if self.wiggle_phase == 1:
                self.wiggle_delta = -1
            self.wiggle_phase = 0
        elif settings.mode == "hold":
            self.synthetic = self.layout.buttons[settings.output]
        elif self.synthetic and now >= self.release_at:
            self.synthetic = 0
            self.next_press = max(self.next_press, now + self.release_gap)
            if settings.mode == "tap" and (not self.steps or self.step_index == len(self.steps)):
                self.running = False
        elif not self.synthetic and now >= self.next_press:
            if settings.wiggle and not self.output_buttons and self.wiggle_phase < 2:
                self.wiggle_delta = 1 if self.wiggle_phase == 0 else -1
                self.wiggle_phase += 1
                self.next_press = now + WIGGLE_STEP
                return
            if self.wiggle_phase == 1:
                self.wiggle_delta = -1
            self.wiggle_phase = 0
            if self.steps:
                button, hold, gap = self.steps[self.step_index]
                self.step_index += 1
                if settings.mode == "repeat":
                    self.step_index %= len(self.steps)
                self.release_gap = gap / 1000
                self.next_press = now
            else:
                button = settings.output
                hold = self.rng.uniform(settings.hold_min, settings.hold_max)
                variation = settings.variation / 100
                rate = self.rng.uniform(settings.cps * (1 - variation), settings.cps * (1 + variation))
                self.release_gap = 0.004
                self.next_press = now + 1 / rate - (2 * WIGGLE_STEP if settings.wiggle else 0)
            self.synthetic = self.layout.buttons[button]
            self.release_at = now + hold / 1000

    def mapped_buttons(self, settings, now):
        current = self.raw_buttons
        sources = current | self.vendor_buttons
        newly_pressed = sources & ~self.remap_sources
        self.remap_sources = sources
        if not settings.armed:
            return current
        override = settings.pull_pause_override
        suppress = settings.trigger if settings.enabled and settings.suppress else None
        if suppress != override and suppress in self.layout.buttons:
            current &= ~self.layout.buttons[suppress]
        if override and settings.pull_pause_input == "block":
            current &= ~self.layout.buttons.get(override, 0)
        changes = extra = 0
        if settings.button_map:
            for name, action in settings.button_map.items():
                if name == suppress or name == override:
                    continue
                if name in self.layout.buttons:
                    bit = self.layout.buttons[name]
                    held = current & bit
                    changes |= bit
                else:
                    bit = TRIGGERS[name][0]
                    held = self.vendor_buttons & bit
                if action in TAP_ACTIONS:
                    until = self.remap_taps.get(name, 0.0)
                    if now >= until and newly_pressed & bit:
                        until = now + self.rng.uniform(settings.hold_min, settings.hold_max) / 1000
                        self.remap_taps[name] = until
                    if now < until:
                        extra |= self.layout.buttons[TAP_ACTIONS[action]]
                elif held and action != "Ignore":
                    extra |= self.layout.buttons[action]
        return current & ~changes | extra | self.synthetic

    def mapped_axes(self, settings, bits, live, now):
        chord = self.layout.buttons.get("Left", 0) | self.layout.buttons.get("Right", 0)
        chord_active = self.raw_buttons & chord == chord
        repeat_active = settings.pull_with_repeat and settings.mode == "repeat" and self.running
        paused = bool(settings.pull_pause_button) and self.button_held(settings.pull_pause_button)
        motion = self.pull.sample(now, settings, chord_active or repeat_active, paused=paused)
        if self.wiggle_delta:
            motion["x"] = motion.get("x", 0) + self.wiggle_delta
        if not live:
            return motion
        for name in motion:
            motion[name] += self.layout.axes[name].read(bits)
        if settings.armed and settings.wheel_map:
            for name, positive, negative in (("wheel", "Up", "Down"), ("pan", "Right", "Left")):
                if name not in self.layout.axes:
                    continue
                value = self.layout.axes[name].read(bits)
                motion.setdefault(name, 0)
                if value:
                    direction = positive if value > 0 else negative
                    target = settings.wheel_map.get(direction, direction)
                    if target != "Ignore":
                        axis = "wheel" if target in ("Up", "Down") else "pan"
                        amount = abs(value) if target in ("Up", "Right") else -abs(value)
                        motion[axis] = motion.get(axis, 0) + amount
        return motion

    def mouse_reports(self, packet, now):
        """Return the physical packet and an optional generated stationary packet."""
        if not self.report_protocol:
            self.toggle_times.clear()
            self.vendor_presses.clear()
            self.physical = None
            self.raw_buttons = self.output_buttons = 0
            self.synthetic = self.next_press = 0
            self.step_index = 0
            self.wait_for_release = True
            self.trigger_held = self.running = False
            self.pull.last = None
            self.pull.wait_for_release = True
            self.remap_taps.clear()
            self.remap_sources = self.vendor_buttons
            self.wiggle_phase = 0
            return packet, None

        live = packet is not None and self.layout.matches(packet)
        bits = 0
        if live:
            if self.physical is None:
                self.state.status = "Receiver and desktop connected."
            self.physical = packet
            bits = int.from_bytes(packet, "little")
            current = bits & self.layout.button_mask
            changes = self.raw_buttons ^ current
            if changes:
                description = ", ".join(
                    f"{name} {'down' if current & bit else 'up'}"
                    for name, bit in self.layout.buttons.items() if changes & bit
                )
                self.record_control(description, next((name for name, bit in self.layout.buttons.items()
                                                       if changes & current & bit), ""))
            for axis, positive, negative in (("wheel", "Up", "Down"), ("pan", "Right", "Left")):
                field = self.layout.axes.get(axis)
                if field and (field.mask << field.position) & bits:
                    scroll = field.read(bits)
                    self.record_control(f"Scroll {positive if scroll > 0 else negative} · {abs(scroll)}")
            self.raw_buttons = current
        if self.physical is None:
            return packet, None

        self.advance(now, changes & current if live else 0)
        buttons = self.mapped_buttons(self.settings, now)
        axes = self.mapped_axes(self.settings, bits, live, now)
        previous, self.output_buttons = self.output_buttons, buttons
        if live:
            if buttons != self.raw_buttons or axes:
                packet = self.layout.overlay(packet, buttons, clear=self.layout.button_mask, axes=axes)
            return packet, None
        if axes or buttons != previous:
            return packet, self.layout.overlay(self.physical, buttons, stationary=True,
                                               clear=self.layout.button_mask, axes=axes)
        return packet, None


def wheel_choices(layout):
    return tuple(direction for axis, directions in (("wheel", ("Up", "Down")), ("pan", ("Right", "Left")))
                 if axis in layout.axes for direction in directions)


def validate_layout(settings, layout):
    settings.validate()
    outputs = layout.buttons
    if settings.trigger not in TRIGGERS and settings.trigger not in outputs:
        raise ValueError("The receiver does not expose that trigger button.")
    if settings.pull_pause_button and settings.pull_pause_button not in (*outputs, *TRIGGERS):
        raise ValueError("The receiver does not expose that pull-down pause button.")
    if settings.pull_toggle_button and settings.pull_toggle_button not in (*outputs, *TRIGGERS):
        raise ValueError("The receiver does not expose that pull-down toggle button.")
    targets = [settings.output, *(button for button, _, _ in settings.steps()),
               *(TAP_ACTIONS.get(action, action) for action in settings.button_map.values())]
    if any(button != "Ignore" and button not in outputs for button in targets):
        raise ValueError("The receiver does not expose one of the selected output buttons.")
    if any(name not in outputs and name not in TRIGGERS for name in settings.button_map):
        raise ValueError("The receiver does not expose one of the remapped buttons.")
    directions = wheel_choices(layout)
    if any(source not in directions or target not in (*directions, "Ignore")
           for source, target in settings.wheel_map.items()):
        raise ValueError("The receiver does not expose one of the selected scroll directions.")
    if (settings.pull_down or settings.pull_toggle_button) and "Right" not in outputs:
        raise ValueError("Pull-down requires physical left and right buttons.")
    return settings


def form_settings(value, layout):
    return RepeatSettings(
        enabled=value("enabled") == "1", trigger=value("trigger"), output=value("output"),
        cps=float(value("cps")), variation=float(value("variation")), hold_min=int(value("hold_min")),
        hold_max=int(value("hold_max")), suppress=value("suppress") == "1", sequence=value("sequence"),
        armed=value("armed") == "1", mode=value("mode", "repeat"),
        button_map={name: action for name in (*layout.buttons, *TRIGGERS) if (action := value("button_" + name))},
        wheel_map={name: action for name in wheel_choices(layout) if (action := value("wheel_" + name))},
        pull_down=value("pull_down") == "1", pull_with_repeat=value("pull_with_repeat") == "1",
        pull_speed=int(value("pull_speed", "30")),
        pull_variation=float(value("pull_variation", "15")), pull_angle=float(value("pull_angle", "3")),
        pull_pause_button=value("pull_pause_button", ""), pull_pause_input=value("pull_pause_input", "mapping"),
        pull_toggle_button=value("pull_toggle_button", ""), pull_toggle_count=int(value("pull_toggle_count", "3")),
        pull_toggle_ms=int(value("pull_toggle_ms", "600")),
        wiggle=value("wiggle") == "1",
    )


def update_repeat_settings(state, value, layout):
    with state.lock:
        current = state.settings
        operation = value("operation", "apply")
        profiles = {**current.profiles, current.profile: current.snapshot()}
        selected = value("selected_profile")
        if operation == "pause":
            settings = replace(current, armed=False)
        elif operation == "load":
            if selected not in profiles:
                raise ValueError("Choose a saved profile.")
            settings = replace(RepeatSettings(**profiles[selected]), profile=selected, profiles=profiles,
                               motion_presets=current.motion_presets, armed=False)
        elif operation == "delete":
            if selected not in profiles or selected == current.profile:
                raise ValueError("Choose an inactive profile to delete.")
            del profiles[selected]
            settings = replace(current, profiles=profiles)
        elif operation == "import":
            try:
                settings = replace(RepeatSettings(**json.loads(value("backup"))), armed=False)
                validate_layout(settings, layout)
            except (TypeError, ValueError) as error:
                raise ValueError("This file is not a valid HWAC mouse settings backup for this receiver.") from error
        elif operation == "save_motion":
            preset = {key: field_type(value(key)) for key, field_type in (
                ("pull_speed", int), ("pull_variation", float), ("pull_angle", float),
            )}
            name = value("motion_name").strip()
            settings = replace(current, **preset, motion_presets={**current.motion_presets, name: preset})
        elif operation in ("load_motion", "delete_motion"):
            name = value("motion_selected")
            if name not in current.motion_presets:
                raise ValueError("Choose a saved pull-down preset.")
            if operation == "load_motion":
                settings = replace(current, **current.motion_presets[name])
            else:
                settings = replace(current, motion_presets={key: preset for key, preset in current.motion_presets.items()
                                                            if key != name})
        elif operation in ("apply", "save"):
            settings = form_settings(value, layout)
            name = value("profile_name").strip() if operation == "save" else current.profile
            profiles[name] = settings.snapshot()
            settings = replace(settings, profile=name, profiles=profiles, motion_presets=current.motion_presets)
        else:
            raise ValueError("Unknown settings operation.")
        state.save(validate_layout(settings, layout))


def lan_password(filename):
    try:
        fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        password = filename.read_text().strip()
    else:
        password = secrets.token_urlsafe(18)
        with os.fdopen(fd, "w") as handle:
            handle.write(password + "\n")
    if not password:
        raise ValueError(f"The web password file is empty: {filename}")
    return password


@contextmanager
def repeat_settings(filename, port, layout, *, listen="127.0.0.1", menu=None, require_password=False):
    from .native_web import render_page, status_payload

    state = State(filename, RepeatSettings)
    state.status = "Waiting for the first mouse report from the receiver."
    state.last_pressed = ""
    state.queue_waits = 0
    state.input_history = deque(maxlen=24)
    state.motion_debug = MotionDebug(layout)
    history = MouseHistory(filename.with_suffix(".history.json"), state)
    assets_dir = Path(__file__).with_name("web")
    assets = {f"/assets/{name}": (kind, (assets_dir / name).read_bytes()) for name, kind in (
        ("native.css", "text/css; charset=utf-8"), ("native.js", "text/javascript; charset=utf-8"),
        ("motion_graphs.js", "text/javascript; charset=utf-8"),
    )}
    password_file = filename.with_name("web-password")
    password = None
    if require_password or listen != "127.0.0.1":
        password = DashboardPassword(password_file, lan_password(password_file))
    validate_layout(state.settings, layout)
    vendor_bits = {name: bit for name, (bit, _, _) in TRIGGERS.items()}
    queries = {"/api/motion-live": lambda params: state.motion_debug.live(vendor_bits, params.get("cursor", [""])[0])}
    routes = {"/api/status": lambda: status_payload(state), "/api/settings": lambda: asdict(state.settings),
              "/api/motion-timeline": lambda: state.motion_debug.timeline(vendor_bits),
              "/api/mouse-history": history.status}
    extra_options = {}
    if menu is not None:
        menu.native_ready = True
        menu.password_link = password is not None
        assets.update(menu.assets())
        routes.update(menu.routes(state))
        extra_options = menu.web_options()

    def render(state, csrf, notice):
        return render_page(state, layout, csrf, notice, mouse_menu=menu is not None,
                           release_panel=menu.release_panel(csrf) if menu is not None else "",
                           password_link=password is not None)

    extra_options.setdefault("pages", {})["/diagnostics/motion"] = (render, state.motion_debug.start)
    extra_options["pages"]["/diagnostics/history"] = (render, history.configure)
    with serve(state, port, listen=listen, password=password, assets=assets, max_form_bytes=196608,
               render=render,
               update=lambda state, value: update_repeat_settings(state, value, layout),
               json_routes=routes, query_routes=queries, **extra_options) as server:
        state.dashboard_port = server.server_port
        web = threading.Thread(target=server.serve_forever, daemon=True)
        history_stop = threading.Event()
        logger = threading.Thread(target=history.run, args=(history_stop,), daemon=True, name="mouse-history")
        web.start()
        logger.start()
        if password is None:
            print(f"Native settings via SSH forwarding to 127.0.0.1:{server.server_port}.", flush=True)
        else:
            print(f"Native settings on port {server.server_port}. User hwac. Password file {password_file}.", flush=True)
        try:
            yield NativeRepeat(layout, state, Random())
        finally:
            server.shutdown()
            web.join()
            history_stop.set()
            logger.join()
            history.checkpoint(force=True)
