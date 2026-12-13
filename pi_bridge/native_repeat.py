"""Hold-to-repeat mappings for the native G502 X receiver relay."""

from contextlib import contextmanager
from dataclasses import dataclass
from html import escape
from random import Random
import threading

from .bridge import BUTTONS, LOGITECH_BUTTONS
from .logitech_controls import BUTTON_BITS, BUTTON_LOCATIONS, decode_buttons
from .service import State, serve

TRIGGERS = {name.removeprefix("LOGITECH_"): (bit, position, mask)
            for name, bit, (position, mask) in zip(LOGITECH_BUTTONS, BUTTON_BITS, BUTTON_LOCATIONS)}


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
        if self.trigger not in TRIGGERS or self.output not in BUTTONS:
            raise ValueError("Select a supported trigger and mouse button.")
        if not 1 <= self.cps <= 50 or not 0 <= self.variation <= 50:
            raise ValueError("Use 1–50 clicks per second and 0–50% variation.")
        if not 1 <= self.hold_min <= self.hold_max <= 1000:
            raise ValueError("Enter an ordered hold range from 1 to 1,000 ms.")
        if not self.steps() and self.hold_max + 4 > 1000 / (self.cps * (1 + self.variation / 100)):
            raise ValueError("Lower the rate or hold time to leave at least 4 ms between clicks.")
        return self


class NativeRepeat:
    def __init__(self, layout, state, rng):
        self.layout = layout
        self.state = state
        self.rng = rng
        self.vendor_buttons = 0
        self.report_protocol = True
        self.physical = None
        self.synthetic = 0
        self.next_press = 0
        self.release_at = 0
        self.release_gap = 0.004
        self.settings = state.settings
        self.steps = self.settings.steps()
        self.step_index = 0
        self.wait_for_release = False

    def vendor_report(self, report):
        buttons = decode_buttons(report)
        if buttons is None:
            return report
        changes = self.vendor_buttons ^ buttons
        if changes:
            self.state.last_control = ", ".join(
                f"{name} {'down' if buttons & bit else 'up'}"
                for name, (bit, _, _) in TRIGGERS.items() if changes & bit
            )
        self.vendor_buttons = buttons
        settings = self.state.settings
        bit, position, mask = TRIGGERS[settings.trigger]
        if self.report_protocol and settings.enabled and settings.suppress and buttons & bit:
            return report[:position] + bytes([report[position] & ~mask]) + report[position + 1:]
        return report

    def advance(self, now):
        settings = self.state.settings
        bit, _, _ = TRIGGERS[settings.trigger]
        held = bool(self.vendor_buttons & bit)
        if settings is not self.settings and settings != self.settings:
            self.settings = settings
            self.steps = settings.steps()
            self.wait_for_release = held
        if not held:
            self.wait_for_release = False
        if not settings.enabled or not held or self.wait_for_release:
            self.synthetic = 0
            self.next_press = 0
            self.step_index = 0
        elif self.synthetic and now >= self.release_at:
            self.synthetic = 0
            self.next_press = max(self.next_press, now + self.release_gap)
        elif not self.synthetic and now >= self.next_press:
            if self.steps:
                button, hold, gap = self.steps[self.step_index]
                self.step_index = (self.step_index + 1) % len(self.steps)
                self.release_gap = gap / 1000
                self.next_press = now
            else:
                button = settings.output
                hold = self.rng.uniform(settings.hold_min, settings.hold_max)
                variation = settings.variation / 100
                rate = self.rng.uniform(settings.cps * (1 - variation), settings.cps * (1 + variation))
                self.release_gap = 0.004
                self.next_press = now + 1 / rate
            self.synthetic = self.layout.buttons[button]
            self.release_at = now + hold / 1000

    def mouse_reports(self, packet, now):
        """Return the physical packet and an optional generated stationary packet."""
        if not self.report_protocol:
            self.physical = None
            self.synthetic = self.next_press = 0
            self.step_index = 0
            self.wait_for_release = True
            return packet, None

        if packet is not None and self.layout.matches(packet):
            if self.physical is None:
                self.state.status = "Native mouse report received. Repeat follows your saved settings."
            self.physical = packet
            self.advance(now)
            return self.layout.overlay(packet, self.synthetic) if self.synthetic else packet, None

        if self.physical is None:
            return packet, None
        previous = self.synthetic
        self.advance(now)
        if self.synthetic != previous:
            old = self.layout.overlay(self.physical, previous, stationary=True)
            new = self.layout.overlay(self.physical, self.synthetic, stationary=True)
            if old != new:
                return packet, new
        return packet, None


def render_page(state, outputs, csrf, notice):
    settings = state.settings

    def choice(field, label, values):
        options = "".join(f'<option{" selected" if value == getattr(settings, field) else ""}>{value}</option>'
                          for value in values)
        return f'<label>{label}<select name="{field}">{options}</select></label>'

    def checkbox(field, label):
        checked = " checked" if getattr(settings, field) else ""
        return f'<label><input type="checkbox" name="{field}" value="1"{checked}> {label}</label>'

    def number(field, label, minimum, maximum, step="1"):
        return (f'<label>{label}<input type="number" name="{field}" value="{getattr(settings, field)}" '
                f'min="{minimum}" max="{maximum}" step="{step}" required></label>')

    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>HWAC Native Mouse Bridge</title>
<style>
:root {{ color-scheme: light dark; font: 16px system-ui, sans-serif }}
body {{ max-width: 36rem; margin: 2rem auto; padding: 0 1rem }}
label {{ display: block; margin: .7rem 0 }}
input[type=number], select, textarea {{ display: block; margin-top: .2rem; max-width: 100%; font: inherit }}
button {{ font: inherit; padding: .6rem 1rem }}
</style>
<h1>HWAC Native Mouse Bridge</h1>
<p>{escape(state.status)}</p>
<p>Last Logitech control · {escape(state.last_control or "Waiting for a G6–G9 press. Refresh after pressing a button.")}</p>
{f'<p role="status">{escape(notice)}</p>' if notice else ''}
<form method="post" action="/">
<input type="hidden" name="csrf" value="{csrf}">
<fieldset><legend>Repeat click</legend>
{checkbox("enabled", "Repeat while holding the trigger")}
{choice("trigger", "Trigger button", TRIGGERS)}
{choice("output", "Button to click", outputs)}
{number("cps", "Clicks per second", 1, 50, "any")}
{number("variation", "Variation above and below the rate (%)", 0, 50, "any")}
{number("hold_min", "Minimum button hold (ms)", 1, 1000)}
{number("hold_max", "Maximum button hold (ms)", 1, 1000)}
{checkbox("suppress", "Hide the trigger in forwarded Logitech button notifications")}
<label>Optional mouse sequence<textarea name="sequence" rows="4" cols="25" maxlength="2048"
       aria-describedby="sequence-help">{escape(settings.sequence)}</textarea></label>
<p id="sequence-help">Enter one button, hold time in ms, and gap in ms per line, such as <code>Left 35 40</code>.
The sequence loops while the trigger is held. Leave it empty to use the click rate above.</p>
<p>Onboard actions such as DPI changes can still occur.</p>
<button>Apply settings</button>
</fieldset>
</form>
</html>"""


@contextmanager
def repeat_settings(filename, port, layout):
    state = State(filename, RepeatSettings)
    state.status = "Move the mouse once to initialize repeat."
    outputs = tuple(layout.buttons)

    def validate_output(settings):
        if settings.output not in outputs or any(button not in outputs for button, _, _ in settings.steps()):
            raise ValueError("The receiver's mouse report does not expose the selected output button.")
        return settings

    def update(state, value):
        settings = RepeatSettings(
            enabled=value("enabled") == "1", trigger=value("trigger"), output=value("output"),
            cps=float(value("cps")), variation=float(value("variation")),
            hold_min=int(value("hold_min")), hold_max=int(value("hold_max")), suppress=value("suppress") == "1",
            sequence=value("sequence"),
        )
        state.save(validate_output(settings))

    validate_output(state.settings)
    with serve(state, port, render=lambda state, csrf, notice: render_page(state, outputs, csrf, notice),
               update=update) as server:
        web = threading.Thread(target=server.serve_forever, daemon=True)
        web.start()
        print(f"Native repeat settings via SSH forwarding to 127.0.0.1:{server.server_port}.", flush=True)
        try:
            yield NativeRepeat(layout, state, Random())
        finally:
            server.shutdown()
            web.join()
