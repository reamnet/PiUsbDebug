"""Portable custom mouse profiles and their Pi-local receiver assignments."""

from dataclasses import asdict
import json
from pathlib import Path
import re
import threading
from uuid import uuid4

from .bridge import BUTTONS, INPUT_BUTTONS, LOGITECH_BUTTONS, Settings
from .receiver_info import attribute, usb_input_path
from .service import receivers, write_settings_file

G502 = "g502-x"
G502_NAME = "Logitech G502 X LIGHTSPEED · native"
MOUSE_INPUTS = INPUT_BUTTONS[:-len(LOGITECH_BUTTONS)]
FORMAT = "hwac-mouse-profile"
VERSION = 1


def connected_mice():
    choices = {}
    for path in receivers():
        found = identify_mouse(path)
        if found:
            choices[path] = found
    return choices


def identify_mouse(path):
    event, usb = usb_input_path(Path(path).resolve().name)
    if event is None or usb is None:
        return None
    interface = next((attribute(parent / "bInterfaceNumber") for parent in event.parents
                      if (parent / "bInterfaceNumber").exists()), "")
    if not interface:
        return None
    identity = f"{attribute(usb / 'idVendor')}:{attribute(usb / 'idProduct')}/{interface}".lower()
    if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}/[0-9a-f]{2}", identity):
        return None
    return identity, attribute(event / "name") or attribute(usb / "product") or Path(path).name


def portable_mapping(settings):
    values = asdict(settings)
    del values["receiver"], values["logitech_g502"]
    values["trigger"] = INPUT_BUTTONS[settings.trigger]
    values["output"] = BUTTONS[settings.output]
    return values


def decode_mapping(mapping, receiver=""):
    if not isinstance(mapping, dict):
        raise ValueError("The mouse profile needs a settings object.")
    defaults = portable_mapping(Settings())
    if mapping.keys() != defaults.keys() or any(type(value) is not type(defaults[key])
                                                 for key, value in mapping.items()):
        raise ValueError("The mouse profile contains unsupported settings.")
    if mapping["trigger"] not in MOUSE_INPUTS or mapping["output"] not in BUTTONS:
        raise ValueError("Choose a standard input code and output button.")
    if any(code not in MOUSE_INPUTS for code in mapping["button_map"]):
        raise ValueError("Custom mouse mappings must use standard input codes.")
    return Settings(**{**mapping, "trigger": INPUT_BUTTONS.index(mapping["trigger"]),
                       "output": BUTTONS.index(mapping["output"]), "receiver": receiver}).validate()


def valid_label(text):
    return isinstance(text, str) and 1 <= len(text) <= 64 and text.isprintable() and text == text.strip()


def validate_document(document):
    if (not isinstance(document, dict) or document.keys() != {"format", "version", "name", "device", "labels", "settings"}
            or document["format"] != FORMAT or type(document["version"]) is not int or document["version"] != VERSION):
        raise ValueError("Choose a version 1 HWAC custom mouse profile JSON file.")
    name, device, labels = document["name"], document["device"], document["labels"]
    if not valid_label(name) or name.casefold() == G502_NAME.casefold():
        raise ValueError("Enter a custom mouse name of 1–64 printable characters.")
    if not isinstance(device, str) or not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}/[0-9a-f]{2}", device):
        raise ValueError("The profile needs a USB vendor, product, and interface ID.")
    if not isinstance(labels, dict) or any(code not in MOUSE_INPUTS or not valid_label(label)
                                          for code, label in labels.items()):
        raise ValueError("Button labels must use standard mouse input codes and 1–64 printable characters.")
    decode_mapping(document["settings"])
    return document


class MouseLibrary:
    def __init__(self, filename):
        self.filename = filename
        self.lock = threading.RLock()
        self.active = G502
        self.profiles = {}
        self.problem = ""
        try:
            data = json.loads(filename.read_text())
            profiles = data["profiles"]
            active = data["active"]
            if data["version"] != VERSION or not isinstance(profiles, dict) or len(profiles) > 32:
                raise ValueError("Unsupported mouse library.")
            if active != G502 and active not in profiles:
                raise ValueError("The selected custom mouse is missing.")
            for key, profile in profiles.items():
                if not re.fullmatch(r"[0-9a-f]{32}", key) or not isinstance(profile["receiver"], str):
                    raise ValueError("Invalid stored mouse profile.")
                validate_document(profile["document"])
            self.active, self.profiles = active, profiles
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.problem = f"Could not read {filename.name}. The built-in G502 X profile is selected. {error}"

    def save(self, active, profiles):
        if self.problem:
            raise ValueError(self.problem)
        write_settings_file(self.filename, {"version": VERSION, "active": active, "profiles": profiles})
        self.profiles, self.active = profiles, active

    def add(self, document, receiver=""):
        validate_document(document)
        if len(self.profiles) >= 32:
            raise ValueError("The mouse library can hold up to 32 custom profiles.")
        if any(row["document"]["name"].casefold() == document["name"].casefold() for row in self.profiles.values()):
            raise ValueError("A custom profile with that name already exists.")
        key = uuid4().hex
        self.save(self.active, {**self.profiles, key: {"document": document, "receiver": receiver}})
