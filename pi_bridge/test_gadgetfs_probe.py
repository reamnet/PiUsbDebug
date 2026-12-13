from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from . import gadgetfs_probe as probe

ENDPOINTS = [bytes((7, 5, address, 3, size, 0, 1)) for address, size in zip(probe.EXPECTED_ENDPOINTS, (8, 8, 32))]
REPORT = bytes.fromhex("05 01 09 02 a1 01 c0")


class GadgetFSProbeTests(unittest.TestCase):
    def test_native_discovery_uses_one_c547_without_creating_a_config_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "settings.json"
            usb = root / "usb"
            usb.mkdir()
            with self.assertRaisesRegex(ValueError, "Waiting for a Logitech"):
                probe.selected_receiver(config, discover=True, sys_usb=usb)

            def receiver(port):
                device = usb / port
                device.mkdir()
                for name, value in (("idVendor", "046d"), ("idProduct", "c547"), ("speed", "12")):
                    (device / name).write_text(value)
                return device

            first = receiver("1-1")
            self.assertEqual(probe.selected_receiver(config, discover=True, sys_usb=usb), first)
            self.assertFalse(config.exists())
            second = receiver("1-2")
            with self.assertRaisesRegex(ValueError, "Multiple Logitech"):
                probe.selected_receiver(config, discover=True, sys_usb=usb)

            config.write_text('{"receiver":"/dev/input/event7"}')
            with patch.object(probe, "usb_input_path", return_value=(None, second)) as resolve:
                self.assertEqual(probe.selected_receiver(config, discover=True, sys_usb=usb), second)
                resolve.assert_called_once_with("event7")

    def test_receiver_layout_preserves_three_interrupt_endpoints(self):
        config, _ = probe.make_probe_configuration(ENDPOINTS, 72)
        # Gadgets use config then device; sysfs lists device then config.
        native = config[-18:] + config[4:-18]
        layout = probe.receiver_layout(native)
        self.assertEqual([item["endpoint"] for item in layout], ENDPOINTS)
        self.assertEqual([item["report_length"] for item in layout], [72, 72, 72])
        with self.assertRaises(ValueError):
            probe.receiver_layout(native[:-1])

    def test_probe_enables_all_endpoints_and_only_writes_test_descriptors(self):
        def setup(kind, request, value, interface=0, length=0):
            return probe.EVENT.pack(probe.SETUP.pack(kind, request, value, interface, length), 3)

        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory)
            udcs = mount / "udcs"
            udcs.mkdir()
            (udcs / "fe980000.usb").touch()
            (mount / "fe980000.usb").touch()
            events = [setup(0, 9, 1), b""]
            events += [setup(0x81, 6, 0x2200, index, len(REPORT)) for index in range(3)]
            with (
                patch.object(probe.os, "open", side_effect=(20, 21, 22, 23)) as open_node,
                patch.object(probe.os, "close") as close_node,
                patch.object(probe.os, "read", side_effect=events) as read,
                patch.object(probe.os, "write", side_effect=lambda fd, data: len(data)) as write,
                patch.object(probe.select, "select", side_effect=[([20], [], [])] * 4 + [([], [], [])]),
                redirect_stdout(StringIO()) as log,
            ):
                probe.bind_test(mount, ENDPOINTS, REPORT, 5, udcs)
            self.assertEqual([call.args[0].name for call in open_node.call_args_list],
                             ["fe980000.usb", "ep1in", "ep2in", "ep3in"])
            self.assertEqual([call.args for call in write.call_args_list], [
                (20, probe.make_probe_configuration(ENDPOINTS, len(REPORT))[0]),
                *((21 + i, struct.pack("=I", 1) + ep) for i, ep in enumerate(ENDPOINTS)),
                (20, REPORT), (20, REPORT), (20, REPORT),
            ])
            self.assertEqual(read.call_args_list[1].args, (20, 0))
            self.assertEqual([call.args[0] for call in close_node.call_args_list], [23, 22, 21, 20])
            self.assertIn("Host read all three HID report descriptors.", log.getvalue())


if __name__ == "__main__":
    unittest.main()
