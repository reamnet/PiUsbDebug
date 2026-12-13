# Reproducible acceptance tests

## Automated, no hardware

```powershell
dotnet build HWAutoClick.sln -c Release
dotnet run --project tests/HWAutoClick.Tests -c Release
```

On a C++17 development machine: `bash scripts/test-firmware.sh` (or compile `tests/firmware/test.cpp` with `-Itests/firmware/fakes`). These tests include the actual sketch with simulated Arduino APIs. They validate logic, not USB electrical behavior, Windows hooks, CDC buffering, EEPROM durability, or the Arduino core's HID stack. Build the actual AVR firmware separately using the firmware guide.

## Idle and reconnect acceptance (Windows + physical board)

1. Enable a one-click binding with the board connected. Verify one click on a harmless target, leave the machine awake and idle for at least five minutes, then press the trigger again. Repeat after at least 40 minutes with firmware 1.2.1.
2. With **Automatically reconnect** enabled, disconnect and reconnect the same paired board. Verify a fresh trigger works without toggling **Enable mappings**. Repeat with Windows sleep/resume and tray minimization.
3. Interrupt the connection with a hold or repeat active. After recovery, release the trigger and press it again. No old hold, repeat, or movement should resume on its own. Repeat with mappings disabled or after an emergency stop to confirm recovery preserves that state.
4. Install with **Create a desktop shortcut** checked and launch it. On a clean installation with the option unchecked, confirm setup creates only the Start menu shortcut. Confirm the uninstall script removes the desktop shortcut for that installation.

Record the firmware version, idle duration, connection status, and whether board counters and Windows input both change. These native checks require a Windows machine and a physical board.

## Setup/programmer acceptance (Windows + physical board)

1. On Windows x64 without Arduino IDE or .NET installed, run setup offline. Install, launch via Start menu, and verify current-user installation, retained settings, and opt-in startup. Upgrade with a local note file and confirm the previous directory is preserved. A running controller must block upgrade.
2. Open the programmer from setup and the installed app. No COM port may be selected automatically. Confirm that selecting/changing ports clears the replacement confirmation. The installed app must disconnect and disable mappings before opening it.
3. Select the verified 5V/16MHz Pro Micro application port, confirm, and Flash. Observe 1200-baud reset and matching bootloader COM detection, signature check, upload and read-back verification, then application USB re-enumeration. Multiple matching candidates must block.
4. Select a generic application port, confirm, click **Wait for double-reset**, and then reset when prompted. Test a SparkFun-ID sketch with a Leonardo-ID bootloader in the same USB socket, a matching VID/PID on a different socket, an automatic reset with no COM transition followed by the physical reset prompt, the new COM-number case, reused COM numbers, an already-running recognized bootloader, the Advanced option for a custom bootloader, and cancellation before upload. Test a timed-out bootloader, busy/disconnected port, wrong chip signature, and corrupted firmware/tool manifest. The programmer must keep signature/read-back verification enabled and report each failure without claiming success.
5. After confirmed upload, Refresh, Connect/pair explicitly, and run mouse/F24/hardware acceptance below. Read-back alone does not establish HID delivery. Confirm setup/controller can coexist after launch and that closing the active programmer during an upload is blocked.

Record PASS/FAIL/UNRUN and Windows/board/COM details. These Windows/physical cases remain unrun in the Linux cloud.

## F24 acceptance (Windows + firmware 1.2.0)

1. With no board connected and mappings disabled, use the helper's software output. Confirm **Send F24 now** delivers F24 down/up in a key-event viewer. Schedule five seconds, switch to G HUB, record a No Repeat macro, and verify F24 is captured (record FAIL if G HUB filters software input).
2. Cancel the countdown using Cancel, emergency stop, Disable, Apply, profile switch, disconnect, and Exit. No F24 should appear after cancellation. A new countdown must replace the previous one without duplicate delivery. Closing to the tray keeps the app and countdown running.
3. Create End → F24 (software), enable the row and mappings, Apply, and press/hold End. Verify one F24 tap; release and press for one more. Disable mappings and confirm no F24 output. Generated software F24 must not run this app's F24 bindings or pull-down toggle. Test a blocked/elevated recipient and inspect Diagnostics instead of treating a sent notice as proof of application delivery.
4. On firmware 1.1.0, board mode must show an update requirement and send no F24 command; existing mouse and movement functions must still work. Software F24 must work without reflashing.
5. Deliberately upload 1.2.0 to the verified board, reconnect, and confirm the version and HID keyboard collection. If needed, unplug/replug after flashing. Record F24 using the helper's board output in G HUB; confirm HID usage 0x73 down/up and unchanged mouse behavior. Test End → F24 (board), hold suppression, multiple taps, and 5/20/100 ms duration.
6. While a board F24 tap is active/queued, emergency stop or unplug/close the app. No queued keys should replay on reconnect. Inspect lease timeout and timed release; verify startup/discovery/pairing never generate key-down. Check shared mouse holds survive an ordinary F24 tap.
7. Save/restart/export/import both actions. Reject an F24 → F24 output binding and an F24 pull-down toggle with board-output bindings. Assign the recorded G HUB macro to the correct mouse profile, configure F24 → LeftClick in the app, and verify a physical mouse-button press produces one board click. No circular F24 output binding should be present.

Record Windows/G HUB version, board, firmware, application build, and PASS/FAIL/UNRUN for each case. Simulated tests and a cross-build do not verify these hardware/GUI behaviors.

## Windows + 5V/16MHz Pro Micro

Use a harmless click-counter program or a standard application with a visible action; keep important files closed. Record Windows version, board model, core version, firmware version, paired ID, USB hub/cable, app build, hold duration, and whether trigger events are physical or G HUB-generated.

1. **USB enumeration:** Before pairing, verify Device Manager shows both serial and HID mouse interfaces on one cable. Existing Logitech movement/clicking still works. Firmware must produce no click during plug-in, reset, discovery, pairing, or app launch.
2. **Handshake/identity:** Refresh, select the board, Connect. Record firmware and ID. Exit/reopen app and verify same ID. Unplug/replug into a different USB port; COM may change but auto-connect must retain ID.
3. **Single press:** Enable default End → LeftClick. Ten separate physical presses must cause ten actions. Hold End for 5 seconds; exactly one click. Release and press again; one additional click. Repeat with G HUB's End assignment; distinguish a held key from G HUB repeatedly sending separate down/up pairs.
4. **Duration:** Set 5, 20, then 100 ms, Apply each, and observe visibly or capture HID reports. Both edges must be present. Minimum supported setting is 1 ms; recognition at very short durations depends on the host/application. No zero-duration setting exists.
5. **Actions/ownership:** Test right/middle click; hold left/right/middle with key-up release. Configure two different keys to hold the same button; releasing one must not release the other. Start a timed click and then a manual hold; release must follow manual key-up.
6. **Repeat:** Set RepeatLeft to 100–100 ms delay (10 CPS) with 5 ms duration. Hold/release trigger; repetition stops on release. Increase CPS within limits and inspect overflow. Rapid single presses must each enqueue one click until the bounded queue capacity is exceeded; overflow must be visible.
7. **Emergency:** While holding a mouse button or repeating, press Ctrl+Alt+F12. Mappings disable and all buttons release; no queued burst follows. Test tray Disable, GUI Disable, profile change, settings Apply, and Exit while held.
8. **Failures:** Hold then unplug board; Windows must remove the HID device. Replug: no stale clicks/holds replay. Force-terminate the app while holding; the connected firmware must release/disarm after its 1-second lease (allow USB/OS scheduling). Test the 30-second continuous hold cap with healthy heartbeat. Never rely only on a visual button state: inspect target behavior or HID reports.
9. **Multiple boards:** Attach a second flashed board. With no saved ID, multiple paired boards require selection. With saved ID, only that board reconnects. Another unpaired board is not provisioned automatically. Unknown/occupied serial equipment is not automatically probed. Multiple ordinary USB mice continue working.
10. **Persistence/startup:** Apply & save startup + minimized. Reboot Windows. Verify one instance, expected logon delay, tray icon, remembered board identity, saved profile, and enabled state. Launch again: settings open, no duplicate process. Disable startup and confirm Run entry is gone. Repeat with board attached after login, board reset, firmware upload/re-enumeration, and sleep/resume.
11. **Configuration:** Export/import, switch profiles, invalid JSON, invalid key/duration/CPS, null/duplicate bindings. Invalid input must report an understandable error and never enable output. Imported settings start disabled. Confirm unrelated serial equipment and board EEPROM remain unchanged.
12. **Installation:** Extract portable ZIP and run on a Windows x64 machine without .NET installed. Test optional per-user install/uninstall scripts and startup path. No elevation or protection changes should occur.

Record each as PASS/FAIL/UNRUN with observations. Browser clicking alone does not establish compatibility with every application. Actual end-to-end latency requires external instrumentation or USB/HID capture; host software timestamps alone cannot measure it.

## Pull-down acceptance (Windows + firmware 1.1.0)

Start on the ordinary Windows desktop with low speed (30 counts/s), debug logging optional, and no important application active. These checks have **not** been run on physical hardware in the cloud.

1. With pull-down off, no movement is generated by either or both mouse buttons. Enable mappings, Arm pull-down, and Apply. Left alone and right alone must not move. Hold both on the same physical mouse: slight downward motion; release either: stop. Test both press orders.
2. Hold left on one mouse and right on another: no motion. Hold both on either one: motion. Unplug the active physical mouse: stop. Reconnecting a mouse requires a new chord.
3. Use GUI Test Click and keyboard-to-button bindings on the Pro Micro, including simultaneous generated left/right holds: these **must not** activate pull-down. Confirm ordinary physical Logitech events still work. Unknown board USB metadata must show a paused status rather than enable self-triggering.
4. Test default F8 and a different configured toggle. Holding the toggle key must change state once, not repeatedly. Toggling off during motion stops it. Toggling back on while mouse buttons remain down must not resume until a fresh button chord. Normal key delivery to applications remains intact.
5. Set both variations to zero: straight fixed-rate pull-down. Then use 15%/3° and inspect modest, bounded variation. Compare 10, 30, and 100 counts/s. Pixel distance depends on pointer settings. Check no upward movement, large catch-up jumps, or queued burst after release.
6. While active, test GUI Disable (including an invalid editor field), tray Disable, Apply, profile switch, import/defaults, Ctrl+Alt+F12, disconnect, board reset, Exit, and sleep/resume. All must stop motion. An already transmitted report may still complete.
7. Export/import pull-down settings; save/restart, confirm master enable, arm state, speed, variation, angle, toggle, and remembered board. Import remains master-disabled. Test a legacy F8 click binding: its action is preserved and a different toggle is chosen.
8. On firmware 1.0.0, click commands must still work and motion must remain gated with an update notice. Upload 1.1.0 and confirm motion becomes available after reconnect.

Record observed button-to-motion timing using appropriate external/USB capture if needed. Bounded random variation is a motion option; do not label it proof of human input or classifier compatibility.


## Pull-down smoothness regression (Windows)

With the updated app and existing movement-capable firmware (no reflash), compare 30, 100, and 1000 counts/s with zero variation, then 15% speed / 3 degrees angle. Check Diagnostics for the 4 ms target scheduler and any fallback/error notice. Inspect actual report timing with USB capture if needed; a configured period alone does not prove timing. Confirm smaller steps, gradual variation, immediate stop on either button release, no burst after stalls, and unchanged same-mouse/board-exclusion rules. At low speeds, individual HID counts remain discrete. Run while the settings window is open, minimized to tray, and while the machine is busy. Record the Windows version, settings, pointer acceleration/application sensitivity, and observations. These physical/Windows timing checks remain unrun in the Linux cloud.


## Logitech input capture and held repeat acceptance

1. Open Input monitor with mappings paused. Check mouse left/right/middle/X1/X2 edges, wheel and tilt, per-device paths, board-output labels, and F23/F24 or End/Home down/up events from G HUB. Confirm ordinary keys appear only when **Show all keyboard keys** is checked. Pause, restart, and close to check the capture lifecycle and bounded history.
2. Attach the G502 X LIGHTSPEED receiver and inspect vendor HID collection VID/PID, usage and report lengths. Press G6 and G7 separately; record any driver-delivered report bytes and press/release differences. If no events are exposed, record that result rather than inventing button codes. Confirm G HUB and other mouse functions continue to work without writes/exclusive opens. Test hotplug and restarting capture.
3. Bind native Mouse X1/X2, or G HUB held keys, to RepeatLeft/RepeatRight. Set 80–120 ms and then 97–103 ms. Hold to repeat indefinitely, release to stop; a tap macro must not be treated as a held key. Check equal bounds for fixed timing and invalid/too-short/reversed ranges for understandable validation errors.
4. Test two physical mice holding X1, release one, then remove the final owner. Test record-trigger, Apply, profile switch, disable, disconnect and emergency stop. Queued unsent repeat requests must be invalidated; a slow serial writer must not replay a backlog. An already transmitted command can complete.
5. Save/restart/export/import ranges, then import an older CPS-only config and confirm its previous rate is retained. Verify ranges are independent per binding. Measure actual input/USB timings if needed; configured delay ranges are requests, not guaranteed host/device delivery intervals. No board reflash should be needed.
6. From Mappings and the monitor, record a letter, a primary mouse button, and a wheel direction. Confirm the mouse click that starts recording leaves the recorder waiting. Verify click output from the Pro Micro cannot trigger the mouse binding and that wheel bindings accept single-press actions.

These Windows/G502/physical timing checks remain unrun here; model/ABI tests do not establish device behavior.


## Captured C547 G6 acceptance

1. Select a row in **Mappings** and start **Capture HID trigger**. Press/release G6 with a G HUB key assignment active. Verify the monitor shows the raw report and the row immediately displays **Logitech G6 (C547 captured HID)**. Repeat from the monitor and with no row selected to confirm a disabled binding is created. Verify **Record trigger** still accepts keyboard and X1/X2 presses, and that opening the monitor during a general recording leaves it armed. Check cancellation, switching profiles, and editing an existing trigger before capturing.
2. Choose Auto-click Left (while held), CPS 10, Random ±ms 3. Verify linked min/max 97–103 ms; editing bounds to 80–120 should display CPS 10 / randomness 20. Apply, check row On and Enable mappings. Press G6 and confirm the first click is requested without a repeat wait, then continuous clicks until release. Check Auto-click Right similarly.
3. Confirm the monitor is not required for normal use and that closing/pausing diagnostic capture does not disable an already configured G6 binding. Test save/restart/import, recording onto a new disabled row, and enabling while held (release and press again before use).
4. Test unknown same-stream states/combined buttons, unrelated notifications, receiver removal/reconnect, Apply/profile changes, and emergency stop. No stale repeat burst should replay. G7 is not supported by this profile; collect its separate press/release reports before adding it. Measure actual OS/USB timing if necessary; there is no zero-latency or human-input guarantee.

The supplied G6 bytes are replayed in automated tests. These live Windows/new-binding cases remain unrun in the cloud.


## G6 plus right-click regression

With the existing saved G6 auto-click binding and updated app (no re-record/reflash): hold right-click, then G6. The first click and ongoing timed clicks must begin while right stays held. Release G6 without releasing right: repetition must stop. Test the reverse order: hold G6, press/release right, and confirm the repeat is neither canceled nor restarted with an extra first click. Repeat with other mouse buttons and with configured randomness. Check captured reports against G6 bit 0x02 in report byte 4. The supplied sequence and timed routing pass automated tests; physical Windows/USB delivery still needs an on-PC check.
