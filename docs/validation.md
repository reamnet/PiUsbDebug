# Validation report

## HWAC macros, CPS test, and branding

The Windows solution builds with zero warnings and errors. The 256 managed checks cover HID-triggered macro persistence, per-step delays, one-shot and held-repeat playback, preview cancellation, CPS measurement, and LED protocol encoding. The 64 firmware simulations include LED modes, output-pulse timing, and EEPROM persistence. Live Windows input, shortcut migration, and the physical LED indicators require hardware acceptance.

## Keyboard, mouse button, and wheel recording

The Windows solution builds with zero warnings and errors. The 242 managed checks cover primary mouse-button ownership, vertical and horizontal wheel input, saved bindings, optional keyboard logging, and filtering the mouse event that starts capture. The 58 firmware simulations passed. Live Windows input capture still needs a test with physical devices. [Acceptance steps](testing.md#logitech-input-capture-and-held-repeat-acceptance)

## Logitech HID capture and original controls

The Windows solution builds with zero warnings and errors. The 232 managed checks include C547 G6 capture after keyboard input, one-shot recording, cancellation, and updating the binding row. A comparison with the pre-redesign XAML found all 28 named controls and 24 button handlers in the current window. The 58 firmware simulations passed. Live Raw Input and the recording workflow still need a Windows test with the Logitech receiver. [Acceptance steps](testing.md#captured-c547-g6-acceptance)

## Direct Caterina upload

The managed suite covers the reported COM8 SparkFun application appearing as a COM4 Leonardo bootloader at the same USB socket. It also checks that unexpected USB IDs and different sockets cannot take the direct upload path and that a verification failure does not trigger a retry. The Windows build and 225 managed checks passed, along with 58 firmware simulations. An upload on the affected board still requires a physical test.

## Clone bootloader discovery

The managed suite includes a COM8 SparkFun application reappearing as a Leonardo bootloader at the same physical USB socket. Additional checks cover a different socket, reused COM numbers, the 8 MHz exclusion, and the read-only AVR109 signature. Windows USB timing and an actual upload on the reporting board require hardware acceptance.

## Guided firmware upgrade

The Windows solution cross-builds with zero warnings and errors. The 214 managed checks cover guided bootloader selection, an existing unrelated COM port, COM-number reuse, ambiguous candidates, and the reported AVRDUDE error. All 58 firmware simulations pass. Firmware remains at 1.2.1. Windows USB re-enumeration timing and upload/read-back on a physical board still require native acceptance.

## Idle recovery and Windows setup

The Windows solution cross-builds with zero warnings and errors. The 205 managed checks cover interruption cancellation, retained mapping enable state, and fresh input after recovery. The 58 firmware simulations include more than 36 minutes of heartbeat-only idle and a report gap across the microsecond counter rollover. The Pro Micro firmware and Windows x64 packages are built. Windows UI, shortcut behavior, serial recovery, sleep/resume, and physical board checks require Windows and hardware. See [the idle and reconnect acceptance checks](testing.md#idle-and-reconnect-acceptance-windows--physical-board).

## Programmable pull-down presets update

Release cross-build passes with zero warnings/errors; **200 host checks** and **55 firmware simulations** pass. Preset tests cover legacy settings, independent preset values, preserving arm/toggle/master settings, save/load persistence, and invalid preset data. The all-in-one installer and portable package include the new controls. Firmware 1.2.0, matching dependency sources, and the programmer are reused from the checksum-verified existing release; firmware was not recompiled or flashed for this app-only update. Windows preset layout/interaction, native installer execution, and physical USB acceptance remain **UNRUN** in this Linux environment.


## G6 combined-button fix

Full Release cross-build passes with zero warnings/errors; **187 host checks** pass. The supplied combined reports (`00 02` = right, `02 02` = right+G6, then `00 02` = G6 released while right remains held) reproduce the old exact-report matching defect. The decoder now reads G6's independent bit, retaining the same receiver/header/length checks. Tests cover both press orders, ongoing timed clicks while right is held, no restart on right-button changes, and cancellation on G6 release. The existing **55 firmware simulations** remain unchanged. This is an app-only update; native/physical clicking still needs the user's on-PC verification. No board was reflashed here.

## Captured G6 binding update

Full Release cross-build passes with zero warnings/errors; **173 host checks** pass, including replay of the supplied C547 G6 press/release reports, receiver/usage/header rejection, duplicate handling, conservative unknown-state release, removal/rediscovery clearing, release beyond the eight-report logging limit, immediate first request, cancellation, and linked CPS/randomness/min/max controls. The existing **55 firmware simulations** remain unchanged. The user supplied live Windows HID logs; this validates the evidence used for the profile, not the new binding's end-to-end execution. Windows Record trigger, continuous vendor HID routing, and physical timing/click delivery still need user acceptance. Firmware is unchanged.

## Input capture and repeat delay update

Full Release cross-build passes with zero warnings/errors; **153 host checks** cover explicit/legacy repeat ranges, interval bounds, cancellation and stale pending requests, native X1/X2 ownership/removal, input-monitor bounds/pause behavior, HID report length/overflow/truncation checks, and Windows x64 native layouts. The existing **55 firmware simulations** remain unchanged. Real Windows Raw Input/Logitech HID discovery and report capture, proprietary G6/G7 semantics, native repeat waitable-timer cadence, and physical click delivery remain **UNRUN**. No claim is made that G6/G7 expose distinct vendor reports or that raw bytes are decoded as those buttons. See [mouse-input.md](mouse-input.md) for testing and setup.

## Pull-down smoothing update

Full Release cross-build passes with zero warnings/errors; **105 host checks** pass, including rate preservation at 1/10/30/100/1000 counts/s, evenly distributed low-speed counts, small high-speed packets, capped delayed updates without catch-up, time-based variation, and reset behavior. The existing **55 firmware simulations** remain applicable; firmware is unchanged. The dedicated native Windows high-resolution timer compiles, but real timer cadence, physical USB report timing, and perceived smoothness remain unrun on Windows hardware. The installer and portable download include this app-only update; no board reflash is needed.

## Setup/programmer update — October 31, 2026

The full solution builds with zero warnings/errors; **93 host checks** and **55 firmware simulations** pass. Setup logic tests cover bootloader identity/COM matching, ambiguous/mismatched boards, verified AVRDUDE arguments, HEX checksum/EOF/application-flash bounds, programmer-package hashes, staged upgrades preserving previous files, and ZIP traversal rejection. The programmer-enabled portable ZIP and compressed single-file setup EXE are generated by the documented scripts. Native Windows setup/shortcuts, bootloader reset/re-enumeration, AVRDUDE execution, physical upload/read-back, and HID/G HUB delivery remain **UNRUN** here. No physical board was programmed. See [setup.md](setup.md) for rebuild and acceptance instructions.

## F24 update — October 31, 2026

The 1.2.0 update was validated in this Linux cloud machine:

| Check | Outcome |
|---|---|
| Full .NET 10.0.403 Release solution build | PASS; zero warnings/errors |
| Host behavior, configuration, and native keyboard-pair construction | PASS; 67 checks |
| Actual sketch with simulated Arduino/HID interfaces | PASS; 55 checks |
| Actual AVR compile for 5V/16MHz ATmega32U4 Pro Micro | PASS; `.text` 10574, `.data` 92, `.bss` 453 bytes |
| Windows x64 self-contained publish and release ZIP | PASS; PE executable, matching firmware and dependency sources |
| Native SendInput delivery, WPF helper/countdown, G HUB recording | UNRUN; Windows required |
| USB keyboard enumeration, F24 HID delivery, board disconnect behavior | UNRUN; physical board and Windows required |

The software-input checks run the production down/up builder with a fake native sender: they verify the x64 INPUT layout, VK_F24, key-up, output tagging, partial-send cleanup, and blocked-input reporting. They do not invoke user32 or prove that G HUB records the key. Firmware simulations verify F24 usage/report construction, duration/gaps, no mouse-button changes, no autonomous repeat, CRC/arming/argument rejection, bounded queuing, cancellation, and disconnect release. Follow the F24 acceptance section in [testing.md](testing.md) on Windows before relying on board output. No board was flashed here.

The original 1.1.0 report follows for historical context.

Validated in the Linux cloud environment on October 29, 2026. No Windows desktop or physical board was available.

| Check | Outcome |
|---|---|
| .NET 10.0.403 full Release solution build | PASS; zero warnings/errors |
| Core behavior/configuration/protocol checks | PASS; 50 checks |
| Actual sketch with simulated Arduino interfaces | PASS; 39 checks |
| Actual AVR compile and HEX generation | PASS; ATmega32U4 / 16 MHz, SparkFun 5V Pro Micro variant |
| Windows x64 self-contained single-file publish | PASS; PE executable produced |
| Portable release packaging + ZIP integrity | PASS; matching firmware HEX/ELF, source dependencies, guides included |
| Windows GUI/hooks/tray/Run startup/install scripts | UNRUN; Windows runtime required |
| Official Arduino CLI/IDE upload and on-device execution | UNRUN; board required |
| Real CDC/HID behavior, G HUB, reconnect/reboot, end-to-end latency | UNRUN; Windows and board required |
| GitHub Actions workflow | Added; remote CI has not been executed here |

The automated tests check repeat suppression, fresh presses, enable/disable, shared hold ownership, stale key-up after profile reconfiguration, cancellation of repeat workers, disconnected output, emergency release, CRC vectors shared across languages, invalid/corrupt configuration, and JSON persistence. The pull-down tests additionally cover same-mouse chords, two separate mice, button release, removal, hotkey repeat suppression, fresh activation, master disable, disconnect/stall cancellation, fractional speeds, bounded variation, signed vectors, latest-only motion delivery, and legacy F8 binding migration. Firmware simulations cover pairing/reset identity, startup with no output, malformed frames, timed presses, hold ownership transfer, report spacing, bounded rapid-command overflow, disconnects, heartbeat disarming, and the absolute hold cap. Added movement checks cover signed relative reports, preservation of button state, no autonomous motion, rejected invalid vectors/CRC, and disconnect/lease gating.

Firmware toolchain: AVR GCC **14.2.0**, binutils **2.43.50.20250108**, avr-libc **2.2.1** obtained through signature-verified Debian trixie package indexes. Final source dependencies: official **ArduinoCore-avr 1.8.6**, **SparkFun AVR 1.1.13** Pro Micro variant (archive SHA-256 checked against upstream index), official **Mouse 1.0.1**. Firmware footprint: `.text` 10226 bytes, `.data` 92 bytes, `.bss` 439 bytes; flash total 10318 bytes, static RAM 531 bytes, before stack. The board has 32 KB flash (bootloader occupies part) and 2.5 KB RAM. Firmware version: **1.1.0**. No board was flashed.

The Arduino IDE/CLI instructions use the vendor's normal AVR toolchain, which differs from this compiler. The final sketch was compiled as C++ against the actual Arduino core, HID, Mouse, EEPROM, and Pro Micro variant, with the normal board USB identity 1B4F:9206. The simulation is additional logic validation, not a substitute for that compile or hardware acceptance.

## Reproduce this instance's final build

The SDK was downloaded from Microsoft release metadata and verified with its published SHA-512. Compiler/core/library caches live outside the checkout under `/workspace/.tools`.

```bash
export DOTNET_CLI_HOME=/workspace/.tools/dotnet-home
export NUGET_PACKAGES=/workspace/.tools/nuget
python3 scripts/package.py \
  --dotnet /workspace/.tools/dotnet/dotnet \
  --avr-tool-bin /workspace/.tools/avr/usr/bin \
  --avr-core /workspace/.tools/ArduinoCore-avr-1.8.6 \
  --variant /workspace/.tools/SparkFun113/avr/variants/promicro \
  --mouse /workspace/.tools/Mouse-1.0.1
```

On other machines install the dependencies and substitute their paths, or use the documented Arduino IDE/CLI and .NET commands. Network restores require the normal Microsoft/NuGet destinations. Arduino IDE/CLI dependency setup additionally requires downloads.arduino.cc; that domain is blocked by this cloud environment's current policy, so local compilation used trusted GitHub sources and signed Debian AVR packages instead. No verification was bypassed.

## Rebuild/relink the packaged firmware

The release includes matching source in `firmware-dependencies`, sketch in `firmware/HWAutoClick`, the ELF and HEX, and the build script. Install a trusted AVR compiler and Python 3, then run from the extracted release:

```bash
python3 scripts/build-firmware-local.py \
  --tool-bin /path/to/avr/bin \
  --core firmware-dependencies/ArduinoCore-avr-1.8.6 \
  --variant firmware-dependencies/promicro-variant
```

This rebuilds all linked core/library code and the sketch, permitting changes to those components. Version 1.6.0 and earlier also require the bundled `--mouse firmware-dependencies/Mouse-1.0.1` argument. Build instructions never flash hardware automatically. Before relying on this application, execute and record [the Windows/hardware acceptance tests](testing.md); these remain unrun.
