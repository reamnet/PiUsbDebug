"""Select the native or custom bridge when starting the managed service."""

from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import threading

from .bridge import REPORT_SIZE
from .dashboard_auth import DashboardPassword
from .gadgetfs_probe import selected_receiver
from .mouse_menu import MouseMenu, asset
from .mouse_profiles import G502, MouseLibrary, decode_mapping, identify_mouse
from .native_repeat import lan_password
from .release_update import ReleaseUpdater
from .service import State, run_bridge, serve

GADGET = Path("/sys/kernel/config/usb_gadget/hwac_custom")
SCRIPT = Path(__file__).with_name("gadget.sh")


def custom_gadget(*args):
    subprocess.run(["bash", str(SCRIPT), *args], check=True, env={**os.environ, "HWAC_GADGET": GADGET.name})


@contextmanager
def open_menu(args, menu, state):
    password_file = args.config.with_name("web-password")
    password = DashboardPassword(password_file, lan_password(password_file)) if args.listen != "127.0.0.1" else None
    menu.password_link = password is not None
    assets = {"/assets/native.css": asset("native.css", "text/css; charset=utf-8"), **menu.assets()}
    with ExitStack() as stack:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous = signal.signal(signum, lambda *_: menu.stop.set())
            stack.callback(signal.signal, signum, previous)
        server = stack.enter_context(serve(state, args.port, render=menu.render, update=menu.update, listen=args.listen,
                                          password=password, assets=assets, json_routes=menu.routes(state),
                                          max_form_bytes=65536, **menu.web_options()))
        web = threading.Thread(target=server.serve_forever, daemon=True)
        web.start()
        try:
            yield
        finally:
            server.shutdown()
            web.join()


def run_custom(args, menu):
    state = State()
    row = menu.library.profiles[menu.started]
    document = row["document"]
    state.settings = decode_mapping(document["settings"], row["receiver"])
    state.status = f"Starting {document['name']}."
    def check_receiver(receiver):
        connected = identify_mouse(receiver)
        if not connected or connected[0] != document["device"]:
            raise ValueError("Connect the USB mouse assigned to this profile.")

    with open_menu(args, menu, state):
        try:
            import evdev

            with ExitStack() as stack:
                old_nodes = set(Path("/dev").glob("hidg*"))
                custom_gadget("start", "0x1d6b", "0x0104", "--extended")
                stack.callback(custom_gadget, "stop")
                nodes = set(Path("/dev").glob("hidg*")) - old_nodes
                if len(nodes) != 1:
                    raise ValueError("Expected one HID gadget node for the custom mouse.")
                controller = (GADGET / "UDC").read_text().strip()
                udc_state = Path("/sys/class/udc") / controller / "state"
                menu.custom_ready = True
                run_bridge(state, str(nodes.pop()), udc_state, menu.stop, evdev, REPORT_SIZE,
                           check_receiver=check_receiver)
        except ImportError:
            state.status = "Custom mouse input needs python3-evdev. Rerun the Pi installer to install it."
            menu.stop.wait()
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            state.status = f"Custom mouse unavailable: {error}"
            menu.stop.wait()
    return 0


def run_managed(args, run_native, *, lock_dir=Path("/run/lock")):
    fd = os.open(lock_dir / "piusbdebug-mouse.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Another managed mouse bridge is running.") from error
        if GADGET.exists():
            # ConfigFS can retain this gadget after an interrupted process.
            custom_gadget("stop")
        library = MouseLibrary(args.config.with_suffix(".mouse-library.json"))
        menu = MouseMenu(library)
        menu.updater = ReleaseUpdater(Path(__file__).resolve().parents[1], args.config.with_suffix(".release-update.json"),
                                      menu.stop, managed=os.geteuid() == 0 and bool(os.environ.get("INVOCATION_ID")),
                                      lock_dir=lock_dir, config_file=args.config)
        result = run_selected_mouse(args, run_native, menu)
        if result == 0:
            menu.updater.finish()
        return result


def run_selected_mouse(args, run_native, menu):
    if menu.library.active != G502:
        return run_custom(args, menu)

    try:
        selected_receiver(args.config, discover=True)
    except (OSError, ValueError) as error:
        state = State()
        state.status = str(error)
        with open_menu(args, menu, state):
            while not menu.stop.wait(1):
                try:
                    selected_receiver(args.config, discover=True)
                except (OSError, ValueError) as unavailable:
                    state.status = str(unavailable)
                else:
                    break
        if menu.stop.is_set():
            return 0
    return run_native(args, menu=menu)
