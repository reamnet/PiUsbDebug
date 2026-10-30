# Changelog

## 1.1.0 — Initial project delivery

- Added a self-contained Windows 10/11 x64 WPF application and ATmega32U4 Pro Micro 5V/16MHz firmware.
- Added configurable global keyboard-to-mouse bindings, key recording, single clicks, held buttons, optional repeated clicking, profiles, and JSON import/export.
- Added persistent serial communication, checksummed command frames, explicit board pairing, identity-based reconnect, firmware health checks, and bounded queues.
- Added configurable downward relative HID movement while physical left and right are held on the same mouse. Includes bounded speed/angle variation, configurable F8 toggle, generated-board input exclusion, and fresh-chord activation.
- Added tray controls, per-user startup, single-instance enforcement, diagnostics, emergency stop, firmware lease safety, and manual-hold limits.
- Added source/build packaging, per-user installation scripts, CI definitions, firmware upload instructions, protocol documentation, and hardware acceptance checklists.

Validation: Windows cross-build and AVR firmware compilation passed; 50 host checks and 39 firmware simulation checks passed. Real Windows GUI/input, USB, G HUB, reboot/startup, and physical board tests remain unrun. The Windows executable is unsigned. Firmware must be deliberately uploaded to the selected board.
