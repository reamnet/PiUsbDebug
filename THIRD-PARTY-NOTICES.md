# Third-party components

HWAutoClick application and original firmware sources use the repository's GPL-2.0 license (LICENSE).

The firmware build links these upstream components; source/license notices remain with their upstream distributions:

- **Arduino AVR core**, Arduino contributors: https://github.com/arduino/ArduinoCore-avr . Core and HID/EEPROM sources carry LGPL-2.1-or-later notices (some files have their own notices; consult the core). The final firmware build and Arduino IDE/CI instructions use official 1.8.6, source commit `42fa4a1ea1b1b11d1cc0a60298e529d37f9d14bd`.
- **Arduino Mouse 1.0.1**, Arduino LLC and Peter Barrett: https://github.com/arduino-libraries/Mouse/tree/1.0.1 , LGPL-2.1-or-later. The shared mouse descriptor in `MouseOutput.h` retains its report layout. Firmware 1.6.1 and newer build without the standalone library. Validated source commit `1b30489df1ee551c34aaebb2212b4efda2152216`.
- **SparkFun Pro Micro board variant**, Arduino/SparkFun contributors: https://github.com/sparkfun/Arduino_Boards . Variant pins_arduino.h carries LGPL-2.1-or-later. Final cloud validation used the official Boards Manager 1.1.13 archive, verified against its SHA-256 in the upstream package index.
- **AVR GCC/binutils/avr-libc** build tools: their own GPL/runtime-exception and BSD-family licenses; not installed on the user's PC by HWAutoClick. Consult Debian package copyright files/upstream tool distributions.
- **.NET 10 runtime and System.IO.Ports**, .NET Foundation: https://github.com/dotnet/runtime , MIT license and bundled third-party notices. The self-contained Windows build includes Microsoft runtime notices in the executable bundle.

The distributed firmware directory contains all original sketch sources. For corresponding linked firmware sources, include `firmware-dependencies` in the release, plus `HWAutoClick.elf` and build instructions in `docs/validation.md`. Core, HID/EEPROM, and Pro Micro variant sources and their notices are included there so the firmware can be rebuilt/relinked after changes. Do not remove those notices in derivative distributions. No Interception code or DLL is used.

- **AVRDUDE 8.3**, AVRDUDE contributors: https://github.com/avrdudes/avrdude/releases/tag/v8.3 . The optional bundled Windows programmer is GPL-2.0-or-later. Its COPYING notice, official release URL, checksum provenance, and corresponding source-tag archive (including build/dependency instructions) are in `programmer/`. Signature and flash read-back verification are retained.
