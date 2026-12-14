import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from . import functionfs_passthrough as backend
from .gadgetfs_probe import make_probe_configuration, receiver_layout

ENDPOINTS = [
    bytes((7, 5, address, 3, size, 0, 1))
    for address, size in zip((0x81, 0x82, 0x83), (8, 8, 32))
]


def descriptors_with_interface_strings():
    probe, _ = make_probe_configuration(ENDPOINTS, 54)
    data = bytearray(probe[-18:] + probe[4:-18])
    data[35] = 6  # iInterface on interface 0.
    data[85] = 9  # iInterface on interface 2.
    return bytes(data)


class FunctionFSPassthroughTests(unittest.TestCase):
    def test_ffs_blob_keeps_three_hid_interfaces_and_maps_usb_strings(self):
        actual = descriptors_with_interface_strings()
        strings = {6: "Mouse", 9: "Management"}
        desc, text = backend.function_descriptors(actual, strings.__getitem__, 0x409)
        self.assertEqual(struct.unpack("<IIII", desc[:16]), (3, len(desc), 1, 9))
        self.assertEqual([desc[24], desc[49], desc[74]], [1, 0, 2])
        self.assertEqual(struct.unpack("<IIIIH", text[:18]), (2, len(text), 2, 1, 0x409))
        self.assertEqual(text[18:], b"Mouse\0Management\0")
        native = actual[:27] + desc[16:]
        self.assertEqual([entry["endpoint"] for entry in receiver_layout(native)], ENDPOINTS)

    def test_high_speed_shortens_only_mouse_polling_and_retains_full_speed_fallback(self):
        actual = descriptors_with_interface_strings()
        strings = {6: "Mouse", 9: "Management"}
        legacy, legacy_strings = backend.function_descriptors(actual, strings.__getitem__, 0x409)
        dual, dual_strings = backend.function_descriptors(actual, strings.__getitem__, 0x409, high_speed=True)
        body_length = len(legacy) - 16
        self.assertEqual(struct.unpack("<IIIII", dual[:20]), (3, len(dual), 3, 9, 9))
        self.assertEqual(dual[20:20 + body_length], legacy[16:])
        self.assertEqual(dual_strings, legacy_strings)
        expected = bytearray(legacy[16:])
        for descriptor, interval in zip(ENDPOINTS, (1, 4, 4)):
            expected[expected.index(descriptor) + 6] = interval
        self.assertEqual(dual[20 + body_length:], expected)

    def test_diagnostics_record_negotiated_usb_speed_on_enable(self):
        enable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_ENABLE)
        disable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_DISABLE)
        layout = receiver_layout(descriptors_with_interface_strings())
        with TemporaryDirectory() as directory:
            speed_path = Path(directory) / "current_speed"
            for negotiated, interval in (("high-speed", 125), ("full-speed", 1000), ("unknown", None)):
                with self.subTest(negotiated=negotiated):
                    speed_path.write_text(negotiated + "\n")
                    repeat = SimpleNamespace(state=SimpleNamespace())
                    threads = []
                    with (
                        patch.object(backend.os, "read", side_effect=(enable, disable)),
                        patch.object(backend.select, "select", return_value=([9], [], [])),
                        patch.object(backend, "start_interrupt_relays", side_effect=lambda *args: threads.append(Mock())),
                    ):
                        backend.run_functionfs(9, [10, 11, 12], layout, Mock(), 5, False, threading.Event(), threads,
                                               {}, repeat, shutdown=threading.Event(), current_speed_path=speed_path,
                                               desktop_usb="high-speed")
                    self.assertEqual(repeat.state.desktop_usb, {"requested": "high-speed", "negotiated": negotiated,
                                                               "poll_us": interval})

    def test_functionfs_reads_a_seven_byte_control_write_then_forwards_it(self):
        actual = descriptors_with_interface_strings()
        payload = bytes.fromhex("10 01 00 1f 00 00 00")
        usb = Mock()
        enable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_ENABLE)
        setup = backend.FUNCTIONFS_EVENT.pack(backend.SETUP.pack(0x21, 9, 0x0210, 2, 7), backend.FUNCTIONFS_SETUP)
        disable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_DISABLE)
        threads = []
        started = Mock()
        with (
            patch.object(backend.os, "read", side_effect=(enable, setup, payload, disable)) as read,
            patch.object(backend.select, "select", return_value=([9], [], [])),
            patch.object(backend, "start_interrupt_relays", side_effect=lambda *args: threads.append(started)),
        ):
            backend.run_functionfs(9, [10, 11, 12], receiver_layout(actual), usb, 5, False,
                                   threading.Event(), threads, {}, shutdown=threading.Event())
        self.assertEqual([call.args for call in read.call_args_list], [(9, 12), (9, 12), (9, 7), (9, 12)])
        usb.control.assert_called_once_with(0x21, 9, 0x0210, 2, payload)

    def test_continuous_relay_waits_for_windows_then_exits_on_disconnect(self):
        enable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_ENABLE)
        disable = backend.FUNCTIONFS_EVENT.pack(bytes(8), backend.FUNCTIONFS_DISABLE)
        layout = receiver_layout(descriptors_with_interface_strings())
        threads = []
        with (
            patch.object(backend.time, "monotonic") as clock,
            patch.object(backend.os, "read", side_effect=(enable, disable)),
            patch.object(backend.select, "select", side_effect=[([], [], [])] * 3 + [([9], [], [])] * 2) as select,
            patch.object(backend, "start_interrupt_relays", side_effect=lambda *args: threads.append(Mock())) as start,
        ):
            backend.run_functionfs(9, [10, 11, 12], layout, Mock(), None, False, threading.Event(), threads,
                                   {}, shutdown=threading.Event())
        clock.assert_not_called()
        start.assert_called_once()
        self.assertEqual([call.args[-1] for call in select.call_args_list], [0.1] * 5)

    def test_continuous_relay_can_shut_down_before_windows_connects(self):
        shutdown = threading.Event()

        def request_stop(*_args):
            shutdown.set()
            return [9], [], []

        layout = receiver_layout(descriptors_with_interface_strings())
        with (
            patch.object(backend.select, "select", side_effect=request_stop),
            patch.object(backend.os, "read") as read,
        ):
            backend.run_functionfs(9, [10, 11, 12], layout, Mock(), None, False, threading.Event(), [], {},
                                   shutdown=shutdown)
        read.assert_not_called()

    def test_string_descriptor_reads_real_utf16_and_rejects_invalid_length(self):
        usb = Mock()
        usb.control.side_effect = (b"\x04\x03\x09\x04", b"\x06\x03A\x00B\x00", b"\x06\x03A\x00")
        language = backend.usb_string_language(usb)
        self.assertEqual(language, 0x409)
        self.assertEqual(backend.read_usb_string(usb, 2, language), "AB")
        with self.assertRaises(ValueError):
            backend.read_usb_string(usb, 2, language)


if __name__ == "__main__":
    unittest.main()
