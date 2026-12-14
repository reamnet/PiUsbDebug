"""Native report forwarding for the physical C547 receiver."""

import argparse
from contextlib import contextmanager, nullcontext
import errno
import os
from pathlib import Path
from queue import Empty, Full, Queue
import select
import signal
import struct
import subprocess
import threading
import time

from .gadgetfs_probe import (
    EVENT, GADGETFS_CONTROL_LIMIT, SETUP, receiver_layout, selected_receiver, stall, write_exact,
)
from .logitech_capture import REPORT_LENGTHS
from .receiver_info import attribute
from .timing import MotionTiming
from .usb_receiver import PIPE, ReceiverUSB, USBError

RECOVERABLE_EP0_ERRORS = (errno.EAGAIN, errno.EIDRM, errno.EL2HLT)
MOUSE_QUEUE_SIZE = 4


def configuration_blob(descriptors):
    config = bytearray(descriptors[18:])
    # GadgetFS refuses configurations advertising remote wake. The first
    # passthrough test uses the receiver's original full-speed endpoints.
    config[7] &= ~0x20
    return struct.pack("=I", 0) + config + descriptors[:18]


def supported_control(request_type, request, value, index):
    if request_type == 0x80 and request == 6:
        return value >> 8 == 3  # Read the physical device's USB strings.
    if index not in (0, 1, 2):
        return False
    if request_type == 0x81:
        return request == 0x0A or (request == 6 and value >> 8 in (0x21, 0x22, 0x23))
    if request_type == 0xA1:
        return request in (0x01, 0x02, 0x03)  # HID GET_REPORT, GET_IDLE, GET_PROTOCOL.
    if request_type == 0x21:
        return request in (0x09, 0x0A, 0x0B)  # Corresponding HID SET requests.
    return False


def control_read_timed_out(_signal, _frame):
    raise TimeoutError("Windows did not finish the USB control OUT transfer.")


@contextmanager
def control_deadline():
    previous_handler = signal.signal(signal.SIGALRM, control_read_timed_out)
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


def read_out(fd, length):
    try:
        return os.read(fd, length)
    except BlockingIOError:
        # GadgetFS does not expose pending OUT data via poll. Let its read
        # wait queue wake the EP0 thread immediately on transfer completion.
        pass

    try:
        os.set_blocking(fd, True)
        with control_deadline():
            data = os.read(fd, length)
    finally:
        os.set_blocking(fd, False)

    # A replacement SETUP can arrive while GadgetFS is in its blocking read.
    # In event mode a zero-length read returns EINVAL without consuming events.
    # A pending cancellation returns EIDRM instead, so never forward those bytes.
    try:
        os.read(fd, 0)
    except OSError as error:
        if error.errno != errno.EINVAL:
            raise
    else:
        raise OSError(errno.EIDRM, "GadgetFS did not return to event mode after the control read.")
    return data


def setup_details(setup):
    request_type, request, value, index, length = setup
    return f"{request_type:02x}/{request:02x}, value {value:04x}, index {index}, {length} bytes"


def hidpp_trace(label, report):
    if not report or len(report) != REPORT_LENGTHS.get(report[0]):
        return
    # Feature/function and software ID identify replies without logging report
    # parameters or payloads from the mouse and keyboard endpoints.
    _, slot, feature, function = report[:4]
    error = ""
    if label == "HID++ reply forwarded" and feature in (0x8F, 0xFF):
        feature, function = report[3:5]
        error = f", error {report[5]:02x}"
    elif not function & 0x0F:
        return  # Unsolicited notification.
    print(f"{label}: slot {slot:02x}, feature {feature:02x}, "
          f"function {function >> 4:x}, software ID {function & 0x0f:x}{error}.", flush=True)


def forward_control(usb, fd, setup, trace=False, *, read_payload=read_out, repeat=None):
    request_type, request, value, index, length = setup
    incoming = bool(request_type & 0x80)
    if request_type == 0x01 and request == 0x0B and index < 3 and value == 0 and length == 0:
        os.read(fd, 0)  # The validated receiver configuration has only alternate setting zero.
        return
    if length > GADGETFS_CONTROL_LIMIT or not supported_control(request_type, request, value, index):
        print(f"Unforwarded setup {setup_details(setup)}.", flush=True)
        if length and not incoming:
            read_payload(fd, length)
        else:
            stall(fd, incoming, length)
        return

    # For OUT transfers that carry data, GadgetFS receives the payload before
    # relaying the result to userspace and cannot propagate an upstream stall.
    if incoming:
        data = length
    else:
        data = read_payload(fd, length) if length else b""
        if len(data) != length:
            report_id = value & 0xff
            # Windows can end an OUT transaction early. Relay a complete,
            # correctly identified HID++ report without padding it.
            complete_report = (
                request_type == 0x21 and request == 0x09 and index == 2
                and value >> 8 in (2, 3) and data and data[0] == report_id
                and len(data) == REPORT_LENGTHS.get(report_id)
            )
            if not complete_report:
                print(f"Skipped short OUT setup {setup_details(setup)}: "
                      f"GadgetFS supplied {len(data)} bytes.", flush=True)
                return
            print(f"Forwarding complete {len(data)}-byte HID++ report for short OUT setup "
                  f"{setup_details(setup)}.", flush=True)
    if repeat is not None and setup == (0x21, 0x0B, 0, 0, 0):
        repeat.report_protocol = False  # Boot protocol uses a different packet layout.
    try:
        reply = usb.control(request_type, request, value, index, data)
    except USBError as error:
        if error.code == PIPE and setup == (0x21, 0x0A, 0, 2, 0):
            # Windows sends SET_IDLE(0) while opening the vendor HID interface.
            # This receiver stalls it and already reports on change.
            os.read(fd, 0)
            print("Acknowledged SET_IDLE(0) locally on vendor HID interface 2.", flush=True)
            return
        print(f"{error} Setup {setup_details(setup)}.", flush=True)
        if incoming or not length:
            stall(fd, incoming, length)
        return
    if repeat is not None and setup == (0x21, 0x0B, 1, 0, 0):
        repeat.report_protocol = True
    if incoming:
        write_exact(fd, reply)
        if request_type == 0x81 and request == 6 and value >> 8 == 0x22:
            print(f"Forwarded the physical receiver's HID report descriptor for interface {index}.", flush=True)
    elif not length:
        os.read(fd, 0)
    elif trace and request_type == 0x21 and request == 0x09 and index == 2:
        hidpp_trace("HID++ write accepted by receiver", data)


def relay_interrupt(usb, endpoint, fd, stop, counts, trace=False, repeat=None):
    address = endpoint[2]
    packet_size = int.from_bytes(endpoint[4:6], "little")
    vendor_trigger = repeat if address == 0x83 else None
    try:
        while not stop.is_set():
            report = usb.interrupt_in(address, packet_size)
            if report is not None and not stop.is_set():
                counts[0] += 1
                if vendor_trigger is not None:
                    report = vendor_trigger.vendor_report(report)
                write_exact(fd, report)
                counts[1] += 1
                if trace and address == 0x83:
                    hidpp_trace("HID++ reply forwarded", report)
    except (OSError, USBError) as error:
        if not stop.is_set():
            print(f"Endpoint {address:02x} stopped: {error}", flush=True)
            stop.set()


def relay_mapped_mouse(usb, endpoint, fd, stop, counts, repeat):
    address = endpoint[2]
    packet_size = int.from_bytes(endpoint[4:6], "little")
    pending = Queue(maxsize=MOUSE_QUEUE_SIZE)
    timing = MotionTiming()
    debug = getattr(repeat.state, "motion_debug", None)
    queue_waits = 0
    repeat.state.native_timing = timing
    repeat.state.report_counts = counts

    def receive():
        nonlocal queue_waits
        try:
            while not stop.is_set():
                packet = usb.interrupt_in(address, packet_size)
                if packet is None or stop.is_set():
                    continue
                now = time.monotonic()
                timing.received(now, now, False)
                counts[0] += 1
                item = (packet, now)
                try:
                    pending.put_nowait(item)
                except Full:
                    queue_waits += 1
                    repeat.state.queue_waits = queue_waits
                    if debug is not None and debug.active is not None:
                        debug.queue_wait(now)
                    # Bound the backlog while retaining every report in order.
                    while not stop.is_set():
                        try:
                            pending.put(item, timeout=0.02)
                        except Full:
                            continue
                        break
        except (OSError, USBError) as error:
            if not stop.is_set():
                print(f"Mouse receiver read stopped: {error}", flush=True)
                stop.set()

    # The receiver can poll even while a previous report waits for a desktop
    # USB transaction. A short queue wait drives the macro's idle deadlines.
    reader = threading.Thread(target=receive, name="native-mouse-receiver", daemon=True)
    reader.start()
    try:
        while not stop.is_set():
            try:
                packet, received_at = pending.get(timeout=0.002)
            except Empty:
                packet = received_at = None
            if stop.is_set():
                break
            receiver_packet, report_protocol = packet, repeat.report_protocol
            now = time.monotonic()
            capture = debug.active if debug is not None else None
            capturing = capture is not None and capture.start <= now < capture.end
            packet, generated = repeat.mouse_reports(packet, now)
            if packet is not None:
                submitted_at = time.monotonic()
                write_exact(fd, packet)
                completed_at = time.monotonic()
                timing.submit_delays.append(submitted_at - received_at)
                timing.gadget_delays.append(completed_at - submitted_at)
                counts[1] += 1
                if capturing:
                    debug.record(receiver_packet, packet, received_at, submitted_at, completed_at, report_protocol)
            if generated is not None and not stop.is_set():
                if capturing:
                    submitted_at = time.monotonic()
                write_exact(fd, generated)
                counts[1] += 1
                if capturing:
                    debug.record(None, generated, None, submitted_at, time.monotonic(), report_protocol)
    except OSError as error:
        if not stop.is_set():
            print(f"Mouse desktop write stopped: {error}", flush=True)
            stop.set()
    finally:
        stop.set()
        reader.join()
        print(f"Mouse report queue waits: {queue_waits}.", flush=True)
        for label, samples in (
            ("Receiver report interval", timing.intervals),
            ("Receiver read to desktop submit", timing.submit_delays),
            ("Desktop write duration", timing.gadget_delays),
        ):
            print(timing.describe(label, samples), flush=True)


def start_interrupt_relays(usb, layout, endpoints, stop, threads, report_counts, trace, repeat=None):
    # The timer interrupts only the main control reader. New threads
    # inherit this blocked mask for SIGALRM.
    previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
    try:
        for interface, fd in zip(layout, endpoints):
            endpoint = interface["endpoint"]
            counts = report_counts.setdefault(endpoint[2], [0, 0])
            args = (usb, endpoint, fd, stop, counts)
            if repeat is not None and endpoint[2] == 0x81:
                thread = threading.Thread(target=relay_mapped_mouse, args=(*args, repeat), daemon=True)
            else:
                thread = threading.Thread(target=relay_interrupt, args=(*args, trace, repeat), daemon=True)
            thread.start()
            threads.append(thread)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)


def print_report_counts(report_counts):
    for address, (received, forwarded) in sorted(report_counts.items()):
        print(f"Endpoint {address:02x}: {received} reports read, {forwarded} writes completed.", flush=True)


def passthrough(gadgetfs, controller, descriptors, layout, usb, seconds, trace=False):
    stop = threading.Event()
    ep0 = os.open(gadgetfs / controller, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    endpoints = []
    threads = []
    report_counts = {}
    try:
        write_exact(ep0, configuration_blob(descriptors))
        print(f"Native receiver experiment active for {seconds:g} seconds. Ctrl+C stops it.", flush=True)
        deadline = time.monotonic() + seconds
        while not stop.is_set() and (remaining := deadline - time.monotonic()) > 0:
            if not select.select([ep0], [], [], min(remaining, 0.1))[0]:
                continue
            try:
                data, kind = EVENT.unpack(os.read(ep0, EVENT.size))
            except OSError as error:
                if error.errno in RECOVERABLE_EP0_ERRORS:
                    if error.errno == errno.EL2HLT:
                        print("GadgetFS halted a control transaction while waiting for events. Continuing.", flush=True)
                    continue
                raise
            if kind == 2:  # DISCONNECT
                print("Desktop USB disconnected. Stopping the experiment.", flush=True)
                break
            if kind != 3:  # SETUP
                continue
            setup = SETUP.unpack(data)
            if setup[:2] != (0, 9):  # Other than SET_CONFIGURATION.
                try:
                    forward_control(usb, ep0, setup, trace)
                except OSError as error:
                    if error.errno not in RECOVERABLE_EP0_ERRORS and not isinstance(error, TimeoutError):
                        raise
                    print(f"GadgetFS interrupted setup {setup_details(setup)} ({error}). Continuing.", flush=True)
                continue
            if not endpoints and setup[2] == 0:
                os.read(ep0, 0)
                continue
            if endpoints or setup[2] != descriptors[23]:
                os.read(ep0, 0)
                print("Desktop changed USB configuration. Restart the experiment to reconnect.", flush=True)
                break
            for interface in layout:
                endpoint = interface["endpoint"]
                node = gadgetfs / f"ep{endpoint[2] & 0x0f}in"
                ep = os.open(node, os.O_RDWR | os.O_CLOEXEC)
                endpoints.append(ep)
                write_exact(ep, struct.pack("=I", 1) + endpoint)
            os.read(ep0, 0)
            start_interrupt_relays(usb, layout, endpoints, stop, threads, report_counts, trace)
            print("Windows configured the receiver; forwarding interrupt input on 81, 82 and 83.", flush=True)
        if stop.is_set():
            raise OSError("An interrupt relay stopped. See the endpoint error above.")
        if not threads:
            raise ValueError("Windows never selected the receiver configuration.")
    finally:
        stop.set()
        # Unbind before joining so a pending USB gadget endpoint write can finish.
        os.close(ep0)
        for thread in threads:
            thread.join(timeout=2)
        for fd in endpoints:
            os.close(fd)
        print_report_counts(report_counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/hwac-pi/settings.json")
    parser.add_argument("--gadgetfs", type=Path, default=Path("/run/hwac-gadgetfs"))
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--seconds", type=int, choices=range(5, 181), metavar="5-180", default=90)
    duration.add_argument("--forever", action="store_true", help="Run FunctionFS without a time limit")
    parser.add_argument("--connect", action="store_true", help="Claim the receiver and attach it to Windows")
    parser.add_argument("--backend", choices=("gadgetfs", "functionfs"), default="gadgetfs")
    parser.add_argument("--desktop-usb", choices=("full-speed", "high-speed"),
                        help="Desktop USB speed limit. Defaults to high-speed (125 µs mouse polling) in the "
                             "boot service and full-speed in manual tests")
    parser.add_argument("--trace-hidpp", action="store_true", help="Log vendor command and reply headers without payloads")
    parser.add_argument("--enable-mappings", action="store_true", help="Enable the FunctionFS native repeat settings page")
    parser.add_argument("--port", type=int, choices=range(1, 65536), metavar="PORT", default=8765,
                        help="Port for the native settings dashboard")
    parser.add_argument("--listen", default="127.0.0.1",
                        help="Web bind address. Use 0.0.0.0 for network access with a generated password")
    args = parser.parse_args()
    if args.enable_mappings and (not args.connect or args.backend != "functionfs"):
        parser.error("--enable-mappings requires --backend functionfs and --connect")
    if args.forever and (not args.connect or args.backend != "functionfs"):
        parser.error("--forever requires --backend functionfs and --connect")
    managed = args.forever and args.enable_mappings
    if args.desktop_usb is None:
        args.desktop_usb = "high-speed" if managed else "full-speed"
    if args.desktop_usb == "high-speed" and (not args.connect or args.backend != "functionfs"):
        parser.error("--desktop-usb high-speed requires --backend functionfs and --connect")
    if managed:
        from .mouse_runtime import run_managed

        try:
            return run_managed(args, run_native)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(f"Mouse bridge stopped: {error}", flush=True)
            return 1
    return run_native(args)


def run_native(args, *, menu=None):
    try:
        device = selected_receiver(args.config, discover=True)
        descriptors = (device / "descriptors").read_bytes()
        layout = receiver_layout(descriptors)
        if any(item["report_length"] > GADGETFS_CONTROL_LIMIT for item in layout):
            raise ValueError("A receiver report descriptor exceeds this experiment's control transfer limit.")
        controllers = list(Path("/sys/class/udc").iterdir())
        if len(controllers) != 1:
            raise ValueError("Expected one USB device controller.")
        if args.connect:
            active = Path("/sys/kernel/config/usb_gadget/hwac_mouse/UDC")
            if active.exists() and active.read_text().strip():
                raise ValueError("Stop the regular HWAC gadget before connecting the native receiver.")
            if args.backend == "gadgetfs":
                mounted = subprocess.check_output(
                    ["findmnt", "-n", "-o", "FSTYPE", "--mountpoint", str(args.gadgetfs)], text=True
                ).strip()
                if mounted != "gadgetfs":
                    raise ValueError("Mount GadgetFS at the specified path first.")
        with ReceiverUSB(int(attribute(device / "busnum")), int(attribute(device / "devnum"))) as usb:
            # Verify the still-connected device before claiming its interfaces.
            if usb.control(0x80, 6, 0x0100, 0, 18) != descriptors[:18]:
                raise ValueError("The receiver changed during discovery. Reconnect it and retry.")
            if not args.connect:
                print("Physical C547 receiver and its three interface descriptors verified. No interfaces claimed.")
                return 0
            usb.claim(range(3))
            if args.backend == "functionfs":
                from .functionfs_passthrough import passthrough_functionfs
                mapping = nullcontext()
                if args.enable_mappings:
                    from .native_mouse import mouse_report
                    from .native_repeat import repeat_settings

                    length = layout[0]["report_length"]
                    report_descriptor = usb.control(0x81, 6, 0x2200, 0, length)
                    if len(report_descriptor) != length:
                        raise ValueError("The receiver returned an incomplete mouse HID report descriptor.")
                    packet_size = int.from_bytes(layout[0]["endpoint"][4:6], "little")
                    mouse = mouse_report(report_descriptor, packet_size)
                    print(f"Native mouse report {mouse.report_id}, {mouse.length} bytes, "
                          f"buttons {', '.join(mouse.buttons)}.", flush=True)
                    mapping = repeat_settings(args.config.with_suffix(".native-repeat.json"), args.port, mouse,
                                              listen=args.listen, menu=menu)
                with mapping as repeat:
                    seconds = None if args.forever else args.seconds
                    passthrough_functionfs(controllers[0].name, descriptors, layout, usb, seconds,
                                           args.trace_hidpp, repeat, shutdown=menu.stop if menu else None,
                                           desktop_usb=args.desktop_usb)
            else:
                passthrough(args.gadgetfs, controllers[0].name, descriptors, layout, usb, args.seconds, args.trace_hidpp)
    except KeyboardInterrupt:
        return 0
    except (OSError, USBError, ValueError, struct.error, subprocess.CalledProcessError) as error:
        print(f"Native passthrough stopped: {error}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
