"""FunctionFS backend for the C547 native relay."""

from contextlib import ExitStack
import errno
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import tempfile
import threading
import time

from .gadgetfs_probe import SETUP, write_exact
from .native_passthrough import (
    RECOVERABLE_EP0_ERRORS, control_deadline, forward_control, print_report_counts, setup_details,
    start_interrupt_relays,
)

GADGET_NAME = "hwac_native"
FUNCTIONFS_EVENT = struct.Struct("<8sB3x")
FUNCTIONFS_UNBIND, FUNCTIONFS_ENABLE, FUNCTIONFS_DISABLE, FUNCTIONFS_SETUP = 1, 2, 3, 4


def function_descriptors(descriptors, get_string, language):
    body = bytearray(descriptors[27:])
    index = count = 0
    strings = {}
    while index < len(body):
        length, kind = body[index:index + 2]
        if kind == 4 and body[index + 8]:
            physical_id = body[index + 8]
            if physical_id not in strings:
                strings[physical_id] = (len(strings) + 1, get_string(physical_id))
            body[index + 8] = strings[physical_id][0]
        count += 1
        index += length

    # FunctionFS v2 descriptors, full-speed only.
    descriptor_blob = struct.pack("<IIII", 3, 16 + len(body), 1, count) + body
    if not strings:
        return descriptor_blob, struct.pack("<IIII", 2, 16, 0, 0)
    translated = b"".join(text.encode("utf-8") + b"\0" for _, text in strings.values())
    return descriptor_blob, struct.pack("<IIIIH", 2, 18 + len(translated), len(strings), 1, language) + translated


def usb_string_language(usb):
    descriptor = usb.control(0x80, 6, 0x0300, 0, 255)
    if len(descriptor) < 4 or descriptor[1] != 3:
        raise ValueError("The receiver returned an incomplete USB language descriptor.")
    return int.from_bytes(descriptor[2:4], "little")


def read_usb_string(usb, index, language):
    descriptor = usb.control(0x80, 6, 0x0300 | index, language, 255)
    if len(descriptor) < 2 or descriptor[1] != 3 or descriptor[0] != len(descriptor):
        raise ValueError(f"The receiver returned an incomplete USB string descriptor {index}.")
    text = descriptor[2:].decode("utf-16-le")
    if "\0" in text:
        raise ValueError(f"The receiver returned a USB string descriptor {index} containing a null.")
    return text


def setup_gadget(root, descriptors, get_string, language, stack):
    def directory(path):
        path.mkdir()
        stack.callback(path.rmdir)
        return path

    directory(root)
    (root / "max_speed").write_text("full-speed\n")
    attributes = (
        ("bcdUSB", 2, 2), ("bDeviceClass", 4, 1), ("bDeviceSubClass", 5, 1),
        ("bDeviceProtocol", 6, 1), ("bMaxPacketSize0", 7, 1), ("idVendor", 8, 2),
        ("idProduct", 10, 2), ("bcdDevice", 12, 2),
    )
    for name, offset, size in attributes:
        value = int.from_bytes(descriptors[offset:offset + size], "little")
        (root / name).write_text(f"{value:#x}\n")
    if any(descriptors[14:17]):
        language_dir = directory(root / "strings" / f"0x{language:x}")
        for offset, name in enumerate(("manufacturer", "product", "serialnumber"), 14):
            if descriptors[offset]:
                (language_dir / name).write_text(get_string(descriptors[offset]) + "\n")
    config = directory(root / "configs" / f"c.{descriptors[23]}")
    (config / "bmAttributes").write_text(f"{descriptors[25] & ~0x20:#x}\n")
    (config / "MaxPower").write_text(f"{2 * descriptors[26]}\n")
    if descriptors[24]:
        config_strings = directory(config / "strings" / f"0x{language:x}")
        (config_strings / "configuration").write_text(get_string(descriptors[24]) + "\n")
    return config, directory(root / "functions" / f"ffs.{GADGET_NAME}")


def run_functionfs(ep0, endpoints, layout, usb, seconds, trace, stop, threads, report_counts, repeat=None,
                   *, shutdown):
    deadline = None if seconds is None else time.monotonic() + seconds
    while not (stop.is_set() or shutdown.is_set()):
        wait = 0.1 if deadline is None else min(deadline - time.monotonic(), 0.1)
        if wait <= 0:
            break
        if not select.select([ep0], [], [], wait)[0] or shutdown.is_set():
            continue
        try:
            data, kind = FUNCTIONFS_EVENT.unpack(os.read(ep0, FUNCTIONFS_EVENT.size))
        except OSError as error:
            if error.errno in RECOVERABLE_EP0_ERRORS:
                continue
            raise
        if kind == FUNCTIONFS_ENABLE and not threads:
            start_interrupt_relays(usb, layout, endpoints, stop, threads, report_counts, trace, repeat)
            print("Windows enabled the FunctionFS receiver interfaces.", flush=True)
        elif kind in (FUNCTIONFS_DISABLE, FUNCTIONFS_UNBIND) and threads:
            print("Windows disabled the receiver interfaces. Disconnecting the relay.", flush=True)
            break
        elif kind == FUNCTIONFS_SETUP:
            setup = SETUP.unpack(data)
            try:
                # FunctionFS queues the OUT DATA transaction on this read.
                # GadgetFS prequeues it independently of userspace.
                with control_deadline():
                    forward_control(usb, ep0, setup, trace, read_payload=os.read, repeat=repeat)
            except OSError as error:
                if error.errno not in (*RECOVERABLE_EP0_ERRORS, errno.ECONNRESET) and not isinstance(error, TimeoutError):
                    raise
                print(f"FunctionFS interrupted setup {setup_details(setup)} ({error}). Continuing.", flush=True)
    if shutdown.is_set():
        return
    if stop.is_set():
        raise OSError("An interrupt relay stopped. See the endpoint error above.")
    if not threads:
        raise ValueError("Windows never enabled the FunctionFS receiver interfaces.")


def passthrough_functionfs(controller, descriptors, layout, usb, seconds, trace, repeat=None, *, shutdown=None):
    # Zero string indices are valid. Most physical C547 receivers have a name.
    string_indices = any(descriptors[14:17]) or descriptors[24]
    body = descriptors[27:]
    index = 0
    while index < len(body):
        if body[index + 1] == 4 and body[index + 8]:
            string_indices = True
        index += body[index]
    language = usb_string_language(usb) if string_indices else 0x0409
    strings = {}

    def get_string(index):
        if index not in strings:
            strings[index] = read_usb_string(usb, index, language)
        return strings[index]

    blob, string_blob = function_descriptors(descriptors, get_string, language)
    root = Path("/sys/kernel/config/usb_gadget") / GADGET_NAME
    stop = threading.Event()
    shutdown = shutdown if shutdown is not None else threading.Event()
    threads = []
    report_counts = {}

    def request_shutdown(_signum, _frame):
        shutdown.set()

    with ExitStack() as stack:
        # Let systemd and Ctrl+C request cleanup without interrupting setup or teardown.
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous = signal.signal(signum, request_shutdown)
            stack.callback(signal.signal, signum, previous)
        config, function = setup_gadget(root, descriptors, get_string, language, stack)
        mount = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="hwac-functionfs-", dir="/run")))
        subprocess.run(["mount", "-t", "functionfs", GADGET_NAME, str(mount)], check=True)
        stack.callback(subprocess.run, ["umount", str(mount)], check=True)
        ep0 = os.open(mount / "ep0", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        stack.callback(os.close, ep0)
        write_exact(ep0, blob)
        write_exact(ep0, string_blob)
        link = config / function.name
        link.symlink_to(function)
        stack.callback(link.unlink)
        endpoints = []
        for i in range(1, len(layout) + 1):
            fd = os.open(mount / f"ep{i}", os.O_WRONLY | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            endpoints.append(fd)
        (root / "UDC").write_text(controller + "\n")
        try:
            duration = "without a time limit" if seconds is None else f"for {seconds:g} seconds"
            print(f"FunctionFS native receiver relay active {duration}. Ctrl+C stops it.", flush=True)
            run_functionfs(ep0, endpoints, layout, usb, seconds, trace, stop, threads, report_counts, repeat,
                           shutdown=shutdown)
        finally:
            stop.set()
            (root / "UDC").write_text("\n")
            for thread in threads:
                thread.join(timeout=2)
            print_report_counts(report_counts)
