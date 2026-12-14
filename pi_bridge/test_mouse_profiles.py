import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from .mouse_menu import MouseMenu
from .mouse_profiles import FORMAT, G502, MouseLibrary
from .mouse_runtime import run_managed
from .service import State


def form(fields):
    return lambda key, default="": fields.get(key, default)


class MouseProfilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.filename = self.path / "settings.mouse-library.json"
        self.state = State()
        self.receiver = "/dev/input/by-id/test-event-mouse"
        self.device = "1234:abcd/00"
        self.native = self.path / "settings.native-repeat.json"
        self.saved_g8 = b'{"trigger":"G8","cps":12,"hold_min":32,"hold_max":46}\n'
        self.native.write_bytes(self.saved_g8)
        probe = patch("pi_bridge.mouse_menu.connected_mice", return_value={self.receiver: (self.device, "Test mouse")})
        self.devices = probe.start()
        self.addCleanup(probe.stop)

    def create(self, menu):
        menu.update(self.state, form({"mouse_action": "create", "mouse_name": "Travel mouse",
                                      "mouse_receiver": self.receiver}))
        return next(iter(menu.library.profiles))

    def test_named_profile_round_trip_and_restore_native(self):
        library = MouseLibrary(self.filename)
        native = MouseMenu(library)
        profile = self.create(native)
        self.assertEqual(library.active, G502)
        then = native.update(self.state, form({"mouse_action": "activate", "mouse_profile": profile}))
        self.assertFalse(native.stop.is_set())
        then()
        self.assertTrue(native.stop.is_set())

        custom = MouseMenu(MouseLibrary(self.filename))
        custom.custom_ready = True
        self.state.controls = ("BTN_LEFT", "BTN_SIDE", "BTN_TRIGGER_HAPPY1")
        custom.update(self.state, form({"mouse_action": "save", "trigger": "BTN_TRIGGER_HAPPY1",
                                       "output": "Left", "repeat": "1", "hold_min": "30", "hold_max": "40",
                                       "interval_min": "70", "interval_max": "85", "pull_speed": "30",
                                       "label_BTN_TRIGGER_HAPPY1": "Thumb paddle", "map_BTN_SIDE": "Middle"}))
        self.assertTrue(self.state.settings.repeat)
        self.assertEqual(self.state.settings.button_map, {"BTN_SIDE": "Middle"})
        exported = custom.routes(self.state)["/api/mouse-profiles"]()[profile]
        self.assertEqual(exported["format"], FORMAT)
        self.assertEqual(exported["labels"], {"BTN_TRIGGER_HAPPY1": "Thumb paddle"})
        self.assertNotIn(self.receiver, json.dumps(exported))

        imported = MouseMenu(MouseLibrary(self.path / "friend.json"))
        imported.update(self.state, form({"mouse_action": "import", "mouse_backup": json.dumps(exported)}))
        self.assertEqual(imported.library.active, G502)
        key = next(iter(imported.library.profiles))
        with self.assertRaisesRegex(ValueError, "matching"):
            imported.update(self.state, form({"mouse_action": "activate", "mouse_profile": key}))
        self.devices.return_value = {self.receiver: ("1111:2222/00", "Different mouse")}
        with self.assertRaisesRegex(ValueError, "matching"):
            imported.update(self.state, form({"mouse_action": "activate", "mouse_profile": key,
                                             "mouse_receiver": self.receiver}))
        self.assertEqual(imported.library.active, G502)

        custom.update(self.state, form({"mouse_action": "activate", "mouse_profile": G502}))()
        self.assertEqual(MouseLibrary(self.filename).active, G502)
        self.assertEqual(self.native.read_bytes(), self.saved_g8)

    def test_default_launch_uses_existing_native_runner(self):
        args = SimpleNamespace(config=self.path / "settings.json")
        runner = Mock(return_value=0)
        with patch("pi_bridge.mouse_runtime.selected_receiver", return_value=Path("/sys/receiver")):
            self.assertEqual(run_managed(args, runner, lock_dir=self.path), 0)
        self.assertEqual(runner.call_args.kwargs["menu"].started, G502)
        self.assertFalse(self.filename.exists())
        self.assertEqual(self.native.read_bytes(), self.saved_g8)

    def test_custom_start_cleans_only_its_gadget_then_uses_generic_runner(self):
        menu = MouseMenu(MouseLibrary(self.filename))
        profile = self.create(menu)
        menu.update(self.state, form({"mouse_action": "activate", "mouse_profile": profile}))()
        args = SimpleNamespace(config=self.path / "settings.json")
        stale_gadget = self.path / "hwac_custom"
        stale_gadget.mkdir()
        native = Mock()
        with (patch("pi_bridge.mouse_runtime.GADGET", stale_gadget),
              patch("pi_bridge.mouse_runtime.custom_gadget") as cleanup,
              patch("pi_bridge.mouse_runtime.run_custom", return_value=0) as custom):
            self.assertEqual(run_managed(args, native, lock_dir=self.path), 0)
        cleanup.assert_called_once_with("stop")
        self.assertEqual(custom.call_args.args[1].started, profile)
        native.assert_not_called()
        self.assertEqual(self.native.read_bytes(), self.saved_g8)

    def test_invalid_import_and_damaged_library_do_not_change_default(self):
        menu = MouseMenu(MouseLibrary(self.filename))
        key = self.create(menu)
        document = menu.library.profiles[key]["document"]
        invalid = {**document, "name": "Foreign", "settings": {**document["settings"], "receiver": "/dev/input/event0"}}
        with self.assertRaisesRegex(ValueError, "unsupported settings"):
            menu.update(self.state, form({"mouse_action": "import", "mouse_backup": json.dumps(invalid)}))
        self.assertEqual(len(menu.library.profiles), 1)
        self.filename.write_text('{"version":1,"active":"missing","profiles":{}}')
        damaged = MouseLibrary(self.filename)
        self.assertEqual(damaged.active, G502)
        self.assertIn("selected custom mouse is missing", damaged.problem)
        self.assertEqual(self.native.read_bytes(), self.saved_g8)
