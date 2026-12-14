import errno
import os
import signal
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from . import native_passthrough as native
from .gadgetfs_probe import make_probe_configuration, receiver_layout

ENDPOINTS = [bytes((7, 5, address, 3, size, 0, 1)) for address, size in zip((0x81, 0x82, 0x83), (8, 8, 32))]
GENERIC_PROBE, _ = make_probe_configuration(ENDPOINTS, 54)


def receiver_descriptors():
    device = bytearray(GENERIC_PROBE[-18:])
    device[8:12] = bytes.fromhex("6d 04 47 c5")
    configuration = bytearray(GENERIC_PROBE[4:-18])
    configuration[7] = 0xA0
    return bytes(device + configuration)


class NativePassthroughTests(unittest.TestCase):
    def test_boot_relay_defaults_to_high_speed_and_accepts_full_speed_override(self):
        boot_args = ["native_passthrough", "--backend", "functionfs", "--connect", "--forever", "--enable-mappings"]
        for flags, speed in (([], "high-speed"), (["--desktop-usb", "full-speed"], "full-speed")):
            with (
                self.subTest(speed=speed),
                patch("sys.argv", boot_args + flags),
                patch("pi_bridge.mouse_runtime.run_managed", return_value=0) as managed,
            ):
                self.assertEqual(native.main(), 0)
                self.assertEqual(managed.call_args.args[0].desktop_usb, speed)

    def test_timed_relays_keep_the_full_speed_default(self):
        for flags in (["--enable-mappings", "--backend", "functionfs"], []):
            with (
                self.subTest(flags=flags),
                patch("sys.argv", ["native_passthrough", "--connect", "--seconds", "10", *flags]),
                patch.object(native, "run_native", return_value=0) as run,
            ):
                self.assertEqual(native.main(), 0)
                self.assertEqual(run.call_args.args[0].desktop_usb, "full-speed")

    def test_gadget_configuration_keeps_the_attached_receivers_device_and_endpoint_descriptors(self):
        actual = receiver_descriptors()
        result = native.configuration_blob(actual)
        self.assertEqual(result[-18:], actual[:18])
        self.assertEqual(result[:4], bytes(4))
        self.assertEqual(result[11], 0x80)
        self.assertEqual(result[12:-18], actual[26:])
        self.assertEqual([item["endpoint"] for item in receiver_layout(actual)], ENDPOINTS)

    def test_control_payload_and_get_report_reply_are_relayed_verbatim(self):
        usb = Mock()
        payload = bytes.fromhex("11 01 0c 10") + bytes(16)
        with patch.object(native.os, "read", return_value=payload):
            native.forward_control(usb, 9, (0x21, 0x09, 0x0211, 2, 20))
        usb.control.assert_called_once_with(0x21, 0x09, 0x0211, 2, payload)
        usb.reset_mock()
        usb.control.return_value = payload
        with patch.object(native, "write_exact") as write:
            native.forward_control(usb, 9, (0xA1, 0x01, 0x0311, 2, 20))
        usb.control.assert_called_once_with(0xA1, 0x01, 0x0311, 2, 20)
        write.assert_called_once_with(9, payload)

    def test_standard_device_writes_are_not_forwarded(self):
        usb = Mock()
        with patch.object(native, "stall") as stall:
            native.forward_control(usb, 9, (0x00, 0x05, 0, 0, 0))
        usb.control.assert_not_called()
        stall.assert_called_once_with(9, False, 0)

    def test_vendor_set_idle_stall_is_acknowledged_without_suppressing_other_stalls(self):
        usb = Mock()
        usb.control.side_effect = native.USBError("Receiver USB control transfer", native.PIPE)
        with patch.object(native.os, "read", return_value=b"") as read, patch.object(native, "stall") as stall:
            native.forward_control(usb, 9, (0x21, 0x0A, 0, 2, 0))
            read.assert_called_once_with(9, 0)
            stall.assert_not_called()
            native.forward_control(usb, 9, (0x21, 0x0A, 0, 1, 0))
            stall.assert_called_once_with(9, False, 0)

    def test_short_out_payload_is_skipped_without_ending_the_relay(self):
        usb = Mock()
        with patch.object(native.os, "read", return_value=b"\x11\x01"):
            native.forward_control(usb, 9, (0x21, 0x09, 0x0211, 2, 20))
        usb.control.assert_not_called()

    def test_complete_hidpp_report_in_short_out_transfer_is_forwarded_as_received(self):
        usb = Mock()
        payload = bytes.fromhex("10 01 0c 10 00 00 00")
        with patch.object(native.os, "read", return_value=payload):
            native.forward_control(usb, 9, (0x21, 0x09, 0x0210, 2, 20))
        usb.control.assert_called_once_with(0x21, 0x09, 0x0210, 2, payload)

    def test_control_out_waits_on_the_kernel_and_preserves_the_next_event(self):
        with (
            patch.object(native.os, "read", side_effect=(
                BlockingIOError(), b"report", OSError(errno.EINVAL, "GadgetFS event mode"),
            )) as read,
            patch.object(native.os, "set_blocking") as blocking,
            patch.object(native.signal, "setitimer") as timer,
        ):
            self.assertEqual(native.read_out(9, 6), b"report")
        self.assertEqual([call.args for call in read.call_args_list], [(9, 6), (9, 6), (9, 0)])
        self.assertEqual([call.args for call in blocking.call_args_list], [(9, True), (9, False)])
        self.assertEqual([call.args for call in timer.call_args_list], [(signal.ITIMER_REAL, 0.5), (signal.ITIMER_REAL, 0)])

    def test_control_out_discards_bytes_if_replaced_while_waiting(self):
        with (
            patch.object(native.os, "read", side_effect=(
                BlockingIOError(), b"unverified", OSError(errno.EIDRM, "Replaced SETUP"),
            )),
            patch.object(native.os, "set_blocking"),
        ):
            with self.assertRaises(OSError) as caught:
                native.read_out(9, 10)
        self.assertEqual(caught.exception.errno, errno.EIDRM)

    def test_control_out_timeout_interrupts_kernel_read_and_restores_nonblocking_fd(self):
        fd, writer = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        previous_handler = signal.getsignal(signal.SIGALRM)
        try:
            with self.assertRaisesRegex(TimeoutError, "control OUT transfer"):
                native.read_out(fd, 7)
            self.assertFalse(os.get_blocking(fd))
            self.assertEqual(signal.getsignal(signal.SIGALRM), previous_handler)
        finally:
            os.close(fd)
            os.close(writer)

    def test_trace_reports_an_accepted_hidpp_write_and_forwarded_reply_without_payloads(self):
        usb = Mock()
        payload = bytes.fromhex("11 01 0f 31 53 65 63 72 65 74") + bytes(10)
        reply = bytes.fromhex("11 01 ff 0f 31 04") + bytes(14)
        usb.interrupt_in.return_value = reply
        stop = threading.Event()
        with (
            patch.object(native.os, "read", return_value=payload),
            redirect_stdout(StringIO()) as log,
        ):
            native.forward_control(usb, 9, (0x21, 0x09, 0x0211, 2, 20), trace=True)
            with patch.object(native, "write_exact", side_effect=lambda *_: stop.set()):
                native.relay_interrupt(usb, ENDPOINTS[2], 10, stop, [0, 0], trace=True)
            native.hidpp_trace("HID++ reply forwarded", bytes.fromhex("11 01 0c 00") + bytes(16))
        output = log.getvalue()
        self.assertIn("HID++ write accepted by receiver: slot 01, feature 0f, function 3, software ID 1.", output)
        self.assertIn("HID++ reply forwarded: slot 01, feature 0f, function 3, software ID 1, error 04.", output)
        self.assertEqual(len(output.splitlines()), 2)

    def test_interrupt_relay_preserves_payload_and_stops_cleanly(self):
        usb = Mock()
        usb.interrupt_in.side_effect = (None, b"\x01\x02\x03")
        stop = threading.Event()
        counts = [0, 0]
        with patch.object(native, "write_exact", side_effect=lambda *_: stop.set()) as write:
            native.relay_interrupt(usb, ENDPOINTS[0], 9, stop, counts)
        self.assertEqual([call.args for call in usb.interrupt_in.call_args_list], [(0x81, 8), (0x81, 8)])
        write.assert_called_once_with(9, b"\x01\x02\x03")
        self.assertEqual(counts, [1, 1])

    def test_configuration_starts_three_relays_and_recovers_from_ep0_halts(self):
        actual = receiver_descriptors()
        layout = receiver_layout(actual)
        config = native.EVENT.pack(native.SETUP.pack(0, 9, 1, 0, 0), 3)
        report_request = native.EVENT.pack(native.SETUP.pack(0x81, 6, 0x2200, 2, 54), 3)
        disconnect = native.EVENT.pack(bytes(8), 2)
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            with (
                patch.object(native.os, "open", side_effect=(20, 21, 22, 23)) as open_node,
                patch.object(native.os, "close") as close_node,
                patch.object(native.os, "read", side_effect=(
                    config, b"", report_request, OSError(errno.EL2HLT, "Halted"), report_request, disconnect,
                )) as read,
                patch.object(native, "write_exact") as write,
                patch.object(native, "forward_control", side_effect=(OSError(errno.EL2HLT, "Halted"), None)) as forward,
                patch.object(native.threading, "Thread") as thread,
                patch.object(native.select, "select", return_value=([20], [], [])),
            ):
                native.passthrough(mount, "fe980000.usb", actual, layout, Mock(), 5)
        self.assertEqual([call.args[0].name for call in open_node.call_args_list],
                         ["fe980000.usb", "ep1in", "ep2in", "ep3in"])
        self.assertEqual(read.call_args_list[1].args, (20, 0))
        self.assertEqual(write.call_count, 4)
        self.assertEqual(thread.call_count, 3)
        self.assertEqual(forward.call_count, 2)
        self.assertEqual([call.args[0] for call in close_node.call_args_list], [20, 21, 22, 23])


if __name__ == "__main__":
    unittest.main()
