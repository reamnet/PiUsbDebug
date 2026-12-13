# User guide

## What you need

- Windows 10 or 11, x64.
- An ATmega32U4 Pro Micro, **5V / 16MHz**, and one USB data cable.
- The Windows package from the repository's [downloads directory](https://github.com/reamnet/HWAutoClick/blob/main/downloads/README.md).
- Arduino IDE for the one-time firmware upload. Normal use does not require Arduino IDE, AutoHotkey, Interception, or a separately installed .NET runtime.

The EXE is self-contained and unsigned. No Windows security protections need to be disabled. No board is flashed automatically.

## Install and pair

Use [the all-in-one setup](setup.md) for a per-user installation with a Start menu shortcut and an optional desktop shortcut. **Board & F24** contains connection and firmware controls. **Settings** contains startup, reconnect, and diagnostics controls. **Apply & save** is available from any tab.

1. Download `HWAC-win-x64.zip` and extract the whole ZIP to a permanent folder. Run `HWAC.exe` from that folder. Do not run inside the ZIP viewer.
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

To add a tiny cursor movement before a mapped hardware click, check **Cursor wiggle (firmware 1.4.0+)** next to the click duration and select **Apply & save**. The setting starts off. The board sends one horizontal HID count right and one left before each timed click, including auto-click repeats, when it isn't holding a mouse button. The two extra USB reports can affect the fastest repeat rates. Older firmware continues to click normally.

To vary a fixed repeat delay, select a held auto-click binding and click **Add timing variation**. This sets a range up to ±10% around the current delay, within the click-duration and repeat-delay limits. Edit the minimum and maximum for a different range, or set **Random ±ms** to zero for a fixed delay. Select **Apply & save** to use the updated binding.

To map a G HUB button, assign it to emit your chosen keyboard trigger (End by default). Check **Last key** to confirm Windows delivered it. Key events remain available to the active application; HWAutoClick does not block them.

Use **Add binding** for additional keys. Each enabled binding in a profile needs a different trigger. F12 is reserved for emergency stop, and the pull-down toggle cannot also be an enabled click binding.

## Create a keyboard macro

1. In **Mappings**, select a row and click **Edit macro**. With no row selected, saving creates a disabled macro binding.
2. Choose a trigger using the dropdown, **Record trigger**, or **Capture HID trigger** for supported Logitech reports such as native G6.
3. Choose **Once per press** to finish a sequence after a single press. Holding the trigger leaves that sequence at one run. A new press starts another run after the current one finishes. Choose **Repeat while held** to loop the sequence and stop on release.
4. Add keyboard keys in order and enter **Delay after (ms)** for each step. The final delay controls the pause before the next loop in held mode. Use **Move up** and **Move down** to reorder steps.
5. Save the macro, turn the row on, enable mappings, and select **Apply & save**. HWAC sends Windows keyboard taps to the focused app. Disable mappings or press **Ctrl+Alt+F12** to stop playback.

In the macro editor, **Preview once** starts a three-second countdown. Focus the target app during the countdown. Use **Cancel preview** or **Ctrl+Alt+F12** to stop. The tray menu lists **Profiles** and marks the active one. Switching profiles pauses mappings. Use **Enable** in the tray when ready.

## Test click speed and copy diagnostics

Open **Settings → CPS test**, choose a duration and button, and click **Start test**. The first matching press inside the test area starts the timer. Keep the pointer in the area and use your mouse or a board-backed clicking binding. HWAC reports total clicks, average CPS, and the peak number of clicks within one second. Use **Copy result** after the test.

Open **Settings → Diagnostics → Copy report** to share connection and firmware status, serial writes and drops, board counters, Raw Input availability, and macro playback totals.

## Configure the board LEDs

With a Pro Micro connected and firmware **1.3.0** installed, open **Board & F24 → Board LEDs**.

- **Basic** uses both indicators for normal USB activity.
- **Silent** switches off the programmable RX and TX indicators while the sketch is running.
- **Custom** assigns each indicator separately. Choose Off, USB activity, Controller connected, Board armed, Output activity, Always on, or Slow blink. The output pulse duration applies to indicators set to Output activity.

Select **Save to board**. The board acknowledges the settings and keeps them in EEPROM across power cycles. The Pro Micro's fixed power light and bootloader indicators are controlled separately.

## Inspect G6/G7 and hold to repeat

Open **Mappings → Input monitor** to inspect standard mouse buttons, wheel events, keyboard events, and read-only Logitech vendor HID reports exposed by Windows. Opening it pauses mappings. **Record trigger** binds a keyboard key, mouse button, wheel direction, or recognized Logitech HID press. Use **Capture HID trigger** for the C547 G6 report if G HUB also sends a keystroke. Selecting a row updates that binding. Capturing with no row selected creates a disabled binding. For held keys or buttons, select **Auto-click Left/Right (while held)** and configure the delay range. For the wheel, select a single-press action. Enable mappings and save when ready. [Detailed input guide](mouse-input.md)

## Send F24 and record it in G HUB

The **F24 key · G HUB macro helper** is built into the EXE. No AutoHotkey script is needed.

1. Choose **Software (no board needed)** in the helper. This works with your existing firmware, including 1.1.0.
2. In G HUB, create a **No Repeat** macro and get ready to record keystrokes.
3. Click **Send F24 in 5 seconds**, switch to G HUB, and start recording. The app emits one F24 down/up pair when the countdown ends. Stop recording, retain the F24 press/release, save, and assign the macro to your mouse button.
4. If G HUB does not record software input, deliberately upload the included **1.3.0** firmware using the firmware guide. Reconnect and confirm 1.3.0 in the app, then select **Board (firmware 1.2.0+)** and repeat. This emits F24 from the Pro Micro's USB keyboard report, alongside its existing mouse and serial functions. G HUB/Windows compatibility still needs to be checked on your PC.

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
