# Upload firmware to a Pro Micro

**Guided option:** the [all-in-one setup/programmer](setup.md) bundles firmware and AVRDUDE and can program a factory-bootloader board without Arduino IDE. The installed app's **Firmware setup** button opens the programmer when the programmer-enabled package is present. The IDE/CLI procedure below remains available.

Use an **ATmega32U4, 5V, 16MHz** Pro Micro and a data-capable USB cable. This firmware requires its native USB controller. A board with only a USB-to-UART bridge (classic Uno/Nano) cannot run it. No pins or external components are needed.

## Firmware versions

Dedicated mouse mode requires **firmware 1.6.0**. The **HWAC USB Input** name is available on 1.5.0 and newer. Cursor wiggle requires 1.4.0 or newer. The checked-in downloads bundle 1.3.0, which supports persistent RX/TX LED settings. Board F24 requires 1.2.0 or newer, and pull-down requires 1.1.0 or newer. After uploading, reconnect and confirm the firmware version in the app. Normal uploads preserve the paired EEPROM ID. Keep the sketch and its headers together.

## Arduino IDE 2 procedure

1. Install Arduino IDE from https://www.arduino.cc/en/software . Keep Windows security protections enabled.
2. In File → Preferences → Additional Boards Manager URLs, add:
   `https://raw.githubusercontent.com/sparkfun/Arduino_Boards/main/IDE_Board_Manager/package_sparkfun_index.json`
3. In Boards Manager install **Arduino AVR Boards 1.8.6** and **SparkFun AVR Boards 1.1.13**. In Library Manager install **Mouse 1.0.1 by Arduino**. HID and EEPROM come with the AVR core. Other library versions have not been validated here.
4. Open `firmware/HWAutoClick/HWAutoClick.ino`; keep `Protocol.h` in the same sketch folder.
5. Select Tools → Board → SparkFun AVR Boards → **SparkFun Pro Micro**, then Processor → **ATmega32U4 (5V, 16 MHz)**. Do not choose the 3.3V/8MHz variant.
6. Plug in only the board you intend to flash. Compare Device Manager → Ports before/after plugging it in and select its COM port. Close HWAutoClick (tray Exit), Serial Monitor, and other serial applications. Verify the board/port again before Upload.
7. Click Verify, then Upload. This is the explicit confirmation to replace firmware on the selected board. No application code uploads firmware automatically.
8. Wait for USB re-enumeration; the application COM port can differ from the bootloader COM port. Reopen HWAutoClick, Refresh, select the returned port, and Connect / pair selected.

Windows 10/11 normally uses its built-in USB CDC (`usbser`) and HID drivers. If a particular clone needs a vendor INF for discovery, use the board vendor's official signed package; do not disable driver signature enforcement. Never install Interception for this project.

## Expected Device Manager result

Windows should list a serial device under Ports and an additional HID-compliant mouse under Mice. Both use the same board and cable. Windows may use its own driver labels. The board keeps the package's VID/PID (1B4F:9206 for the SparkFun 5V Pro Micro).

## Dedicated USB mouse mode

1. Open **Board & F24** in the updated app. Use **Firmware setup** to update the Pro Micro, then connect and confirm firmware 1.6.0 or newer.
2. Select **Use HWAC USB Mouse**. HWAC pauses mappings. Wait for the board to confirm the saved mode.
3. Unplug and reconnect the board. Windows may assign a new COM port. If needed, refresh devices and connect to the new port. Confirm the active mode, then enable your mappings.

This mode gives the standard three-button wheel mouse and the F24 keyboard separate HID interfaces. HWAC still uses the serial interface for commands. The Arduino core derives its USB serial string from the HID layout, so changing that layout can change the string. Your saved HWAC pairing ID stays in EEPROM.

Select **Restore board default** or **Use HWAC USB Input** and reconnect to return to the shared HID interface.

## Arduino CLI

These setup commands download the board/core/library from their official sources. Downloads require `downloads.arduino.cc`, GitHub, and raw.githubusercontent.com; keep normal TLS and checksum verification enabled.

```powershell
arduino-cli core update-index --additional-urls https://raw.githubusercontent.com/sparkfun/Arduino_Boards/main/IDE_Board_Manager/package_sparkfun_index.json
arduino-cli core install arduino:avr@1.8.6
arduino-cli core install SparkFun:avr@1.1.13 --additional-urls https://raw.githubusercontent.com/sparkfun/Arduino_Boards/main/IDE_Board_Manager/package_sparkfun_index.json
arduino-cli lib install Mouse@1.0.1
./scripts/build-firmware.ps1
```

Only after checking the exact board and port, an advanced user can deliberately upload:

```powershell
# Replace COM7 with the VERIFIED intended board port. This overwrites its sketch.
arduino-cli upload --fqbn SparkFun:avr:promicro:cpu=16MHzatmega32U4 --port COM7 --input-dir artifacts/firmware
```

From the extracted portable package, use `--input-file HWAutoClick.hex` in place of `--input-dir artifacts/firmware` to upload the bundled HEX.

The build-only scripts never upload. On clones with a short Caterina bootloader window, double-tap the board's reset control if present, select the bootloader COM port quickly, and upload during that window. Some clones expose reset only on pins; use the vendor's recovery instructions if needed. Normal operation does not require reset wiring or soldering.

## Pairing and recovery

A fresh EEPROM has ID `00000000` and cannot click until explicitly paired. Connect / pair assigns a random 32-bit ID and stores it in EEPROM. The app stores that ID in its settings and reconnects to it even when Windows changes COM numbers. Normal sketch uploads preserve EEPROM with the standard Caterina uploader.

To use a different board, explicitly select its COM port and Connect. Reflashing does not clear an existing ID. If you must erase pairing, use Arduino's EEPROM-clear example deliberately on that exact board, then upload HWAutoClick again. This removes all EEPROM contents; it is never done automatically.

The delivered HEX is compiled for this exact 5V/16MHz target and the board's normal USB identity. The source build with your board package is the preferred upload route. No firmware was uploaded or tested on physical hardware in the cloud environment.
