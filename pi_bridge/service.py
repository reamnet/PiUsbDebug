"""Raspberry Pi mouse bridge. Run with python3 -m pi_bridge.service."""

import argparse
from dataclasses import asdict, fields
import errno
import fcntl
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from random import Random
import re
import secrets
import select
import signal
import socket
import struct
import tempfile
import threading
import time
from urllib.parse import parse_qs

from .bridge import (
    BUTTONS, INPUT_BUTTONS, LOGITECH_BUTTONS, REPORT_SIZE, SCROLL_ACTIONS, WHEEL_DIRECTIONS,
    MouseBridge, Settings, pressed_buttons,
)
from .dashboard_auth import ACCESS_WARNING, DashboardPassword, basic_credentials, render_account
from .logitech_controls import LogitechControls
from .receiver_info import usb_receiver_info
from .timing import MotionTiming

# Linux EVIOCSCLOCKID = _IOW('E', 0xa0, int) on Raspberry Pi OS.
EVIOCSCLOCKID = 0x400445A0


def receivers():
    # Stable aliases survive a receiver unplug and a change of eventN number.
    aliases = sorted(Path("/dev/input/by-id").glob("*-event-mouse"))
    by_path = sorted(Path("/dev/input/by-path").glob("*-event-mouse"))
    unique = {}
    for alias in aliases + by_path:
        if alias.exists():
            unique.setdefault(alias.resolve(), str(alias))
    return list(unique.values())


def write_settings_file(filename, data):
    filename.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", dir=filename.parent, delete=False)
    pending = Path(tmp.name)
    try:
        with tmp:
            json.dump(data, tmp, indent=2)
            tmp.write("\n")
        pending.replace(filename)
    finally:
        pending.unlink(missing_ok=True)


class State:
    def __init__(self, filename=None, settings_type=Settings):
        self.filename = filename
        self.settings = (settings_type(**json.loads(filename.read_text())) if filename is not None and filename.exists()
                         else settings_type()).validate()
        self.status = "Starting bridge"
        self.timing = ()
        self.receiver_info = ()
        self.controls = ()
        self.last_control = ""
        self.logitech_status = ""
        self.lock = threading.RLock()

    def save(self, settings):
        settings.validate()
        with self.lock:
            write_settings_file(self.filename, asdict(settings))
            self.settings = settings


class Receiver:
    def __init__(self, path, evdev):
        self.evdev = evdev
        codes = evdev.ecodes
        self.keys = {codes.ecodes[name]: i for i, name in enumerate(INPUT_BUTTONS) if name in codes.ecodes}
        self.axis_codes = (codes.REL_X, codes.REL_Y, codes.REL_WHEEL, codes.REL_HWHEEL)
        self.device = evdev.InputDevice(path)
        self.monotonic_clock = False
        try:
            capabilities = self.device.capabilities()
            relative = capabilities.get(codes.EV_REL, ())
            if not all(code in relative for code in self.axis_codes[:2]):
                raise ValueError("The selected receiver interface does not report relative X/Y.")
            self.controls = tuple(INPUT_BUTTONS[self.keys[code]] for code in capabilities.get(codes.EV_KEY, ()) if code in self.keys)
            self.buttons = self.active_mask()
            try:
                fcntl.ioctl(self.device.fd, EVIOCSCLOCKID, struct.pack("i", time.CLOCK_MONOTONIC))
                self.monotonic_clock = True
            except OSError:
                pass  # Intervals still work with evdev's default real-time clock.
        except BaseException:
            self.device.close()
            raise
        self.axes = [0] * 4
        self.desynced = False
        self.last_control = ""
        self.logitech = None
        self.logitech_status = ""

    def configure_logitech(self, enabled):
        self.close_logitech()
        self.logitech_status = ""
        if enabled:
            try:
                self.logitech = LogitechControls(Path(self.device.path).resolve().name)
                self.logitech_status = "G502 X profile is listening for G6–G9."
            except (OSError, ValueError) as error:
                self.logitech_status = f"G502 X controls unavailable: {error}"

    def close_logitech(self):
        if self.logitech:
            self.logitech.close()
            self.logitech = None

    def close(self):
        self.close_logitech()
        self.device.close()

    @property
    def combined_buttons(self):
        return self.buttons | (self.logitech.buttons if self.logitech else 0)

    @property
    def available_controls(self):
        return self.controls + (LOGITECH_BUTTONS if self.logitech else ())

    def read_logitech(self, bridge, online):
        try:
            for previous, buttons in self.logitech.read():
                new_press = buttons & ~previous
                if new_press:
                    self.last_control = INPUT_BUTTONS[next(pressed_buttons(new_press))]
                bridge.frame(self.buttons | buttons, (0, 0, 0, 0), time.monotonic(), online)
        except OSError as error:
            self.close_logitech()
            self.logitech_status = f"G502 X controls disconnected: {error}"
            bridge.resync(self.buttons)

    def active_mask(self):
        held = set(self.device.active_keys())
        return sum(1 << self.keys[code] for code in held if code in self.keys)

    def read(self, bridge, online, timing):
        codes = self.evdev.ecodes
        try:
            for event in self.device.read():
                if event.type == codes.EV_SYN:
                    if event.code == codes.SYN_DROPPED:
                        self.desynced = True
                        timing.last_event = None
                        self.buttons = 0
                        bridge.resync(self.combined_buttons)
                    elif event.code == codes.SYN_REPORT:
                        if self.desynced:
                            self.buttons = self.active_mask()
                            if self.buttons:
                                bridge.resync(self.combined_buttons)
                            self.desynced = False
                        else:
                            now = time.monotonic()
                            if self.axes[0] or self.axes[1]:
                                timing.received(event.sec + event.usec / 1_000_000, now, self.monotonic_clock)
                            bridge.frame(self.combined_buttons, self.axes, now, online)
                        self.axes = [0] * 4
                elif not self.desynced and event.type == codes.EV_KEY and event.code in self.keys:
                    index = self.keys[event.code]
                    mask = 1 << index
                    if event.value == 1:
                        self.buttons |= mask
                        self.last_control = INPUT_BUTTONS[index]
                    elif event.value == 0:
                        self.buttons &= ~mask
                elif not self.desynced and event.type == codes.EV_REL and event.code in self.axis_codes:
                    axis = self.axis_codes.index(event.code)
                    self.axes[axis] += event.value
                    if axis >= 2 and event.value:
                        self.last_control = "Wheel " + WHEEL_DIRECTIONS[(axis - 2) * 2 + (event.value < 0)]
        except BlockingIOError:
            pass


def usb_report(packet, report_size):
    if report_size == 4:
        # The standard descriptor defines five buttons and three padding bits.
        return bytes([packet[0] & 0x1F]) + packet[1:4]
    return packet


def run_bridge(state, hid_path, udc_state, stop, evdev, report_size=REPORT_SIZE, *, check_receiver=None):
    bridge = MouseBridge(state.settings, Random())
    gadget = None
    reader = None
    receiver_status = "Select a receiver in network settings."
    gadget_status = "Waiting for desktop USB."
    speed_path = udc_state.with_name("current_speed")
    link_speed = "unknown"
    check_usb_at = retry_receiver = 0.0
    desktop_ready = False
    timing = MotionTiming()
    update_timing_at = 0.0
    pending_usb_at = None
    try:
        while not stop.is_set():
            now = time.monotonic()
            settings = state.settings
            if settings is not bridge.settings:
                toggle_logitech = settings.logitech_g502 != bridge.settings.logitech_g502
                if settings.receiver != bridge.settings.receiver:
                    if reader:
                        reader.close()
                        reader = None
                    bridge.resync(0)
                    timing = MotionTiming()
                    state.receiver_info = state.controls = ()
                    state.last_control = ""
                    state.logitech_status = ""
                    retry_receiver = 0.0
                    receiver_status = "Select a receiver in network settings."
                bridge.configure(settings)
                if toggle_logitech and reader:
                    reader.configure_logitech(settings.logitech_g502)
                    bridge.resync(reader.combined_buttons)
                    state.controls = reader.available_controls
                    state.logitech_status = reader.logitech_status
            if reader is None and settings.receiver and now >= retry_receiver:
                retry_receiver = now + 0.5
                try:
                    if check_receiver is not None:
                        check_receiver(settings.receiver)
                    reader = Receiver(settings.receiver, evdev)
                    reader.configure_logitech(settings.logitech_g502)
                    bridge.resync(reader.combined_buttons)
                    timing = MotionTiming()
                    state.controls = reader.available_controls
                    state.logitech_status = reader.logitech_status
                    state.last_control = ""
                    state.receiver_info = usb_receiver_info(Path(settings.receiver).resolve().name)
                    receiver_status = f"Receiver ready: {reader.device.name}"
                except (OSError, ValueError) as error:
                    receiver_status = f"Receiver unavailable: {error}"
            if now >= check_usb_at:
                check_usb_at = now + 0.05
                try:
                    configured = udc_state.read_text().strip() == "configured"
                    if configured and gadget is None:
                        gadget = os.open(hid_path, os.O_WRONLY | os.O_NONBLOCK)
                        try:
                            link_speed = speed_path.read_text().strip()
                        except OSError:
                            link_speed = "unknown"
                        bridge.connect_output()
                    if not configured:
                        if gadget is not None:
                            os.close(gadget)
                            gadget = None
                        desktop_ready = False
                        pending_usb_at = None
                        bridge.stop_automation()
                        gadget_status = "Waiting for desktop USB."
                except OSError as error:
                    if gadget is not None:
                        os.close(gadget)
                        gadget = None
                    desktop_ready = False
                    pending_usb_at = None
                    bridge.stop_automation()
                    gadget_status = f"USB gadget unavailable: {error}"

            usb_status = f"USB link: {link_speed}." if desktop_ready else ""
            state.status = (
                f"{receiver_status} {gadget_status} {usb_status} "
                f"Queue resets: {bridge.dropped}. Clipped movement batches: {bridge.clipped}."
            )
            if now >= update_timing_at:
                state.timing = timing.summary()
                update_timing_at = now + 0.5
            mouse_fd = reader.device.fd if reader else None
            logitech_fd = reader.logitech.fd if reader and reader.logitech else None
            inputs = [fd for fd in (mouse_fd, logitech_fd) if fd is not None]
            if gadget is None or (not bridge.reports and pending_usb_at is None):
                writable = []
            else:
                writable = [gadget]
            readable, write_ready, _ = select.select(
                inputs, writable, [],
                min(bridge.next_timeout(now), max(0, check_usb_at - now)),
            )
            if write_ready and pending_usb_at is not None:
                timing.gadget_delays.append(time.monotonic() - pending_usb_at)
                pending_usb_at = None
            if mouse_fd in readable:
                try:
                    reader.read(bridge, desktop_ready, timing)
                    state.last_control = reader.last_control
                except OSError as error:
                    reader.close()
                    reader = None
                    bridge.resync(0)
                    state.receiver_info = state.controls = ()
                    state.last_control = ""
                    state.logitech_status = ""
                    receiver_status = f"Receiver disconnected: {error}"
            if reader and logitech_fd in readable:
                reader.read_logitech(bridge, desktop_ready)
                state.last_control = reader.last_control
                state.controls = reader.available_controls
                state.logitech_status = reader.logitech_status
            if gadget is None:
                bridge.reports.clear()
                continue
            bridge.tick(time.monotonic())
            if writable and not write_ready:
                continue
            try:
                while bridge.reports:
                    report = bridge.reports[0]
                    if os.write(gadget, usb_report(report.data, report_size)) != report_size:
                        raise OSError(errno.EIO, "Incomplete HID report")
                    bridge.reports.popleft()
                    submitted_at = time.monotonic()
                    if pending_usb_at is not None:
                        timing.gadget_delays.append(submitted_at - pending_usb_at)
                    pending_usb_at = None
                    if report.motion_read_at is not None:
                        timing.submit_delays.append(submitted_at - report.motion_read_at)
                        pending_usb_at = submitted_at
                    desktop_ready = True
                    gadget_status = "Desktop USB connected."
            except BlockingIOError:
                pass
            except OSError as error:
                os.close(gadget)
                gadget = None
                desktop_ready = False
                pending_usb_at = None
                bridge.stop_automation()
                bridge.reports.clear()
                gadget_status = f"Desktop USB unavailable: {error}"
    finally:
        if reader:
            reader.close()
        if gadget is not None:
            try:
                if select.select([], [gadget], [], 0.1)[1]:
                    os.write(gadget, bytes(report_size))
            except OSError:
                pass
            os.close(gadget)


def render_page(state, csrf, notice=""):
    s = state.settings
    esc = html.escape
    choices = receivers()
    if s.receiver and s.receiver not in choices:
        choices.append(s.receiver)
    devices = '<option value="">Select a receiver</option>'
    for device in choices:
        selected = " selected" if device == s.receiver else ""
        devices += f'<option value="{esc(device)}"{selected}>{esc(Path(device).name)}</option>'

    visible_buttons = [name for name in INPUT_BUTTONS if (
        name in INPUT_BUTTONS[:len(BUTTONS)] or name in state.controls or name in s.button_map or
        name == INPUT_BUTTONS[s.trigger] or (s.logitech_g502 and name in LOGITECH_BUTTONS)
    )]

    def button_label(name):
        if name in INPUT_BUTTONS[:len(BUTTONS)]:
            return f"{BUTTONS[INPUT_BUTTONS.index(name)]} ({name})"
        if name == "LOGITECH_G6":
            return "G6 (DPI Shift)"
        if name in LOGITECH_BUTTONS:
            return name.removeprefix("LOGITECH_")
        return name

    def button_select(field, label, choices):
        value = getattr(s, field)
        options = "".join(
            f'<option value="{i}"{" selected" if i == value else ""}>{esc(name)}</option>' for i, name in choices
        )
        return f'<label>{label}<select name="{field}">{options}</select></label>'

    def mapping_select(field, label, current, actions, default="Pass through"):
        choices = (("", default), *((action, action) for action in actions), ("Ignore", "Ignore"))
        options = "".join(
            f'<option value="{esc(option)}"{" selected" if option == current else ""}>{esc(text)}</option>'
            for option, text in choices
        )
        return f'<label>{esc(label)}<select name="{esc(field)}">{options}</select></label>'

    def checkbox(field, label):
        checked = " checked" if getattr(s, field) else ""
        return f'<label><input type="checkbox" name="{field}" value="1"{checked}> {label}</label>'

    def number(field, label, maximum):
        return f'<label>{label}<input type="number" name="{field}" value="{getattr(s, field)}" min="1" max="{maximum}" required></label>'

    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>HWAC Mouse Bridge</title>
<style>
:root {{ color-scheme: light dark; font: 16px system-ui, sans-serif }}
body {{ max-width: 40rem; margin: 2rem auto; padding: 0 1rem }}
fieldset {{ margin: 1rem 0; padding: 1rem; border: 1px solid; border-radius: .5rem }}
label {{ display: block; margin: .6rem 0 }}
select, input[type=number] {{ display: block; margin-top: .2rem; max-width: 100%; font: inherit }}
pre {{ white-space: pre-wrap; overflow-wrap: anywhere }}
button {{ font: inherit; padding: .6rem 1rem }}
</style>
<h1>HWAC Mouse Bridge</h1>
<p>{esc(state.status)}</p>
<details open><summary>Motion timing (median / 95th percentile / max)</summary>
<ul>{"".join(f"<li>{esc(line)}</li>" for line in state.timing)}</ul></details>
<details><summary>Receiver details</summary>
<pre>{esc(chr(10).join(state.receiver_info) or "Connect and select a USB receiver.")}</pre>
<p>Mouse buttons detected: {esc(", ".join(state.controls) or "None reported yet")}</p></details>
{f'<p role="status">{esc(notice)}</p>' if notice else ''}
<form method="post" action="/">
<input type="hidden" name="csrf" value="{csrf}">
<fieldset><legend>USB receiver</legend><label>Mouse input<select name="receiver">{devices}</select></label></fieldset>
<fieldset><legend>Button and wheel mapping</legend>
<p>Last control: {esc(state.last_control or "None yet")}. Use a button or wheel, then refresh to identify it.</p>
<p>Forward, Back, Task, and horizontal scroll output require the extended USB profile.</p>
{checkbox("logitech_g502", "Enable G502 X G6–G9 on the captured C547 receiver profile")}
{f"<p>{esc(state.logitech_status)}</p>" if state.logitech_status else ""}
{"".join(mapping_select("map_" + name, button_label(name), s.button_map.get(name, ""),
                        (*BUTTONS, *SCROLL_ACTIONS), "No bridge action" if name in LOGITECH_BUTTONS else "Pass through")
         for name in visible_buttons)}
{"".join(mapping_select("wheel_" + name, "Wheel " + name.lower(), s.wheel_map.get(name, ""), WHEEL_DIRECTIONS) for name in WHEEL_DIRECTIONS)}
</fieldset>
<fieldset><legend>Repeat click</legend>
{checkbox("repeat", "Enable repeat while the trigger is held")}
{button_select("trigger", "Trigger button", ((INPUT_BUTTONS.index(name), button_label(name)) for name in visible_buttons))}
{button_select("output", "Button to click", enumerate(BUTTONS))}
{checkbox("suppress_trigger", "Keep the trigger press on the Pi")}
{number("hold_min", "Minimum hold (ms)", 1000)}
{number("hold_max", "Maximum hold (ms)", 1000)}
{number("interval_min", "Minimum press-to-press interval (ms)", 10000)}
{number("interval_max", "Maximum press-to-press interval (ms)", 10000)}
</fieldset>
<fieldset><legend>Pull-down</legend>
{checkbox("pull_down", "Enable while physical left and right buttons are held")}
{number("pull_speed", "Downward speed (counts per second)", 1000)}
</fieldset>
<button>Apply settings</button>
</form>
</html>"""


def update_settings(state, value):
    receiver = value("receiver")
    if receiver and receiver != state.settings.receiver and receiver not in receivers():
        raise ValueError("Select a connected mouse receiver.")
    settings = {"receiver": receiver}
    previous = state.settings
    for field_name, prefix, names in (
        ("button_map", "map_", INPUT_BUTTONS), ("wheel_map", "wheel_", WHEEL_DIRECTIONS),
    ):
        mapping = {}
        old = getattr(previous, field_name)
        for name in names:
            action = value(prefix + name, old.get(name, ""))
            if action:
                mapping[name] = action
        settings[field_name] = mapping
    for field in fields(Settings):
        if field.name in settings:
            continue
        settings[field.name] = value(field.name) == "1" if field.type is bool else int(value(field.name))
    state.save(Settings(**settings))


def serve(state, port, *, render=render_page, update=update_settings, listen="127.0.0.1",
          password=None, assets=None, json_routes=None, query_routes=None, pages=None,
          max_form_bytes=4096, max_form_fields=None):
    if listen != "127.0.0.1" and not password:
        raise ValueError("A web password is required for network access.")
    csrf = secrets.token_urlsafe(32)
    changes = threading.Lock()
    export = threading.Lock()
    hostname = socket.gethostname().lower()
    assets = assets or {}
    json_routes = json_routes or {}
    pages = {"/": (render, update), **(pages or {})}
    changeable_password = isinstance(password, DashboardPassword)
    if changeable_password:
        def account(state, csrf, notice):
            return render_account(state, csrf, notice, enabled=password.enabled)

        def access(state, csrf, notice):
            return render_account(state, csrf, notice, enabled=password.enabled, access=True)

        pages["/account"] = (account, password.change)
        pages["/access"] = (access, password.access)
        json_routes = {**json_routes, "/api/access": lambda: {"authentication_required": password.enabled}}
    if max_form_fields is None:
        max_form_fields = len(fields(Settings)) + len(INPUT_BUTTONS) + len(WHEEL_DIRECTIONS)
    fixed_credentials = basic_credentials(password) if password and not changeable_password else None

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def log_request(self, code="-", size="-"):
            quiet = ("/api/motion-live", "/api/status", "/api/mouse-input", "/api/update")
            if self.path.partition("?")[0] not in quiet or code != 200:
                super().log_request(code, size)

        def send_content(self, code, content_type, body):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            # Keep existing forms (including Pause) usable after an access change
            # or reconnect. Only successful same-origin readers can see the token.
            if code == 200 and self.path in ("/api/status", "/api/mouse-input"):
                self.send_header("X-HWAC-CSRF", csrf)
                if changeable_password:
                    self.send_header("X-HWAC-Login", "required" if password.enabled else "disabled")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def respond(self, code, page, notice=""):
            body = page(state, csrf, notice)
            if changeable_password:
                warning = ACCESS_WARNING.replace("<p ", "<p hidden ", 1) if password.enabled else ACCESS_WARNING
                body = re.sub(r"<main[^>]*>", lambda m: m[0] + warning, body, count=1)
            self.send_content(code, "text/html; charset=utf-8", body.encode())

        def local_host(self):
            address = self.connection.getsockname()[0]
            literal = f"[{address}]" if ":" in address else address
            names = {literal, hostname, hostname.split(".")[0] + ".local"}
            if address in ("127.0.0.1", "::1"):
                names.add("localhost")
            host = self.headers.get("Host", "").lower()
            port = self.server.server_port
            return any(host == f"{name}:{port}" or (port == 80 and host == name) for name in names)

        def allowed(self, *, post=False):
            host = self.headers.get("Host", "")
            if listen == "127.0.0.1":
                valid = host == f"127.0.0.1:{self.server.server_port}"
            else:
                port_suffix = f":{self.server.server_port}"
                if self.server.server_port == 80:
                    port_suffix = f"(?:{port_suffix})?"
                valid = re.fullmatch(r"(?:[a-zA-Z0-9_.-]+|\[[a-fA-F0-9:.]+\])" + port_suffix, host)
            # In open mode do not trust arbitrary DNS aliases as dashboard origins.
            open_access = changeable_password and not password.enabled
            if open_access and not self.local_host():
                valid = False
            if (not valid or len(self.headers.get_all("Host", [])) != 1
                    or (post and (len(self.headers.get_all("Origin", [])) > 1
                                  or self.headers.get("Origin") not in (None, f"http://{host}")))):
                self.send_error(403)
                return False
            credentials = password.credentials if changeable_password and not open_access else fixed_credentials
            if credentials is not None and not secrets.compare_digest(self.headers.get("Authorization", "").encode(), credentials):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="HWAC", charset="UTF-8"')
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return
            path, _, query = self.path.partition("?")
            if path in pages and query in ("", "saved=1"):
                self.respond(200, pages[path][0], "Settings saved." if query else "")
            elif self.path in assets:
                self.send_content(200, *assets[self.path])
            elif query_routes and path in query_routes:
                try:
                    params = parse_qs(query, max_num_fields=8)
                except ValueError:
                    self.send_error(400)
                    return
                data = query_routes[path](params)
                self.send_content(200, "application/json", json.dumps(data, separators=(",", ":")).encode())
            elif self.path == "/api/motion-timeline" and self.path in json_routes:
                # The full frozen timeline can be tens of MiB in Python objects.
                # Serialize exports without blocking status, live reads or Pause.
                with export:
                    self.send_content(200, "application/json", json.dumps(json_routes[self.path]()).encode())
            elif self.path in json_routes:
                self.send_content(200, "application/json", json.dumps(json_routes[self.path]()).encode())
            else:
                self.send_error(404)

        def do_POST(self):
            nonlocal csrf
            if not self.allowed(post=True):
                return
            if self.path not in pages:
                self.send_error(404)
                return
            page, handle = pages[self.path]
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= max_form_bytes:
                    raise ValueError("Invalid configuration request.")
                data = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True,
                                max_num_fields=max_form_fields)
                def value(name, default=""):
                    return data.get(name, [default])[0]
                # Recheck after reading a potentially slow form. Serialize access
                # changes with writes so open requests cannot outlive re-enabling.
                with changes:
                    if not self.allowed(post=True):
                        return
                    if not secrets.compare_digest(value("csrf").encode(), csrf.encode()):
                        self.send_error(403)
                        return
                    if changeable_password and self.path == "/access" and not self.local_host():
                        raise ValueError("Use the Pi IP address to change dashboard access.")
                    after_reply = handle(state, value)
                    if changeable_password and self.path == "/access":
                        csrf = secrets.token_urlsafe(32)
            except ValueError as error:
                self.respond(400, page, str(error) or "Settings rejected.")
                return
            except OSError:
                self.respond(500, page, "Could not save settings to the Pi.")
                return
            if after_reply is not None:
                try:
                    self.respond(200, page, "Mouse selected. The bridge is reconnecting.")
                finally:
                    after_reply()
                return
            self.send_response(303)
            self.send_header("Location", f"{self.path}?saved=1")
            self.end_headers()

    if ":" in listen:
        class IPv6Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        return IPv6Server((listen, port), Handler)
    return ThreadingHTTPServer((listen, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/hwac-pi/settings.json")
    parser.add_argument("--hid", default="/dev/hidg0")
    parser.add_argument("--udc-state", type=Path, help="USB controller state file for a manually configured gadget")
    parser.add_argument("--report-size", type=int, choices=(4, REPORT_SIZE), help="Report size for a manually configured gadget")
    parser.add_argument("--port", type=int, default=8765, help="Loopback settings port, accessed through SSH")
    args = parser.parse_args()
    import evdev
    gadget_path = Path("/sys/kernel/config/usb_gadget/hwac_mouse")
    default_gadget = args.udc_state is None
    if args.udc_state is None:
        controller = (gadget_path / "UDC").read_text().strip()
        if not controller:
            parser.error("Start the USB mouse gadget before launching the service.")
        args.udc_state = Path("/sys/class/udc") / controller / "state"
    if args.report_size is None:
        args.report_size = (
            int((gadget_path / "functions/hid.usb0/report_length").read_text())
            if default_gadget else REPORT_SIZE
        )
    if args.report_size not in (4, REPORT_SIZE):
        parser.error("The HID gadget must use a four-byte standard or five-byte extended report.")
    state = State(args.config)
    stop = threading.Event()
    with serve(state, args.port) as server:
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, lambda *_: stop.set())
        web = threading.Thread(target=server.serve_forever, daemon=True)
        web.start()
        print(f"Configuration via SSH forwarding to 127.0.0.1:{args.port}", flush=True)
        try:
            run_bridge(state, args.hid, args.udc_state, stop, evdev, args.report_size)
        finally:
            server.shutdown()
            web.join()


if __name__ == "__main__":
    main()
