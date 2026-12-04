# User guide

## What you need

- Windows 10 or 11, x64.
- An ATmega32U4 Pro Micro, **5V / 16MHz**, and one USB data cable.
- The Windows package from the repository's [downloads directory](https://github.com/reamnet/HWAutoClick/blob/main/downloads/README.md).
- Arduino IDE for the one-time firmware upload. Normal use does not require Arduino IDE, AutoHotkey, Interception, or a separately installed .NET runtime.

The EXE is self-contained and unsigned. No Windows security protections need to be disabled. No board is flashed automatically.

## Install and pair

Use [the all-in-one setup](setup.md) for a per-user installation with a Start menu shortcut and an optional desktop shortcut. **Board & F24** contains connection and firmware controls. **Settings** contains startup, reconnect, and diagnostics controls. **Apply & save** is available from any tab.

1. Download `HWAutoClick-win-x64.zip` and extract the whole ZIP to a permanent folder. Run `HWAutoClick.exe` from that folder. Do not run inside the ZIP viewer.
2. Click **Firmware setup** or read the [upload guide](firmware-setup.md). Select your exact Pro Micro and COM port in Arduino IDE, then upload the supplied sketch. Firmware **1.1.0** is required for cursor movement.
3. Close Serial Monitor and any other program using the COM port. Return to HWAutoClick and click **Refresh**.
4. Choose the Pro Micro's COM port and click **Connect / pair selected**. Pairing stores an ID in the board's EEPROM; the app remembers it even if COM numbers change.
5. Confirm the connection status shows the board's ID and firmware version. Pairing and discovery do not send clicks.

Optional installation: run `install.ps1` from the extracted release package to copy it into your per-user Programs folder and add a Start menu shortcut. Administrator rights are not required. The supplied `uninstall.ps1` removes its startup/Start menu entries; settings and firmware are retained.

## Pull-down presets

The pull-down section has 12 programmable boxes in two rows of six below the manual speed and variation fields. To program a box, enter the desired **Speed**, **Speed variation**, and **Angle variation** above it, edit the box's name, then click its **Store manual** button. Each box keeps its own values.

Click **Select** in a box to apply its values immediately. The selected box has a blue border and a **✓ Selected** label. Selecting another box switches presets; editing any manual value clears the highlight. Selection preserves the mapping and pull-down enable switches and requires a fresh left+right mouse-button chord before motion resumes.

Use **Apply & save** to retain the names, values, and selected box across restarts. Presets also travel with settings export/import. Existing settings automatically receive 12 default boxes, with no preset selected. No firmware update is needed for presets.

## Configure a key to click

The default binding is **End → LeftClick**, with a **5 ms** button hold.

1. Select a binding row under **Input mapping**.
2. Choose a **Trigger** key from the dropdown, or click **Record trigger** and press the desired key. Recording disables output while you choose.
3. Select the **Mouse / key action**, such as LeftClick, RightClick, MiddleClick, a hold, a repeat action, or F24.
4. Set the click duration. For **Auto-click Left/Right (while held)**, set **CPS** and **Random ±ms**, or the linked **Min delay (ms)** / **Max delay (ms)** (for example 80–120). The shortest interval must allow duration plus 1 ms; equal limits give fixed timing.
5. Turn on **Enable mappings**, then click **Apply & save**.

For an ordinary click, one key-down sends one click command. Keeping the key held does not repeat it. Release and press again for another click. If Logitech G HUB emits separate down/up pairs repeatedly, those are separate logical presses; configure G HUB accordingly.

To map a G HUB button, assign it to emit your chosen keyboard trigger (End by default). Check **Last key** to confirm Windows delivered it. Key events remain available to the active application; HWAutoClick does not block them.

Use **Add binding** for additional keys. Each enabled binding in a profile needs a different trigger. F12 is reserved for emergency stop, and the pull-down toggle cannot also be an enabled click binding.

## Inspect G6/G7 and hold to repeat

Open **Input monitor** to inspect standard mouse buttons, mapped F13–F24/navigation keys, and read-only Logitech vendor HID report bytes/usage IDs exposed by Windows. Opening it pauses mappings. The supplied C547 G6 report can be selected via **Record trigger** or the named Logitech G6 entry. G7/other proprietary reports are not automatically labeled; internal functions may send no report. Choose **Mouse X1/X2** when those events appear, or map G6/G7 to held keys in G HUB. Select **Auto-click Left/Right (while held)** and configure CPS/randomness or min/max delay, Apply and enable mappings. Hold to repeat; release cancels waiting/unsent repeats. See [the detailed guide](mouse-input.md) for capture limitations, G HUB down/up setup, and testing.

## Send F24 and record it in G HUB

The **F24 key · G HUB macro helper** is built into the EXE. No AutoHotkey script is needed.

1. Choose **Software (no board needed)** in the helper. This works with your existing firmware, including 1.1.0.
2. In G HUB, create a **No Repeat** macro and get ready to record keystrokes.
3. Click **Send F24 in 5 seconds**, switch to G HUB, and start recording. The app emits one F24 down/up pair when the countdown ends. Stop recording, retain the F24 press/release, save, and assign the macro to your mouse button.
4. If G HUB does not record software input, deliberately upload the included **1.2.1** firmware using the firmware guide. Reconnect and confirm 1.2.1 in the app, then select **Board (firmware 1.2.0+)** and repeat. This emits F24 from the Pro Micro's USB keyboard report, alongside its existing mouse and serial functions. G HUB/Windows compatibility still needs to be checked on your PC.

**Send F24 now** sends immediately; **Cancel** or emergency stop cancels a pending countdown. Apply, disable, profile changes, and disconnect also cancel it. Helper buttons work with mappings disabled, allowing macro recording without enabling normal mappings. Software mode needs no connected board; board mode never silently falls back to software. Merely closing to the tray keeps the helper running; use Cancel or Exit to stop it.

For a key-triggered F24 output, select **F24 (software)** or **F24 (board)** in the **Action** dropdown, choose a different trigger (for example End), enable the row and **Enable mappings**, then **Apply & save**. Each fresh trigger press sends one F24 tap; holding the trigger does not repeat it. Software mode sends an immediate Windows down/up pair, while board mode uses the configured click duration. The min/max delay fields apply only to repeat mouse actions. The app ignores its own software F24 events for mapping/toggle execution to avoid feedback. An F24-output binding cannot itself use F24 as its trigger; board F24 output also requires a pull-down toggle other than F24.

After recording the G HUB macro, use **F24 → LeftClick** in HWAutoClick if you want that mouse button to trigger a board mouse click. Remove/disable any temporary End → F24 output binding you no longer need. Watch **Last key** for F24 when pressing the assigned mouse button. G HUB must be using the mouse profile to which you assigned the macro.

## Configure pull-down

This feature is initially off. Settings and hotkey controls are built into the EXE; the board supplies the relative HID movement.

1. Confirm firmware **1.1.0 or newer** is connected.
2. Turn on **Arm pull-down** and **Enable mappings**.
3. Start with **30 HID counts/s**, **15% speed variation**, and **3° angle variation**. Lower the speed for a smaller pull. Set both variations to zero for straight, fixed-rate motion.
4. Choose a **Toggle key**. The default is **F8**, unless migration selected another key to preserve an existing F8 binding.
5. Click **Apply & save**. Release the mouse buttons, then hold physical left and right **on the same mouse**. Release either button to stop.

F8 toggles the feature once per press. Turning it back on requires a new mouse-button chord; holding both buttons while enabling does not immediately resume motion. The master mapping switch gates both clicking and pull-down. **Ctrl+Alt+F12** disables all output.

Speed is expressed in relative HID counts, not screen pixels. Pointer acceleration, sensitivity, and application behavior affect the visible result. Variation eases between bounded random speed/angle targets. It is not proof of human input and makes no claim about how software classifies a log.

Motion now uses smaller updates targeting 4 ms intervals, with gradual time-based speed/angle variation and capped steps after scheduler delays. This app update needs no firmware reflash. For straight steady pull-down, set both variations to zero; increase them gently if desired. HID reports contain whole counts, so very low speeds still produce individual count steps. Actual pointer distance/smoothness depends on Windows acceleration and application sensitivity.

The app excludes the board's own generated HID events from physical mouse activation. If it cannot determine the board's USB identity, motion stays paused and the status explains why. Two different mice cannot combine one held button each into a trigger.

## Profiles and saved settings

- **New profile**, **Rename**, and **Delete profile** manage alternative sets of keybindings. Switching profiles disables mappings until you enable them again. Pull-down settings are global across profiles.
- **Apply & save** updates the running configuration and saves `%APPDATA%\HWAutoClick\settings.json`.
- **Export** copies all profiles, global settings, and remembered board identity into JSON. **Import** loads a configuration with the master mapping switch disabled; review and Apply before enabling.
- **Restore defaults** replaces the editor contents. Apply to persist them.

## Startup and tray

Enable **Start with Windows** only after hardware tests pass. Apply while the EXE is at its final installed path. Startup uses the current user's Run key, with a default 30-second optional logon delay. Moving the executable requires reapplying startup settings.

**Start minimized** hides the main window on launch. With **Minimize to tray** enabled, minimizing or closing the window leaves the app running. Open settings by double-clicking the tray icon. Use tray **Exit** or **Exit application** to stop the process. Launching another copy opens the existing instance's settings.

## Stopping and diagnostics

- Release either physical mouse button to stop pull-down.
- Use F8 to disarm pull-down, or **Disable** to stop all mapping output.
- **Ctrl+Alt+F12** is the emergency stop.
- On a stuck state, exit the app or unplug the Pro Micro. Firmware also releases held buttons on detectable disconnect, lease timeout, or the manual-hold limit.

Diagnostics contains connection status, command counts, firmware counters, and optional timing logs. Software timing measures hook detection to serial write completion; it does not measure full USB/HID latency. Real Windows, G HUB, reboot, and physical hardware checks remain necessary; use the [acceptance checklist](testing.md).

See [Troubleshooting](troubleshooting.md) for port access, pairing, firmware, startup, and input issues.
