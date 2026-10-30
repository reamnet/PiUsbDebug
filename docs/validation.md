# Validation report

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
  --mouse /workspace/.tools/Mouse
```

On other machines install the dependencies and substitute their paths, or use the documented Arduino IDE/CLI and .NET commands. Network restores require the normal Microsoft/NuGet destinations. Arduino IDE/CLI dependency setup additionally requires downloads.arduino.cc; that domain is blocked by this cloud environment's current policy, so local compilation used trusted GitHub sources and signed Debian AVR packages instead. No verification was bypassed.

## Rebuild/relink the packaged firmware

The release includes matching source in `firmware-dependencies`, sketch in `firmware/HWAutoClick`, the ELF and HEX, and the build script. Install a trusted AVR compiler and Python 3, then run from the extracted release:

```bash
python3 scripts/build-firmware-local.py \
  --tool-bin /path/to/avr/bin \
  --core firmware-dependencies/ArduinoCore-avr-1.8.6 \
  --variant firmware-dependencies/promicro-variant \
  --mouse firmware-dependencies/Mouse-1.0.1
```

This rebuilds all linked core/library code and the sketch, permitting changes to those components. Build instructions never flash hardware automatically. Before relying on this application, execute and record [the Windows/hardware acceptance tests](testing.md); these remain unrun.
