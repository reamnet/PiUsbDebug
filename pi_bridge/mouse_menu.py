"""Dashboard for selecting a mouse and editing portable button mappings."""

from dataclasses import replace
from html import escape
import json
from pathlib import Path
import threading

from .bridge import BUTTONS, INPUT_BUTTONS, SCROLL_ACTIONS, WHEEL_DIRECTIONS, Settings
from .mouse_profiles import (FORMAT, G502, G502_NAME, MOUSE_INPUTS, VERSION, connected_mice, decode_mapping,
                             portable_mapping, validate_document)


def asset(filename, mime):
    return mime, (Path(__file__).with_name("web") / filename).read_bytes()


class MouseMenu:
    def __init__(self, library):
        self.library = library
        self.started = library.active
        self.stop = threading.Event()
        self.switching = False
        self.custom_ready = False
        self.native_ready = False
        self.updater = None
        self.password_link = False

    def web_options(self):
        pages = {"/mice": (self.render, self.update)}
        if self.updater is not None:
            pages["/updates"] = (self.updater.render, self.updater.request)
        return {
            "pages": pages,
            "max_form_fields": 170,
        }

    def assets(self):
        assets = {"/assets/mice.js": asset("mice.js", "text/javascript; charset=utf-8")}
        if self.updater is not None:
            assets["/assets/release.js"] = asset("release.js", "text/javascript; charset=utf-8")
        return assets

    def routes(self, state):
        routes = {
            "/api/mouse-profiles": lambda: {key: row["document"] for key, row in self.library.profiles.items()},
            "/api/mouse-input": lambda: {"control": state.last_control, "status": state.status,
                                        "running": self.started, "switching": self.switching,
                                        "editable": self.custom_ready},
        }
        if self.updater is not None:
            routes["/api/update"] = self.updater.status
        return routes

    def release_panel(self, csrf):
        return self.updater.panel(csrf) if self.updater is not None else ""

    def update(self, state, value):
        library = self.library
        action = value("mouse_action")
        with library.lock:
            if self.switching:
                raise ValueError("The bridge is already reconnecting.")
            key = value("mouse_profile")
            receiver = value("mouse_receiver")
            if action == "create":
                choices = connected_mice()
                if receiver not in choices:
                    raise ValueError("Choose a connected USB mouse.")
                library.add({"format": FORMAT, "version": VERSION, "name": value("mouse_name").strip(),
                             "device": choices[receiver][0], "labels": {}, "settings": portable_mapping(Settings())},
                            receiver)
            elif action == "import":
                library.add(json.loads(value("mouse_backup")))
            elif action == "activate":
                profiles = library.profiles
                changed = key != self.started
                if key != G502:
                    if key not in profiles:
                        raise ValueError("Choose a mouse profile.")
                    row = profiles[key]
                    if not receiver:
                        receiver = row["receiver"]
                    found = connected_mice().get(receiver)
                    if not found or found[0] != row["document"]["device"]:
                        raise ValueError("Choose a connected USB mouse matching this profile's device ID.")
                    changed = changed or receiver != row["receiver"]
                    profiles = {**profiles, key: {**row, "receiver": receiver}}
                if changed:
                    library.save(key, profiles)
                    self.switching = True
                    return self.stop.set
            elif action == "save":
                if not self.custom_ready or self.started != library.active or self.started == G502:
                    raise ValueError("Activate a custom mouse before editing its buttons.")
                row = library.profiles[self.started]
                document = row["document"]
                previous = document["settings"]
                controls = set(editable_controls(state, document))
                controls.update(code for code in MOUSE_INPUTS if value(f"label_{code}", None) is not None)
                mapping = portable_mapping(Settings(
                    repeat=value("repeat") == "1", trigger=INPUT_BUTTONS.index(value("trigger")),
                    output=BUTTONS.index(value("output")), suppress_trigger=value("suppress_trigger") == "1",
                    hold_min=int(value("hold_min")), hold_max=int(value("hold_max")),
                    interval_min=int(value("interval_min")), interval_max=int(value("interval_max")),
                    pull_down=value("pull_down") == "1", pull_speed=int(value("pull_speed")),
                    button_map={code: entry for code in controls
                                if (entry := value(f"map_{code}", previous["button_map"].get(code, "")))},
                    wheel_map={direction: entry for direction in WHEEL_DIRECTIONS
                               if (entry := value(f"wheel_{direction}"))},
                ))
                labels = {code: name for code in controls
                          if (name := value(f"label_{code}", document["labels"].get(code, "")).strip())}
                document = validate_document({**document, "labels": labels, "settings": mapping})
                effective = decode_mapping(mapping, row["receiver"])
                library.save(library.active, {**library.profiles, self.started: {**row, "document": document}})
                state.settings = effective
            else:
                raise ValueError("Choose a mouse profile action.")
        return None

    def render(self, state, csrf, notice):
        native_link = '<a class="button" href="/">G502 X dashboard</a>' if self.native_ready else ""
        devices = connected_mice()
        models = [(G502, G502_NAME)]
        models.extend((key, row["document"]["name"]) for key, row in self.library.profiles.items())
        saved = self.library.profiles.get(self.library.active)
        local = saved["receiver"] if saved else ""
        version = saved["document"]["device"] if saved else ""
        render_editor = self.custom_ready and saved is not None and not self.switching
        if self.library.problem:
            notice = self.library.problem
        message = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
        device_options = [(path, f"{label} · {identity}") for path, (identity, label) in devices.items()]
        csrf_field = f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
        editor = render_mapping(state, saved["document"], csrf_field) if render_editor else ""
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Mouse profiles · HWAC</title>
<link rel="stylesheet" href="/assets/native.css"><script src="/assets/mice.js" defer></script></head>
<body><aside class="rail"><a class="brand" href="/mice"><span class="mark" aria-hidden="true"></span><strong>HWAC</strong></a>
<nav aria-label="Mouse settings"><a href="#models">Mouse models</a>{'<a href="#learn">Learn buttons</a>' if render_editor else ''}
{'<a href="/account">Password &amp; access</a>' if self.password_link else ''}</nav></aside>
<main id="models" data-active="{escape(self.library.active)}" data-switching="{int(self.switching)}"
      data-editable="{int(render_editor)}">
<header class="intro"><div><h1>Mouse models</h1><p id="mouse-status">{escape(state.status)}</p></div>{native_link}</header>
{message}
{self.release_panel(csrf)}
<section class="panel"><h2>Select a mouse</h2>
<form method="post" action="/mice" class="profile-row" id="activate-mouse">{csrf_field}
<label>Mouse profile<select id="mouse-profile" name="mouse_profile">{options(models, self.library.active)}</select></label>
<label>Local USB mouse<select id="active-mouse-receiver" name="mouse_receiver">{options([('', 'Use saved receiver'), *device_options], '')}</select></label>
<button class="primary" type="submit" name="mouse_action" value="activate">Activate</button>
<button type="button" id="export-mouse">Export selected</button></form>
{'<p>Device ID · ' + escape(version) + '</p>' if version else ''}
<p>Use the built-in profile for native G HUB support. Custom profiles present a standard USB mouse to the desktop.</p></section>
<section class="panel"><h2>Add a custom mouse</h2>
<form method="post" action="/mice" class="profile-row">{csrf_field}
<label>Model name<input name="mouse_name" type="text" maxlength="64" required></label>
<label>USB mouse<select id="new-mouse-receiver" name="mouse_receiver" required>{options([('', 'Choose a connected mouse'), *device_options], local)}</select></label>
<button type="submit" name="mouse_action" value="create">Create profile</button></form>
<form method="post" action="/mice" id="import-mouse">{csrf_field}
<input type="hidden" name="mouse_action" value="import"><textarea name="mouse_backup" hidden></textarea>
<label class="button import">Import profile <input id="mouse-file" type="file" accept=".json,application/json"></label></form>
<p id="profile-feedback" role="status"></p></section>{editor}
</main></body></html>"""


def options(values, selected):
    return "".join(f'<option value="{escape(value)}"{" selected" if value == selected else ""}>'
                   f'{escape(label)}</option>' for value, label in values)


def editable_controls(state, document):
    settings = document["settings"]
    known = {*state.controls, *document["labels"], *settings["button_map"], settings["trigger"]}
    return [code for code in MOUSE_INPUTS if code in known]


def render_mapping(state, document, csrf_field):
    labels, settings = document["labels"], document["settings"]
    codes = editable_controls(state, document)
    actions = [("", "Pass through"), *((name, name) for name in (*BUTTONS, *SCROLL_ACTIONS)), ("Ignore", "Ignore")]
    rows = "".join(f'<tr data-control="{code}"><th scope="row"><code>{code}</code></th>'
                   f'<td><input type="text" aria-label="Name for {code}" name="label_{code}" maxlength="64" '
                   f'value="{escape(labels.get(code, ""))}"></td><td><select aria-label="Action for {code}" name="map_{code}">'
                   f'{options(actions, settings["button_map"].get(code, ""))}</select></td></tr>' for code in codes)
    wheel_actions = [("", "Pass through"), *((name, name) for name in WHEEL_DIRECTIONS), ("Ignore", "Ignore")]
    wheels = "".join(f'<label>{direction}<select name="wheel_{direction}">'
                     f'{options(wheel_actions, settings["wheel_map"].get(direction, ""))}</select></label>'
                     for direction in WHEEL_DIRECTIONS)

    def toggle(key, label):
        checked = " checked" if settings[key] else ""
        return f'<label class="toggle"><input type="checkbox" name="{key}" value="1"{checked}>{label}</label>'

    def number(key, label, limit):
        return (f'<label>{label}<input type="number" name="{key}" value="{settings[key]}" '
                f'min="1" max="{limit}" required></label>')

    return f"""<section class="panel" id="learn"><h2>Learn buttons</h2>
<p>Press each button on the selected mouse, then name or map the highlighted input.</p>
<div class="capture"><span>Last input</span><strong id="learned-button">{escape(state.last_control or 'Waiting for input')}</strong>
<button id="use-learned" type="button" disabled>Use as repeat trigger</button></div>
<form method="post" action="/mice">{csrf_field}<input type="hidden" name="mouse_action" value="save">
<div class="mouse-table"><table><thead><tr><th>Input code</th><th>Button name</th><th>Action</th></tr></thead><tbody>{rows}</tbody></table></div>
<a class="button" href="/mice#learn">Refresh detected buttons</a>
<details><summary>Scroll mappings</summary><div class="fields cols-4">{wheels}</div></details>
<details open><summary>Repeat</summary><div class="checks">{toggle('repeat', 'Repeat while held')}
{toggle('suppress_trigger', 'Suppress trigger input')}</div><div class="fields cols-3">
<label>Repeat trigger<select name="trigger" id="learned-trigger">{options([(code, labels.get(code, code)) for code in codes], settings['trigger'])}</select></label>
<label>Repeat output<select name="output">{options([(name, name) for name in BUTTONS], settings['output'])}</select></label></div>
<div class="fields cols-4">{number('hold_min', 'Minimum hold (ms)', 1000)}
{number('hold_max', 'Maximum hold (ms)', 1000)}{number('interval_min', 'Minimum interval (ms)', 10000)}
{number('interval_max', 'Maximum interval (ms)', 10000)}</div></details>
<details><summary>Pull-down</summary><div class="checks">{toggle('pull_down', 'Enable while left and right are held')}</div>
<div class="fields cols-3">{number('pull_speed', 'Speed (counts/s)', 1000)}</div></details>
<div class="checks"><button class="primary" type="submit">Save mouse mappings</button></div></form></section>"""
