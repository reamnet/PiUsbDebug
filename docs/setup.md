# HWAC Windows setup and board programmer

Run **HWAC-Setup.exe** from the [GitHub release](https://github.com/reamnet/HWAutoClick/releases/latest). It includes the app, .NET runtime, firmware 1.6.0, AVRDUDE 8.3, guides, and corresponding firmware/programmer sources. Installation and programming work offline. No Arduino IDE, separate .NET installation, administrator access, or security-setting changes are required. The EXE is unsigned.

## Install or update

1. Exit any running HWAutoClick instance using **Exit application** or tray **Exit**.
2. Run **HWAC-Setup.exe**. Select **Create a desktop shortcut** if desired, then click **Install / update HWAC**.
3. Setup installs into `%LOCALAPPDATA%\Programs\HWAutoClick` and creates a Start menu shortcut. Settings in `%APPDATA%\HWAutoClick` are retained. Prior application files, including local additions, are preserved in a sibling `HWAutoClick.previous-...` backup when upgrading.
4. Click **Launch installed app**, or use the Start menu or optional desktop shortcut. The installed EXE runs the controller; its `--setup` argument opens setup again. Startup remains opt-in in Settings. The existing `uninstall.ps1` removes startup and Start menu entries and a desktop shortcut pointing to that installation; follow its output to remove application files if desired. Settings and board firmware are retained.

HWAC upgrades use the existing installation and settings folders. Setup renames shortcuts that target the previous installed app and updates its Windows startup entry if it was enabled.

Installing does not upload firmware or enable mappings. An existing configuration retains its saved enable state, so review it before use.

## Program a board

Supported target: **ATmega32U4 Pro Micro, 5V / 16MHz, with a working factory Caterina bootloader**. A truly blank chip or damaged/missing bootloader requires an external ISP programmer; a USB sketch uploader cannot install the bootloader.

1. Connect only the intended board using a USB data cable. Close Serial Monitor and other serial tools. Exit the controller when programming from setup.
2. Click **Open board programmer** in setup. For later updates, **Firmware setup** in the installed controller opens the same programmer and stops/disconnects its outputs.
3. Select the board’s current COM port and confirm that you connected only the intended board and want to replace its sketch.
4. Click **Upgrade firmware**. The app resets a recognized application port at 1200 baud, then follows its bootloader. AVRDUDE opens a recognized Caterina port directly, including when its USB ID differs from the running sketch on the same socket. A generic port starts the guided reset watch. Keep the board in the same USB socket during the upgrade.
5. If automatic reset takes more than eight seconds, the current attempt prompts you to double-tap reset and watches for another 30 seconds. If the COM port is missing at the start, choose **Wait for double-reset**. Double-tap the board’s reset only after the prompt. The app watches for up to 30 seconds and starts the upload as soon as a supported bootloader appears. There is no need to refresh or pick the temporary COM port during its brief window.
6. Keep the board connected while AVRDUDE checks the chip signature, writes the sketch, and verifies it by reading it back. After success, wait for the application COM port to reappear. Connect or pair it if needed, then enable mappings when ready.

### Recovery and custom bootloaders

If the log reports an invalid signature with `butterfly_send` or `unable to write`, retry with **Wait for double-reset**. Those messages can appear if the bootloader timed out, Windows closed the COM port, or the selected port was running the application. If the watch finds nothing, check the USB data cable and the board’s reset procedure. Open **Programmer log** for the initial COM ports, USB IDs, physical locations, timed changes, signature probe results, and AVRDUDE output. If Windows shows no port changes, look in Device Manager during the physical reset, including under **Other devices**.

The watch ignores unrelated bootloader ports that were already present and stops if more than one matching port appears. A clone whose bootloader uses a custom USB identity can use **Advanced port selection**. Select only its live bootloader COM port and click **Flash selected bootloader port**. A known 3.3V/8MHz Pro Micro is rejected.

If the log shows a bootloader COM port followed by the usual application COM port, the board entered the bootloader and returned to its current sketch. If AVRDUDE cannot open or configure the bootloader port, retry **Upgrade firmware** with the board connected directly to a different USB socket and check the temporary port in Device Manager. Erasing the sketch or EEPROM does not repair Windows access to the bootloader port.

Canceling the wait is available before writing starts. During writing and verification, leave the upgrader open. EEPROM pairing, fuses, lock bits, and the bootloader are preserved. Uploads time out after two minutes and report failure.

## Test after upload or reconnect

Confirm firmware 1.6.0 when using the current bundle. Device Manager should show the board's CDC COM interface and HID mouse/keyboard collections. Set a 20 ms click duration, enable the row and **Enable mappings**, Apply, move the pointer over a harmless visible button, and trigger the binding. Avoid leaving the cursor over the Test button itself, which can cause generated clicks to press it again. See [testing.md](testing.md) for acceptance.

**Board clicks** counts firmware outputs started, not clicks received by Windows. If the counter increases without real clicks, exit, unplug/replug, wait for enumeration, reopen, Refresh, and explicitly reconnect. Check whether the board's additional HID mouse appears without an error. A full Windows restart resolved this symptom on the user's PC; that is consistent with stale USB/HID state, but the exact cause was not established. Software F24 needs no board; board F24 requires 1.2.0.

Windows installation/shortcuts, actual 1200-baud resets, native AVRDUDE execution, uploads/read-back, and USB/HID/G HUB behavior require Windows and a physical board. These remain unrun in the Linux cloud; build/simulation checks are additional validation.

## Rebuild setup

From the checkout with the trusted dependencies in [validation.md](validation.md):

```bash
python3 scripts/prepare-programmer.py --output /path/to/programmer --cache /path/to/download-cache
python3 scripts/package.py --dotnet /path/to/dotnet \
  --avr-tool-bin /path/to/avr/bin --avr-core /path/to/ArduinoCore-avr-1.8.6 \
  --variant /path/to/SparkFun113/avr/variants/promicro --mouse /path/to/Mouse-1.0.1 \
  --programmer /path/to/programmer
python3 scripts/package-setup.py --dotnet /path/to/dotnet --package artifacts/HWAC-win-x64.zip
python3 scripts/package-source.py
```

The official Windows AVRDUDE ZIP is checked against its published GitHub asset SHA-256. The source-tag archive is checksum-pinned. Tool/firmware hashes and HEX checksum/address bounds are checked before upload. Setup reuses its own self-contained EXE as the installed controller, embedding only the remaining files to avoid a duplicate runtime. Distribute source archives, notices, and checksum files alongside the downloads.
