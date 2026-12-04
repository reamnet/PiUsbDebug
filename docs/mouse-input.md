# Logitech input inspection and held-button repeat

## Use the captured G6 report

The supplied press/release reports from receiver **046D:C547**, usage **FF00:0002**, are supported as **Logitech G6 (C547 captured HID)**. In **Mappings**, select an existing binding and click **Capture HID trigger**, then press and release G6. You can start the same capture from **Input monitor**. With no row selected, a successful capture creates a new disabled binding. This capture listens for the native HID press even when G HUB also sends an assigned keystroke. You can also select the named G6 entry directly in the **Trigger** dropdown.

Choose **Auto-click Left (while held)** or **Auto-click Right (while held)** in **Mouse / key action**. Set **CPS** and **Random ±ms** (for example 10 CPS and ±3 ms). These stay linked to **Min delay / Max delay** (97–103 ms in that example). Check the row's **On** box and **Enable mappings**, then Apply & save. Press G6 for an immediate first request followed by continuous timed clicks; release to cancel. The input monitor does not need to stay open. Existing board firmware remains compatible.

This is a captured-profile decoder, not a universal Logitech firmware decoder. It accepts 20-byte reports from receiver 046D:C547, usage FF00:0002, with header `11 01 0C 00`. The combined-button capture establishes independent state bits: G6 alone has payload `02 00`, right-click alone `00 02`, and both `02 02`. The app tests only bit 0x02 of report byte 4 (counting from zero), so holding/releasing other buttons does not cancel or restart G6. Clearing G6's own bit releases it even if right-click remains held. Malformed lengths release conservatively; other report headers remain outside this profile. G7/different configurations still require their own evidence. HID rediscovery/receiver removal clears held state; release and press again if needed.

## What can be collected

Open **Mappings → Input monitor** in HWAutoClick. This pauses mappings for inspection and starts an in-memory capture of:

- Standard Windows Raw Input mouse-button edges (left/right/middle/X1/X2), with the reported device path. Board-generated mouse events are labeled separately and excluded from native side-button triggers.
- Relevant keyboard down/up events (F13–F24 and navigation keys such as End/Home). The monitor distinguishes injected input and this app's tagged software F24 output. These keyboard events do not identify which physical mouse caused a G HUB assignment.
- Logitech vendor HID collections exposed through Windows Raw Input: VID/PID, usage page/usage, report lengths from HID parser capabilities, and driver-delivered input report bytes in hex. Only Logitech VID 046D vendor usage pages are captured. Press one button at a time to compare reports.

This uses Windows' existing Raw Input/HID APIs. It does not install a driver, access internal G502 X LIGHTSPEED firmware, send HID++ commands/feature writes, or open devices exclusively. It cannot guarantee that G6/G7 appear as independent reports. An internal DPI/shift function may send no observable Windows input report; a vendor collection may expose only feature/output reports. Other Logitech devices attached to the same PC may appear too. Only the exact captured C547 G6 profile above is decoded; other proprietary reports and G7 are **not automatically decoded into button bindings**.

Capture is active only while started in the monitor. Use **Pause capture** to inspect/copy its text; **Restart capture** clears the view and rediscovers collections. Closing the window stops capture and clears its history. The last 200 lines are kept in memory only, without a persistent key log. Normal typed letters are not included in the keyboard event view. Large HID reports show the first 64 bytes, and at most eight reports per packet are printed, with truncation indicated.

For identifying an unknown G-button, pause unrelated Logitech activity, restart capture, press/release G6 once, then press/release G7 once. Compare the down/up report bytes and timestamps. A captured report changing is evidence to investigate, not proof that a particular byte is the button state. If there is no useful event, use a supported G HUB assignment below. Native G502/HID capture and proprietary report decoding have not been verified on physical hardware in the cloud.

## Choose a trigger

If the monitor shows **X1 / Back** or **X2 / Forward** for the intended button, select **Mouse X1 (Back)** or **Mouse X2 (Forward)** in the binding's Trigger dropdown. **Record trigger** also accepts these buttons. These bindings apply to standard X1/X2 input from any attached mouse; ownership tracking prevents one mouse releasing another's held trigger. Removal of the final device holding that button stops its repeat.

If G6/G7 instead perform Logitech-only functions, assign them in G HUB to Windows Back/Forward or unused keyboard keys (for example End/Home, or F23/F24 if supported by your G HUB configuration). The assignment must produce **key down when pressed and key up when released**. Verify this in Input monitor. A No Repeat macro containing a complete down/up tap does not stay held, and a G HUB repeating macro makes G HUB control the cadence. Prefer an ordinary held keystroke assignment; a supported Sequence macro can use down-only on press and up-only on release.

Normal input is preserved: Back/Forward can still navigate applications, and assigned keyboard keys still reach the foreground app. Choose keys whose normal effects are acceptable. The app does not intercept or suppress the original mouse buttons.

## Configure continuous clicking while held

1. Connect/pair your Pro Micro in HWAutoClick. Click output uses the existing board; this update requires no reflash.
2. Select/add a binding with the chosen trigger and check its **On** box.
3. Select **Auto-click Left (while held)** or **Auto-click Right (while held)** (stored as RepeatLeft/RepeatRight for compatibility).
4. Set **CPS** and **Random ±ms**, or edit the linked **Min delay (ms)** and **Max delay (ms)**. For example, **80–120 ms** samples a new interval in that range between click requests, approximately 10 clicks/s over time. **97–103 ms** gives a smaller variation around 100 ms. Equal values give fixed timing.
5. Set the global click duration (for example 5 ms). The minimum interval must be at least click duration + 1 ms, with `1 ≤ minimum ≤ maximum ≤ 10000 ms`. Invalid settings stop output and show an error.
6. Close/pause the input monitor, check **Enable mappings**, then **Apply & save**. Hold the assigned button: the first click is requested immediately and repeating continues until release. Release cancels the next wait and invalidates unsent repeats. A fresh press starts again. Ctrl+Alt+F12 stops output.

Each binding has its own delay range. Existing settings that only specify CPS retain their original `1000/CPS` interval; older CPS/jitter fields are still read for compatibility, while explicit min/max values take precedence. CPS/randomness and min/max controls affect repeat actions, not ordinary single clicks or F24 taps. A dedicated Windows waitable timer is used for each pending repeat delay, with a fallback notice if high-resolution timing is unavailable. Requested timing is not a guarantee of USB/HID delivery timing: Windows scheduling, serial transport, and application processing add latency. The app drops superseded unsent repeat requests instead of replaying a burst when the serial worker catches up. An already transmitted command/report can still finish after release.

## On-PC acceptance

Record Windows/G HUB version, the wired/wireless connection, assigned actions, board firmware, and delay range. Verify native X1/X2 and mapped-key press/release, release/disable/emergency cancellation, G HUB profile switches, physical mouse removal, JSON persistence, and a loaded machine without replay bursts. Check actual click intervals with appropriate input/USB instrumentation if timing matters. Compare G6/G7 HID reports independently; do not assume a report layout from another Logitech model. Windows/native HID collection, the precise G6/G7 mapping, native timer cadence, and physical click delivery remain unrun in this Linux cloud.

The captured G6 mapping was regression-tested with the user-provided press/release bytes. Actual Record trigger, repeat cadence and click delivery for this new binding still need an on-PC check. First-click requests have no intentional wait, but OS/USB latency remains; randomized timing is not proof of human input.
