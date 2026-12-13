"""Read USB device and interface metadata for the selected mouse event node."""

from pathlib import Path
import re


def attribute(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def usb_input_path(event_name, sys_input=Path("/sys/class/input")):
    if not re.fullmatch(r"event[0-9]+", event_name):
        return None, None
    try:
        input_device = (sys_input / event_name / "device").resolve(strict=True)
    except (OSError, RuntimeError):
        return None, None
    usb_device = next(
        (path for path in input_device.parents if (path / "idVendor").exists() and (path / "idProduct").exists()),
        None,
    )
    return input_device, usb_device


def usb_receiver_info(event_name, sys_input=Path("/sys/class/input")):
    input_device, usb_device = usb_input_path(event_name, sys_input)
    if usb_device is None:
        return ()

    vendor = attribute(usb_device / "idVendor")
    product = attribute(usb_device / "idProduct")
    name = attribute(usb_device / "product") or "USB receiver"
    revision = attribute(usb_device / "bcdDevice")
    speed = attribute(usb_device / "speed")
    devices = [f"{name} ({vendor}:{product}, revision {revision or '?'}, {speed or '?'} Mb/s)"]

    for interface in sorted(usb_device.glob("*:*")):
        number = attribute(interface / "bInterfaceNumber")
        if not number:
            continue
        selected = " (selected mouse input)" if interface in input_device.parents else ""
        kind = "/".join(attribute(interface / part) or "?" for part in (
            "bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol",
        ))
        driver = interface / "driver"
        driver_name = driver.resolve().name if driver.is_symlink() else "none"
        devices.append(f"Interface {number}{selected} · class/subclass/protocol {kind} · driver {driver_name}")
        for endpoint in sorted(interface.glob("ep_*")):
            address = attribute(endpoint / "bEndpointAddress")
            if address:
                interval = attribute(endpoint / "interval") or "unknown"
                devices.append(f"  Endpoint {address} · {attribute(endpoint / 'type') or 'unknown'} · interval {interval}")
    return tuple(devices)
