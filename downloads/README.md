# Downloads

These archives are uploaded directly to the repository. They are not GitHub Release assets.

| Download | Contents |
|---|---|
| [All-in-one Windows setup](HWAutoClick-Setup.exe?raw=true) | Self-contained app installer/controller, board programmer, firmware/runtime/offline dependencies; [guide](../docs/setup.md) |
| [Setup SHA-256](HWAutoClick-Setup.exe.sha256) | Checksum for the setup EXE |
| [Windows x64 package](HWAutoClick-win-x64.zip?raw=true) | Self-contained EXE, firmware 1.2.1 source/HEX/ELF, corresponding firmware dependency sources, AVRDUDE programmer, setup guides, sample settings, install/uninstall scripts |
| [Source-only archive](HWAutoClick-source.zip?raw=true) | Application/firmware source, tests, documentation, and build scripts; excludes binaries and build caches |
| [Windows SHA-256](HWAutoClick-win-x64.zip.sha256) | Checksum for the Windows package |
| [Source SHA-256](HWAutoClick-source.zip.sha256) | Checksum for the source archive |

Extract the entire Windows ZIP before launching `HWAutoClick.exe`. See the [user guide](../docs/user-guide.md) and [firmware upload guide](../docs/firmware-setup.md). The Pro Micro requires a deliberate firmware upload once; no board is flashed automatically. The app is unsigned. Software F24 works without reflashing; board F24 needs the included 1.2.0 firmware. Use the built-in five-second F24 helper to record a G HUB macro. Windows/G HUB capture and physical F24 delivery remain unrun in the cloud.

Build validation passed 225 host checks and 58 firmware simulations. The Windows solution cross-built, and the bundled Pro Micro firmware was compiled from the matching 1.2.1 source. The setup EXE includes the board upgrader with direct upload to recognized Caterina bootloaders, the controller, and an optional desktop shortcut. Windows UI, native reconnect, and physical USB checks remain unrun.

Verify a downloaded ZIP in PowerShell:

```powershell
Get-FileHash .\HWAutoClick-win-x64.zip -Algorithm SHA256
Get-Content .\HWAutoClick-win-x64.zip.sha256
```

Compare the hash strings. To rebuild archives, use `scripts/package.py` or `scripts/package.ps1` and `python scripts/package-source.py`; documented dependency paths and requirements are in the [validation report](../docs/validation.md). Copy rebuilt ZIPs and their matching checksum files into this directory when deliberately updating the downloadable build. Generated `artifacts/`, `bin/`, and `obj/` remain ignored.

The current app includes pull-down smoothing (4 ms target updates and gradual time-based variation). Install/update the app; no firmware reflash is needed for this change. Actual Windows timing and physical smoothness still need on-PC validation.

This app also includes [Logitech input capture and held-repeat delay ranges](../docs/mouse-input.md). The monitor can display Windows-exposed vendor HID bytes; proprietary G6/G7 decoding and actual G502/Windows capture require on-PC testing. Repeat min/max ranges need no firmware update.

The supplied C547 G6 HID profile is now selectable/recordable. Choose **Auto-click Left/Right (while held)** and set linked **CPS / Random ±ms** or min/max delay. See [the G6 guide](../docs/mouse-input.md#use-the-captured-g6-report). No board reflash is needed; G7 still requires its own capture.

The current build fixes G6 recognition with right-click/other mouse buttons held by reading G6's independent state bit. Existing G6/timing settings are retained; no re-recording or reflash is required.

The current installer and portable package include **12 programmable pull-down presets**, arranged in two rows of six below the manual settings. Edit the names, use **Store manual** to program each box, and **Select** to apply and highlight it. **Apply & save** retains the presets. No board reflash is needed.
