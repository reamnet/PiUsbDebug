# HWAC

PiUsbDebug includes a standalone [Raspberry Pi 4 mouse bridge](pi_bridge/README.md) with Logitech receiver passthrough, a network dashboard, and a boot service. Start with the [one-command Raspberry Pi installer](pi_bridge/README.md#install-the-native-logitech-bridge), then use the dashboard to [build and share a custom mouse profile](pi_bridge/README.md#build-and-share-custom-mouse-profiles).

A Windows 10/11 x64 controller for keyboard macros, mouse bindings, and Pro Micro USB output. Use keyboard keys, mouse buttons, or supported Logitech HID input to trigger actions. A persistent USB CDC serial connection carries five-byte commands; the ATmega32U4 sends mouse reports and times button release. One USB cable supplies power, serial communication, and the HID mouse interface. No GPIO, soldering, AutoHotkey, Interception, or custom Windows input driver is used.

This board is a separate USB mouse alongside your existing mouse. It uses the board package's USB vendor and product IDs. Firmware 1.6.0 adds a [dedicated USB mouse mode](docs/firmware-setup.md#dedicated-usb-mouse-mode) with separate HID interfaces for the mouse and F24 keyboard. Compatibility depends on Windows and the receiving application. This project does not bypass application security or anti-cheat protections.

## Download and documentation

- [All-in-one Windows setup + board programmer](https://github.com/reamnet/HWAutoClick/releases/latest/download/HWAC-Setup.exe) · [Setup and fresh-board guide](docs/setup.md)
- [Download the Windows x64 package](https://github.com/reamnet/HWAutoClick/releases/latest/download/HWAC-win-x64.zip)
- [Download source only](https://github.com/reamnet/HWAutoClick/releases/latest/download/HWAC-source.zip)
- [Release notes and SHA-256 checksums](https://github.com/reamnet/HWAutoClick/releases/latest)
- [Step-by-step user guide](docs/user-guide.md)
- [Firmware upload guide](docs/firmware-setup.md) · [Troubleshooting](docs/troubleshooting.md)
- [Build validation and limitations](docs/validation.md) · [Changelog](CHANGELOG.md)

The GitHub release includes firmware **1.6.1** with a dedicated Boot Mouse option and an updated Windows app with adjustable click hold variation. The app can also [copy HID details for the mouse you click with](docs/mouse-input.md#copy-the-hid-details-of-the-mouse-you-click-with). Board F24 requires 1.2.0 or newer, and pull-down requires 1.1.0 or newer. The setup EXE offers an optional desktop shortcut and includes the settings GUI and F24 recording helper.

## First use

For guided installation and firmware upload without Arduino IDE, use **HWAC-Setup.exe** and the [setup guide](docs/setup.md). It supports a 5V/16MHz ATmega32U4 Pro Micro with a factory Caterina bootloader; uploading requires explicit board selection and a click on Flash. The portable/Arduino IDE procedure below remains available.

1. Use a **5V/16MHz ATmega32U4 Pro Micro** with a USB **data** cable. Uno, Nano/ATmega328P, and 3.3V/8MHz boards are different targets.
2. Extract `HWAC-win-x64.zip`. Launch `HWAC.exe`; the .NET runtime is included. Optionally run the supplied `install.ps1` for a per-user Start menu installation. Administrator access is not needed.
3. Follow [Firmware setup](docs/firmware-setup.md) to upload `firmware/HWAutoClick/HWAutoClick.ino` using Arduino IDE. Uploading is always a deliberate action to a selected board.
4. Close Arduino Serial Monitor. In HWAutoClick, Refresh, select the board's COM port, and **Connect / pair selected**. This assigns a random board ID in EEPROM. The app remembers it across COM-port changes and reboots.
5. Leave click duration at **5 ms**, enable mappings, and press **Apply & save**. The default profile maps End to one left click; holding End does not repeat it.
6. Test in a harmless Windows application. To use G HUB, assign a mouse control to send **End** and confirm the Last key display shows End.

**Ctrl+Alt+F12 disables mappings and requests release-all.** The Exit button and tray Exit terminate the app. Closing/minimizing the window goes to the tray when configured.

See [Hardware acceptance tests](docs/testing.md) before depending on this for daily use. Windows GUI execution, real serial ports, USB reports, G HUB, reboot, and startup behavior require a Windows PC and board; they cannot be established by a cross-build or simulation.

## Controls

- Add independently configured bindings. Choose keys from the dropdown or select a row and Record trigger. F12 is reserved for the emergency shortcut. Normal keyboard input is never blocked; injected key events are accepted when Windows delivers them.
- Choose left/right/middle click, hold until key-up, release-all, or repeated left/right clicks. Set **Click duration** and **Hold variation (±ms)** to control how long the board keeps a button down on each timed mouse click. For example, 50 ms with ±10 ms gives 40–60 ms holds. The repeat range is the time from one press to the next. Its minimum must allow the longest hold plus 1 ms for release. Windows scheduling and USB affect the measured timing.
- Apply saves edits; enabling uses the current editor settings. Profiles are alternative binding sets. Switching profiles disables mappings until explicitly enabled. Import/export transfers the full settings file and all profiles. Import starts disabled.
- Startup is opt-in under the current user's Windows Run key. A single named entry prevents duplicate startup registrations, and a per-session mutex prevents multiple app instances. The configurable logon delay defaults to 30 seconds; it never delays a key-triggered command. Keep the executable at its installed path, or reapply startup settings after moving it.
- Settings: `%APPDATA%\HWAutoClick\settings.json`, atomically replaced on save. Invalid settings load disabled defaults and are backed up where possible. Board ID is included in export: explicitly Connect a different board on another PC. No administrator elevation or security-setting changes are performed.

## Logitech button input and randomized held repeat

The **Input monitor** shows standard Raw Input buttons, relevant key down/up events, and read-only vendor HID report bytes/capabilities where Logitech's Windows driver exposes them. This is not access to internal mouse firmware. The supplied C547 G6 report is now supported by **Record trigger** and a named **Logitech G6 (C547 captured HID)** trigger; other proprietary reports and G7 still need separate captures. Choose **Mouse X1 (Back)** / **Mouse X2 (Forward)** when exposed, or assign G6/G7 to held keyboard keys in G HUB. Choose **Auto-click Left/Right (while held)**, set **CPS** and **Random ±ms** or the linked **Min delay / Max delay**, and hold the trigger to click until release. See the [input capture and repeat guide](docs/mouse-input.md). No board reflash is needed.

## F24 key output and G HUB recording

Choose **F24 (software)** or **F24 (board)** in the **Action** dropdown to send a single F24 press/release from a different trigger key. Software mode works without a connected board or firmware update. Board mode needs firmware **1.2.0 or newer** and uses the Pro Micro's USB keyboard report, alongside its existing USB mouse and CDC serial functions.

For easy G HUB macro recording, use the built-in **F24 key · G HUB macro helper**: select an output, click **Send F24 in 5 seconds**, then switch to G HUB and record a **No Repeat** macro. Save its F24 down/up pair and assign it to a mouse button. If G HUB ignores software input, try board mode after deliberately updating firmware. Recording compatibility needs a Windows/G HUB check; it has not been established in the cloud. See the [F24 walkthrough](docs/user-guide.md#send-f24-and-record-it-in-g-hub).

The helper works with mappings disabled and has immediate send and Cancel buttons. F24-output bindings require **Enable mappings**, the row's **On** checkbox, and **Apply & save**. They cannot use F24 as their own trigger. To use the finished G HUB macro as a mouse-click trigger, bind **F24 → LeftClick** instead.

## Configurable pull-down (firmware 1.1.0+)

The **Pull-down** section is built into the Windows EXE. Upload this release's firmware once, turn on **Arm pull-down**, enable mappings, and Apply & save. Hold the physical left and right buttons **on the same mouse** to move downward; release either button to stop. **F8** toggles the feature; select a different toggle key in the GUI if needed. A fresh mouse-button chord is required after enabling, toggling on, applying settings, or reconnecting. The master mapping switch and Ctrl+Alt+F12 stop movement as well as clicking. The toggle state is saved with Apply & save.

Defaults: **30 HID counts/second**, **15% speed variation**, **3° angle variation**, initially **off**. Speed is configurable from 1–1000 counts/s, speed variation 0–50%, and angle variation 0–15°. Set both variations to zero for straight, fixed-rate movement. Variations ease between bounded random targets; fractional accumulation supports speeds below one HID count per update. These are relative HID counts, not screen pixels; Windows acceleration and application sensitivity affect visible motion. Variation cannot guarantee how a log or automated classifier describes the motion.

Raw Input tracks physical button edges per mouse on the dedicated input thread. SendInput events and the Pro Micro's own HID output do not activate pull-down. The app identifies and excludes the board by its USB VID/PID metadata; movement stays disabled if that metadata is unavailable. The two held buttons must belong to one physical mouse; a left button on mouse A and a right button on mouse B do not combine. This feature does not intercept or hide normal mouse input.

Movement commands target 4 ms intervals on a dedicated high-resolution Windows waitable timer while active and delivered through a latest-value mailbox: no burst of stale movement is replayed after release. Speed/angle variation eases over time rather than changing with callback count. Late updates discard time beyond 8 ms instead of producing large catch-up steps. Each firmware command produces one relative HID report and never starts autonomous motion. A stalled input pump or motion scheduler stops movement and requires a fresh chord. One report already in flight cannot be recalled. Raw Input filtering, physical hold/release, and the GUI must still be verified on Windows with your board using the hardware checklist.

Existing settings default this feature to off. If an old configuration already used F8 as a click binding, migration preserves it and selects another free toggle key. New configurations reject a toggle key shared with an enabled click binding, and F12 remains reserved for emergency stop.

## Reconnection and safety

Automatic discovery probes only likely Arduino/SparkFun USB serial devices, using read-only Windows device metadata and a protocol handshake. Unknown ports appear for explicit selection. Opening a serial port can reset some boards; close other serial programs first. See [Troubleshooting](docs/troubleshooting.md).

The remembered firmware ID, not the COM number, selects a board. Multiple matches require explicit selection. An unpaired board is never automatically provisioned. No mouse command is sent to a port before protocol verification. Firmware 1.0.0 still supports clicks, but the new movement feature requires 1.1.0 or newer and the GUI reports when an update is needed. The ID is an accidental-selection guard, not cryptographic authentication. EEPROM cloning can duplicate IDs.

The firmware releases buttons after their duration, on release-all, on CDC/USB disconnect when detectable, on a **1-second communication lease timeout**, or after a **30-second continuous manual hold**. It then requires explicit rearming by a verified host connection. Disconnection stops mapping workers and drops stale host commands; output is not replayed on reconnect. Physical key state must return to key-up before another single press is accepted. Emergency stop and shutdown request release-all ahead of pending host commands. Already transmitted USB data cannot be recalled.

No software can promise release after every hardware/OS failure. If output is stuck, press the emergency shortcut, exit, or unplug the Pro Micro. Do not enable startup mapping until the acceptance tests pass.

## Build

- .NET **10 LTS** SDK (pinned in `global.json`), Windows targeting support, and PowerShell for packaging. WPF runtime requires Windows. Cross-compilation works on Linux with `EnableWindowsTargeting` already configured.
- Arduino IDE 2 or Arduino CLI 1.3.1, Arduino AVR Boards 1.8.6, and SparkFun AVR Boards 1.1.13. See firmware guide.
- C++17 compiler for firmware simulation tests.

```powershell
dotnet build HWAutoClick.sln -c Release
dotnet run --project tests/HWAutoClick.Tests -c Release
./scripts/build-firmware.ps1
./scripts/package.ps1
```

`package.ps1` builds/tests and publishes an untrimmed, self-contained Windows x64 executable, then copies firmware source, docs, sample settings, and installation scripts into `artifacts/HWAC-win-x64.zip`. The cross-platform `scripts/package.py` builds and bundles the firmware and its corresponding sources when given the AVR toolchain, core, and Pro Micro variant paths. The executable is unsigned: SmartScreen may show an unknown-publisher warning. No signing identity is supplied or fabricated.

On Linux/macOS, run `./scripts/test-firmware.sh` for the actual sketch with simulated Mouse/Serial/EEPROM. An offline AVR build is also available with `scripts/build-firmware-local.py --help`; it requires installed trusted toolchain/core/library paths and uses SparkFun's Pro Micro variant and normal VID/PID. No build script flashes a board automatically.

## Source layout

| Location | Responsibility |
|---|---|
| `firmware/HWAutoClick` | CRC parser, EEPROM identity, CDC commands, nonblocking click queue, HID output, safety timers |
| `src/HWAutoClick.Core` | Shared wire protocol, configuration, mapping engine, diagnostics, replaceable command sink |
| `src/HWAutoClick.Windows` | WPF controls, global keyboard hook, discovery/serial worker, startup, tray, single instance |
| `tests` | Host behavior tests and firmware logic simulation |
| `scripts` | Build, simulation, packaging, per-user install/uninstall |

[Protocol specification](docs/protocol.md) · [Validation report](docs/validation.md) · [Third-party notices](THIRD-PARTY-NOTICES.md)

Existing repository license: GPL-2.0; see LICENSE. Referenced Arduino components retain their upstream licenses.
