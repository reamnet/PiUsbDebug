# Changelog

## PiUsbDebug v3.0.11 (physical test candidate)

- Watch native mouse diagnostics during timed or rolling captures. Visible graphs refresh about once a second. Several dashboards can inspect the same capture independently. Stop to review the summary and download raw JSON.
- Network sign-in remains enabled by default. **Password & access** allows an operator to disable it explicitly and restore it with the retained password. **Use password-free access only on an isolated trusted network. Anyone who can reach the dashboard has full control.**
- Added an optional multi-press toggle for native pull-down. Choose a physical button or G6–G9, press count and total time window. The gesture starts disabled, respects Pause automation and requires release of held activation triggers before movement starts.
- Existing profiles load with the gesture off. No credential reset or migration of portable mouse profiles is required.
- Live graphs pause when hidden and resume from incremental data. Parallel raw exports run one at a time to reduce peak memory.
- On a managed v3.0.10 Pi with clean main, choose **Software updates → Check for updates → Install v3.0.11** once published. Save captures and release controls first. The bridge disconnects briefly and restarts automatically. No installer or manual settings conversion is needed.
- Updates initiated from v3.0.11 check free space and retain the previous Git revision and a private settings backup. The original v3.0.10 updater cannot create this backup during the first upgrade. See the [upgrade and recovery guide](https://github.com/reamnet/PiUsbDebug/blob/v3.0.11/docs/PI-3.0.11-UPDATES.md) for limitations and detached test installations.

## PiUsbDebug v3.0.10

- Added 10-, 30-, and 60-second input captures, delayed starts, and a rolling window that can be stopped to inspect the most recent input.
- Added optional lifetime receiver, desktop, and queue-wait totals with daily graphs and JSON export. Totals persist across service restarts.

## PiUsbDebug v3.0.9

- Added graphs and JSON download for 10-second mouse captures. Compare receiver and desktop movement, scroll, button activity, report counts, and USB timing. Captures stay in bounded memory, and the browser draws the graphs on demand.

## PiUsbDebug v3.0.8

- Added an option to activate native Logitech pull-down while the repeat-click binding is held, including between clicks. The hold-to-pause button also applies to repeat-triggered pull-down.

## PiUsbDebug v3.0.7

- Added a configurable hold-to-pause button for native Logitech pull-down. The pause button can follow its existing mapping, pass through, or be blocked.

## PiUsbDebug v3.0.6

- The native Logitech boot service now defaults to high-speed desktop USB with a 125 µs advertised mouse polling interval. Full-speed negotiation and the explicit `--desktop-usb full-speed` override are still available.

## PiUsbDebug v3.0.5

- Stop polling for software updates when an open dashboard switches to a timed USB test.

## PiUsbDebug v3.0.4

- Added an opt-in high-speed desktop USB test for the native Logitech relay, with negotiated speed and mouse polling interval in Diagnostics.

## PiUsbDebug v3.0.3

- Added **Check for updates** and the last check time to the dashboard. Manual checks bypass the cached release status.

## PiUsbDebug v3.0.2

- Added a 10-second native motion trace with receiver and desktop X/Y counts, queue timing, generated motion, and Logitech button events.

## PiUsbDebug v3.0.1

- Change the network dashboard password from the sidebar. The new password takes effect while the mouse bridge keeps running.

## PiUsbDebug v3.0.0

- Added a dashboard release notice and one-click updates from stable GitHub Releases.
- Includes the Raspberry Pi boot service, native Logitech G502 X bridge, and shareable custom mouse profiles.

## HWAC v1.6.1

- **Use HWAC USB Mouse** now gives clicks and pull-down a dedicated, standard three-button Boot Mouse interface. It preserves the Pro Micro's USB vendor and product IDs. Upload firmware 1.6.1 and reconnect the board to use the new layout.
- Added **Hold variation (±ms)** for timed mouse clicks. The button-down duration can vary independently of the interval between repeated presses. Existing settings keep fixed hold timing until a variation is set.

## HWAC v1.6.0

- Added **Copy click HID info** to **Input monitor**. Click it with the mouse you want to inspect to copy its Windows HID details to the clipboard. This feature works without a firmware update.
- Added **Use HWAC USB Mouse** under **Board & F24**. This optional mode gives the Pro Micro mouse and F24 keyboard separate HID interfaces. Upload firmware 1.6.0, select the mode, and reconnect the board.

## HWAC v1.5.0

- Added an optional cursor wiggle for timed hardware clicks. The Pro Micro sends one horizontal HID count right and one left before the press. The setting starts off.
- Added a board setting for the **HWAC USB Input** product name under **Board & F24**. The board saves the preference and applies it after being unplugged and reconnected. You can restore the original name from the same tab.
- Added **Add timing variation** for fixed-delay repeat bindings. It sets a range of up to ±10% around the selected binding's current delay and leaves existing ranges alone.
- Both options are included in firmware 1.5.0. Older firmware continues to handle existing click bindings.

## HWAC keyboard macros and CPS diagnostics

- Record a keyboard, mouse, or supported Logitech HID trigger and build a sequence of keyboard taps with a delay after each step.
- Play a sequence once per press or repeat it while its trigger is held. Releasing a held-repeat trigger, disabling mappings, applying a profile, or using the emergency stop cancels pending taps.
- Measure Windows click delivery in the CPS test and copy diagnostic reports with board status, serial counters, and macro playback totals.
- Preview a sequence once after a cancelable countdown. Switch profiles from the tray and enable mappings when ready.
- Renamed the Windows app, installer and shortcuts to HWAC and applied the supplied mouse logo. Upgrades continue to use saved profiles and migrate installer-managed shortcuts and startup entries.
- Firmware 1.3.0 adds persistent Basic, Silent, and Custom modes for the Pro Micro's RX/TX indicators.

## Keyboard, mouse button, and wheel recording

- **Record trigger** in Mappings and Input monitor binds keyboard keys, all five standard mouse buttons, wheel directions, and recognized Logitech HID presses. Recording with no selected row creates a disabled binding.
- Wheel directions use a single-press action per detent. The monitor can display all keyboard events on request and keeps its history in memory.

## Direct Logitech HID trigger capture

- Added **Capture HID trigger** to Mappings and Input monitor. A supported C547 G6 press updates the selected binding or creates a disabled binding when no row is selected.
- HID-only recording ignores G HUB keystrokes and standard mouse events. Open Input monitor from Mappings to inspect raw input while recording.

## Direct upload to recognized clone bootloaders

- AVRDUDE opens a recognized Caterina bootloader directly when it appears at the board’s USB socket. This avoids a separate serial probe when the running sketch and bootloader advertise different USB IDs.
- A Windows port-open or configuration failure gets one retry if the same bootloader is still present. AVRDUDE checks the chip signature and verifies the firmware after writing.

## Bootloader discovery on clone boards

- The upgrader follows a USB socket across application and bootloader COM changes. When a clone presents an unexpected identity, it checks the AVR109 ATmega32U4 signature before starting the upload.
- If the software reset takes too long, the same attempt prompts for a physical double-reset. The programmer log records Windows port and USB identity changes and opens on failure.

## Guided firmware upgrade

- The board upgrader waits for a double-reset before following a recognized Caterina bootloader, avoiding the race to refresh and select its temporary COM port.
- Recognized application ports keep automatic reset. The controller releases its serial handle before opening the upgrader, and stale USB registry entries no longer supply port identities.
- Connection, chip-signature, and verification errors now have short recovery instructions alongside the detailed AVRDUDE log.

## Idle recovery and Windows setup

- The controller rechecks and re-arms the verified board after a missed lease or a board reset. Applied mappings stay in effect while pending holds, repeats, and movement are canceled.
- Firmware 1.2.1 expires the HID report gap even while the board is idle, so the first click after a long idle can start on time.
- The Windows controller groups controls into Mappings, Pull-down, Board & F24, and Settings, with the connection status, emergency stop, and Apply & save always visible.
- The installer offers an optional per-user desktop shortcut alongside its Start menu shortcut.

## Programmable pull-down presets

- Added 12 named pull-down preset boxes in two rows of six below the manual settings. Each stores speed, speed variation, and angle variation.
- Select applies a preset and highlights it; Store manual programs a box from the fields above. Apply & save retains names, values, and selection, including export/import.
- Existing settings receive default presets. This app-only update requires no board reflash.

## G6 with other held mouse buttons

- Fixed G6 recognition while right-click or other buttons are held: the decoder now tests G6's independent state bit instead of comparing the whole button-state report.
- Replayed the supplied right-only, right+G6, and G6-release-with-right-held reports. Added both press orders, right-button changes without repeat restart, independent release, malformed frames, and continuous-repeat regression tests.
- Existing source/header restrictions and disconnect/emergency cancellation remain in place. Saved bindings/timing need no changes and board firmware is unchanged.

## Captured G6 recording and clearer auto-click controls

- Added a named/recordable C547 G6 HID trigger matching the supplied 20-byte press/release pair, with exact source/header checks, duplicate suppression, release/removal cancellation, and conservative release on unknown states. G7/other layouts are not inferred.
- HID input remains active while recording or when an enabled G6 binding is configured, independently of the diagnostic monitor.
- Renamed RepeatLeft/RepeatRight in the action list to Auto-click Left/Right (while held); first requests are immediate, followed by the configured cadence.
- Added linked CPS/randomness ±ms controls alongside min/max delay, with UI notifications and compatible saved bounds.
- Added captured-report routing, release-after-log-limit, immediate first-request, and linked-control regression tests. Windows/G6 end-to-end recording and timing still require an on-PC check.

## Logitech input capture and repeat delay ranges

- Added a bounded, in-memory input monitor for standard Raw Input mouse buttons, relevant key down/up events, and read-only Logitech vendor HID collections/report bytes/capabilities exposed by Windows. No driver installation, firmware access, HID++ writes, or automatic proprietary G6/G7 decoding.
- Added native X1/X2 triggers and recording, multi-mouse hold ownership, board-output exclusion, and removal cancellation. Logitech-only functions can use G HUB held-key assignments instead.
- Added per-binding minimum/maximum delay controls for continuous held RepeatLeft/RepeatRight. Legacy CPS settings retain their timing. Each next interval is randomized within the configured range; equal bounds are fixed.
- Added high-resolution waitable repeat delays, cancellation of pending requests, and suppression of stale serial-queue repeats. No board firmware change is required.
- Added timing, cancellation, raw-button ownership, capture bounds, HID packet parsing, and native-structure regression tests; physical Windows/G502 capture and timing remain unrun.

## Pull-down smoothing

- Replaced the 20 ms ThreadPool motion timer with one serialized worker targeting 4 ms updates using a high-resolution Windows waitable timer.
- Made speed/angle variation time-based with gradual easing instead of changing per callback.
- Limited delayed updates to 8 ms of displacement, dropping excess stalled time without later catch-up while preserving fractional counts and cancellation behavior.
- Added motion-rate, spacing, variation, and delayed-update regression coverage. This is an app-only update; existing movement-capable firmware remains compatible. Windows timing and physical smoothness require on-PC validation.

## All-in-one setup and board programmer

- Added a self-contained offline Windows setup EXE, per-user install and Start menu shortcut, preservation of settings/previous application files, and launch control.
- Added an explicit-port ATmega32U4 programmer to setup and the app: automatic 1200-baud reset/matching bootloader-port detection and manual bootloader recovery.
- Bundled checksum-verified official AVRDUDE 8.3, corresponding source/notices, and firmware 1.2.0. Chip-signature and read-back verification remain enabled; EEPROM/fuses/bootloader are not programmed.
- Added tests for staged installation, archive extraction, HEX validation, bootloader selection, and upload arguments. Windows/native flashing and physical acceptance remain unrun in the cloud.

## 1.2.0 — F24 key output

- Added F24 (software) and F24 (board) binding actions without changing existing action values or saved settings.
- Added a built-in F24 helper with immediate send, five-second recording countdown, output selection, and cancellation for G HUB macro recording.
- Software mode uses tagged Windows keyboard down/up events and requires no board. The app excludes its own software output from mapping/toggle execution.
- Firmware 1.2.0 adds a separate USB keyboard report for F24 (usage 0x73), timed release, bounded queuing, and emergency/disconnect/lease release. Mouse and serial functions and EEPROM pairing remain intact.
- Older firmware is rejected for board F24 with an update notice; no automatic reflashing or silent software fallback occurs.

Validation: Linux cross-build, host behavior/native-input-pair checks, firmware simulation, and AVR compilation. Windows/G HUB recording, UI countdown, and physical USB keyboard enumeration/delivery require on-device acceptance and remain unrun here.

## 1.1.0 — Initial project delivery

- Added a self-contained Windows 10/11 x64 WPF application and ATmega32U4 Pro Micro 5V/16MHz firmware.
- Added configurable global keyboard-to-mouse bindings, key recording, single clicks, held buttons, optional repeated clicking, profiles, and JSON import/export.
- Added persistent serial communication, checksummed command frames, explicit board pairing, identity-based reconnect, firmware health checks, and bounded queues.
- Added configurable downward relative HID movement while physical left and right are held on the same mouse. Includes bounded speed/angle variation, configurable F8 toggle, generated-board input exclusion, and fresh-chord activation.
- Added tray controls, per-user startup, single-instance enforcement, diagnostics, emergency stop, firmware lease safety, and manual-hold limits.
- Added source/build packaging, per-user installation scripts, CI definitions, firmware upload instructions, protocol documentation, and hardware acceptance checklists.

Validation: Windows cross-build and AVR firmware compilation passed; 50 host checks and 39 firmware simulation checks passed. Real Windows GUI/input, USB, G HUB, reboot/startup, and physical board tests remain unrun. The Windows executable is unsigned. Firmware must be deliberately uploaded to the selected board.
