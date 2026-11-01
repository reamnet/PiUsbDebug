# Troubleshooting

| Symptom | Check |
|---|---|
| No COM port | Data cable, USB port, Device Manager; verify ATmega32U4 rather than ATmega328P. Refresh after re-enumeration. |
| Port appears but is not auto-probed | Some clones have unknown metadata. Explicitly select that board's port and Connect. Auto-probing other serial equipment is intentionally avoided. |
| Unpaired board found | Select that COM port and Connect / pair selected. Pairing performs no click. |
| No compatible response | Upload the matching HWAutoClick sketch; check 5V/16MHz board setting. Other sketches and bootloaders do not implement HWAC/1. |
| Access denied / busy | Exit Arduino Serial Monitor, IDE upload, and other serial tools; only one process can own the port. |
| COM number changes | Expected after bootloader/reset or reconnect. Pairing uses the EEPROM ID; last COM number is only an editor hint. |
| Waiting for remembered ID | Reconnect the original board, or explicitly select and Connect a replacement. No silent fallback to a different board occurs. |
| Multiple matching boards | Disconnect duplicates or explicitly choose the intended port. EEPROM copies can duplicate IDs; clear pairing on the intended duplicate using the deliberate firmware recovery procedure. |
| Board clicks rises but Windows receives no click after reconnect | Counter means firmware outputs started, not HID receipt. Exit, unplug/replug, wait for enumeration, Refresh and reconnect. Check the additional HID mouse in Device Manager. A Windows reboot resolved this symptom on the user's PC; the exact cause was not established. See [setup/reconnect guide](setup.md#test-after-upload-or-reconnect). |
| End appears but does not click | Apply edits, enable mappings, check verified connection, inspect firmware errors/overflow, test left click, and test in an ordinary Windows application. |
| G HUB key not visible | Confirm the assignment sends End, check Last key. Windows integrity/session restrictions may hide injected events; ordinary user mode cannot observe secure desktops. Avoid elevating apps unnecessarily. |
| Works in Notepad but not another app | Compatibility varies. This project has no application-protection bypass. |
| Holding End repeats | Ensure action is LeftClick, not RepeatLeft. G HUB must emit a held key (one down then up); if it sends many separate down/up pairs, they are separate logical presses. |
| Hold releases after a long interval | Intentional 30-second firmware cap. Release and press again. A failed heartbeat releases after 1 second. |
| Delay during rapid bursts | Check repeat rate and click duration. Firmware needs duration + 1 ms per queued click. Reduce rate; queue overflow appears in Diagnostics. A full host queue triggers release-all. |
| Pull-down does not activate | Confirm firmware 1.1.0+, enable mappings and Arm pull-down, Apply, then press a fresh left+right chord on one physical mouse. Check GUI status for missing board USB metadata or physical-input monitoring errors. |
| F8 is already a click binding | Select another toggle key; an old imported configuration without pull-down settings migrates to an unused key. |
| Pull-down stops after a stall | This prevents catch-up bursts after a stalled input pump, scheduler, or reconnect. Release/repress the mouse-button chord. |
| Emergency shortcut conflict | The app logs registration failure and keeps its keyboard-hook fallback. The emergency GUI button and tray Disable also release output. |
| Start with Windows fails | Apply & save while installed at the final executable path. Windows Startup Apps can independently disable the Run entry. Run the EXE directly once, check saved settings; only one instance is allowed per session. |
| Settings damaged | A backup is retained where possible; defaults load disabled. Restore an exported JSON or edit through the GUI. |
| SmartScreen warning | The development build is unsigned. Review/build source or use a publisher-signed release when available. No script disables security protections. |
| Button seems stuck | Ctrl+Alt+F12, tray Disable/Exit, or unplug the Pro Micro. Firmware timers cannot guarantee behavior after every USB, OS, or hardware fault. |

Diagnostics records up to 300 messages in memory. Debug logging is optional and can affect latency; leave it off for normal operation. It logs bound trigger timing and transmitted commands, not typed text. Last key is displayed in the UI. There is no persistent key log or telemetry in the application.

Serial writes run on a dedicated worker; keyboard callbacks enqueue commands without waiting for I/O. Queueing, Windows scheduling, CDC buffering, USB polling, and HID report processing all add real delay. Do not interpret the app's timestamp delta as measured USB HID latency.
