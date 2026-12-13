"""Test the Logitech receiver's endpoint layout with a separate GadgetFS device."""

import argparse
import errno
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import time

from .logitech_capture import RECEIVER_ID
from .receiver_info import attribute, usb_input_path

EVENT = struct.Struct("=8sI")
SETUP = struct.Struct("<BBHHH")
EXPECTED_ENDPOINTS = (0x81, 0x82, 0x83)
GADGETFS_CONTROL_LIMIT = 256
# The probe advertises the generic Linux gadget test identity, with no strings.
TEST_DEVICE = bytes.fromhex("12 01 00 02 00 00 00 40 6b 1d 04 01 03 01 00 00 00 01")


def receiver_layout(descriptors):
    if len(descriptors) < 27 or descriptors[:2] != b"\x12\x01":
        raise ValueError("Incomplete USB device descriptor.")
    config = descriptors[18:27]
    length = int.from_bytes(config[2:4], "little")
    if (descriptors[17] != 1 or config[:2] != b"\x09\x02" or config[4] != 3
            or length != len(descriptors) - 18):
        raise ValueError("Expected one complete receiver configuration with three interfaces.")
    interfaces = {}
    offset = 27
    current = None
    while offset < len(descriptors):
        size = descriptors[offset]
        if size < 2 or offset + size > len(descriptors):
            raise ValueError("Incomplete receiver configuration item.")
        item = descriptors[offset:offset + size]
        offset += size
        if item[1] == 4:
            if size < 9 or item[3] != 0 or item[4:6] != b"\x01\x03" or item[2] in interfaces:
                raise ValueError("Expected three HID interfaces, each with one endpoint and no alternate settings.")
            current = interfaces[item[2]] = {}
        elif current is not None and item[1] == 0x21:
            if size < 9 or item[5:7] != b"\x01\x22":
                raise ValueError("Expected a HID report descriptor on each interface.")
            if "report_length" in current:
                raise ValueError("Unexpected duplicate HID descriptor.")
            current["report_length"] = int.from_bytes(item[7:9], "little")
        elif current is not None and item[1] == 5:
            if ("endpoint" in current or size != 7 or item[3] != 3
                    or not 4 <= int.from_bytes(item[4:6], "little") <= 64 or item[6] == 0):
                raise ValueError("Expected full-speed interrupt endpoints capable of carrying mouse reports.")
            current["endpoint"] = item

    if tuple(sorted(interfaces)) != (0, 1, 2):
        raise ValueError("Expected receiver interfaces 0, 1 and 2.")
    ordered = [interfaces[i] for i in range(3)]
    if any("endpoint" not in entry or "report_length" not in entry for entry in ordered):
        raise ValueError("Receiver endpoint or report length missing.")
    if tuple(entry["endpoint"][2] for entry in ordered) != EXPECTED_ENDPOINTS:
        raise ValueError("Expected interrupt IN endpoints 0x81, 0x82 and 0x83.")
    return ordered


def make_probe_configuration(endpoints, report_length):
    hid_descriptor = struct.pack("<BBHBBBH", 9, 0x21, 0x0111, 0, 1, 0x22, report_length)
    interfaces = b"".join(
        bytes([9, 4, i, 0, 1, 3, 0, 0, 0]) + hid_descriptor + endpoint
        for i, endpoint in enumerate(endpoints)
    )
    config = struct.pack("<BBHBBBBB", 9, 2, 9 + len(interfaces), len(endpoints), 1, 0, 0x80, 50)
    return struct.pack("=I", 0) + config + interfaces + TEST_DEVICE, hid_descriptor


def write_exact(fd, data):
    if os.write(fd, data) != len(data):
        raise OSError(errno.EIO, "GadgetFS returned a short write.")


def stall(fd, direction_in, length):
    try:
        if direction_in:
            os.read(fd, 0)
        elif length == 0:
            os.write(fd, b"")
        else:
            raise ValueError("The host sent an unexpected control OUT payload to the test gadget.")
    except OSError as error:
        if error.errno != errno.EL2HLT:
            raise


def bind_test(gadgetfs, endpoints, report, seconds, udc_class=Path("/sys/class/udc")):
    controllers = list(udc_class.iterdir())
    if len(controllers) != 1:
        raise ValueError("Expected a single USB device controller.")
    controller = gadgetfs / controllers[0].name
    if not controller.exists():
        raise ValueError(f"GadgetFS control node missing at {controller}. Mount GadgetFS first.")
    configuration, hid_descriptor = make_probe_configuration(endpoints, len(report))
    fd = os.open(controller, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    endpoint_fds = []
    requested = set()
    configured = False

    def close_endpoints():
        while endpoint_fds:
            os.close(endpoint_fds.pop())

    try:
        write_exact(fd, configuration)
        print(f"Bound {controller.name} as a generic three-interface HID test device.", flush=True)
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            if not select.select([fd], [], [], remaining)[0]:
                break
            try:
                data, kind = EVENT.unpack(os.read(fd, EVENT.size))
            except OSError as error:
                if error.errno in (errno.EAGAIN, errno.EIDRM):
                    continue
                raise
            if kind == 2:  # DISCONNECT
                close_endpoints()
                requested.clear()
                configured = False
                continue
            if kind != 3:  # SETUP
                continue
            request_type, request, value, index, length = SETUP.unpack(data)
            if request_type == 0 and request == 9 and value in (0, 1):
                close_endpoints()
                if value == 1:
                    for endpoint in endpoints:
                        node = gadgetfs / f"ep{endpoint[2] & 0x0f}in"
                        ep = os.open(node, os.O_RDWR | os.O_CLOEXEC)
                        endpoint_fds.append(ep)
                        write_exact(ep, struct.pack("=I", 1) + endpoint)
                    configured = True
                    print("Host selected configuration 1; interrupt endpoints 81, 82 and 83 enabled.", flush=True)
                else:
                    configured = False
                os.read(fd, 0)
            elif request_type == 0x81 and request == 6 and index < 3 and value in (0x2100, 0x2200):
                write_exact(fd, (report if value == 0x2200 else hid_descriptor)[:length])
                if value == 0x2200:
                    requested.add(index)
                    print(f"Host read the HID report descriptor for interface {index}.", flush=True)
            elif index < 3 and request_type == 0x21 and request == 0x0A and length == 0:
                os.read(fd, 0)  # SET_IDLE
            elif index < 3 and (request_type, request) in ((0x81, 0x0A), (0xA1, 0x02)):
                write_exact(fd, b"\0"[:length])  # GET_INTERFACE or GET_IDLE
            elif request_type == 0xA1 and request == 1 and value == 0x0100 and index < 3:
                write_exact(fd, bytes(4)[:length])  # GET_REPORT for the idle test mouse.
            else:
                stall(fd, bool(request_type & 0x80), length)
        if not configured or requested != {0, 1, 2}:
            raise ValueError(f"Endpoints configured: {configured}. Host read HID interfaces: {sorted(requested)}.")
        print("Host read all three HID report descriptors. The probe did not send any input.", flush=True)
    finally:
        close_endpoints()
        os.close(fd)


def selected_receiver(config, *, discover=False, sys_usb=Path("/sys/bus/usb/devices")):
    def is_receiver(device):
        return tuple(attribute(device / attr).lower() for attr in ("idVendor", "idProduct")) == RECEIVER_ID

    try:
        receiver = json.loads(config.read_text()).get("receiver")
    except FileNotFoundError:
        if not discover:
            raise
        receiver = None
    if receiver:
        _, usb_device = usb_input_path(Path(receiver).resolve().name)
        if usb_device is None or not is_receiver(usb_device):
            raise ValueError("The configured mouse must be connected through the Logitech 046d:c547 receiver.")
    elif discover:
        receivers = [entry for entry in sys_usb.iterdir() if is_receiver(entry)]
        if not receivers:
            raise ValueError("Waiting for a Logitech 046d:c547 receiver on a Pi USB-A port.")
        if len(receivers) > 1:
            raise ValueError("Multiple Logitech 046d:c547 receivers found. Select one in the receiver settings.")
        usb_device = receivers[0].resolve(strict=True)
    else:
        raise ValueError("Select the receiver in bridge settings first.")
    if attribute(usb_device / "speed") != "12":
        raise ValueError("This experiment expects the C547 receiver's full-speed USB connection.")
    return usb_device


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/hwac-pi/settings.json")
    parser.add_argument("--bind-test", action="store_true", help="Connect a generic test gadget; requires an unbound controller")
    parser.add_argument("--gadgetfs", type=Path, default=Path("/run/hwac-gadgetfs"))
    parser.add_argument("--seconds", type=int, choices=range(5, 121), metavar="5-120", default=30)
    args = parser.parse_args()
    try:
        usb_device = selected_receiver(args.config)
        layout = receiver_layout((usb_device / "descriptors").read_bytes())
        for i, interface in enumerate(layout):
            endpoint = interface["endpoint"]
            print(f"Receiver interface {i}: endpoint {endpoint[2]:02x}, {endpoint[6]} ms interval, "
                  f"{interface['report_length']} byte HID report descriptor.")
        if any(item["report_length"] > GADGETFS_CONTROL_LIMIT for item in layout):
            print("The receiver has a report descriptor above GadgetFS's 256 byte control limit.")
            return 1
        if args.bind_test:
            current = Path("/sys/kernel/config/usb_gadget/hwac_mouse/UDC")
            if current.exists() and current.read_text().strip():
                raise ValueError("Stop the current HWAC gadget before binding the probe.")
            report = subprocess.check_output(["bash", str(Path(__file__).with_name("gadget.sh")), "descriptor", "standard"])
            bind_test(args.gadgetfs, [item["endpoint"] for item in layout], report, args.seconds)
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as error:
        print(f"GadgetFS probe failed: {error}", flush=True)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
