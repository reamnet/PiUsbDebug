# HWAC Mouse Bridge for Raspberry Pi 4

```text
USB mouse or receiver ── USB-A ──> Raspberry Pi 4 ── USB-C data ──> Windows desktop
                                      │
                                   Ethernet
                                      │
                               Browser dashboard
```

**Upgrading an existing managed v3.0.10 Pi?** After stable publication, use **Software updates → Check for updates → Install v3.0.11**. See the [dashboard upgrade and recovery guide](../docs/PI-3.0.11-UPDATES.md), including the separate one-time return to main for detached testers. The [candidate procedure](../docs/PI-3.0.11-TEST.md) is for pre-release hardware testing only.

## Install the native Logitech bridge

On Raspberry Pi OS, open an SSH shell on the Pi. Stop any foreground bridge with Ctrl+C. Download the installer and run it:

```bash
curl -fsSL https://raw.githubusercontent.com/reamnet/PiUsbDebug/main/install-pi.sh -o "$HOME/piusbdebug-install.sh" &&
  sudo bash "$HOME/piusbdebug-install.sh"
```

The installer installs the runtime packages, clones or fast-forwards `main` under `/root/PiUsbDebug`, prepares USB peripheral mode on a Pi 4 Model B, and enables the native relay at boot. It preserves existing settings, G8 profiles, and the dashboard password. When launched with `sudo`, it copies missing service settings from the invoking user's HWAC settings directory. On a fresh install, the relay automatically selects a single Logitech `046d:c547` receiver. A saved receiver selection takes precedence.

If the installer reports that the USB device controller needs a reboot, run `sudo reboot` once. To let the installer reboot when needed, pass `--reboot` to the script. Keep the Logitech receiver connected to a Pi USB-A port and connect the Pi USB-C data connection to the Windows desktop.

Visit `http://<pi-ip>:8765` from a device on your network. Sign in as `hwac` and read the generated password on the Pi with `sudo cat /root/.config/hwac-pi/web-password`. The network dashboard uses HTTP. Use it on a trusted network. Run `systemctl status hwac-native.service` to see whether the bridge is ready and `journalctl -u hwac-native.service -n 50 --no-pager` for startup details. Use **Software updates** for stable bridge updates.

### Change the dashboard password

Sign in as `hwac` and select **Password & access** in the sidebar. Enter your current password and the new password twice. The new password takes effect immediately, so sign in again when prompted. The mouse bridge continues running during the change. If you forget the password, the same `sudo cat /root/.config/hwac-pi/web-password` command shows the current one on the Pi.

### Optional password-free network access

**Warning — Every device that can reach a password-free dashboard has full control, including changing mouse behavior, reading captures and requesting software updates.** Use only on a dedicated isolated network. Restrict TCP 8765 to trusted operator devices with firewall rules. Exclude guests and untrusted Wi-Fi clients. Never expose the dashboard through public routes or port forwarding. [HTTP Basic without TLS](https://www.rfc-editor.org/rfc/rfc7617#section-4) does not encrypt credentials. The dashboard also sends settings and captures over plain HTTP. Origin and form-token checks cannot restrict direct clients on a password-free network. An eligible update can interrupt USB and restart the service. The existing updater still requires a published stable tag matching the version on a clean, fast-forwardable main checkout. Prefer loopback with SSH on shared networks.

Network sign-in remains required by default on new and upgraded systems. Use the Pi IP address to change access. In password-free mode use the receiving IP, the system hostname or its local .local name. Arbitrary DNS aliases are rejected. In **Password & access**, enter the current password, confirm isolation and choose **Disable authentication**. To restore sign-in, enter the retained password and choose **Enable authentication**. Changes apply immediately. Live tabs refresh their warning and form token on the next successful poll. Reload stale forms after a switch. Host, origin and form-token checks still apply. Changing either access policy or password always requires the current password.

The service stores `dashboard-auth.json` beside `web-password`, independently of mouse profiles, exports and backups. Only `{"authentication_required": false}` opts out. Missing or invalid policy defaults to sign-in. To recover locally, remove the policy and restart the bridge during a maintenance window. The network API exposes the current boolean at `/api/access` under the same policy as the dashboard. The original SSH-only 127.0.0.1 listener retains its local access behavior.

### Update from the dashboard

The **Software updates** panel shows the installed version and the time of the last GitHub check. Select **Check for updates** to check immediately. Automatic checks reuse the last result for up to six hours. If a newer stable release is available, select **Install** next to the version. The Pi downloads and checks the release while the mouse bridge is still running. It then releases the USB gadget, applies the update, and restarts through systemd. The dashboard reconnects after the restart.

The updater preserves the G502 X settings, custom mouse library, and dashboard credentials. It fast-forwards a clean `main` checkout to the published tag. A checkout with local edits or divergent commits gets an error in the panel before the bridge stops. Installations older than v3.0.0 need to run the Pi installer once to gain the panel. Use the installer for system packages and boot setup as well.

### Build and share custom mouse profiles

1. Plug a USB mouse or wireless USB receiver into a Pi host port. Open **Mouse models** in the dashboard. When the default Logitech receiver is disconnected, the service opens the mouse library directly.
2. Under **Add a custom mouse**, name the model, select its USB mouse input, and choose **Create profile**. Select that profile in the dropdown and choose **Activate**. The service reconnects to Windows and remembers the selection across restarts.
3. Under **Learn buttons**, press one button at a time on the selected mouse. The reported input code highlights in the table. Give the button a name and choose an action. A reported button can also be used as the held-repeat trigger. Check **Scroll mappings**, **Repeat**, and **Pull-down** for the remaining mapping controls, then choose **Save mouse mappings**.
4. Select a custom model and choose **Export selected** to share its JSON. The other Pi can use **Import profile**, then choose the matching local USB mouse and **Activate**. Import adds the profile to the library without switching the active mouse.

The built-in **Logitech G502 X LIGHTSPEED · native** selection uses FunctionFS and the original G6–G9 mappings. Its saved G8 settings remain in `settings.native-repeat.json`. Select it again to restore that connection and its dashboard. Custom profiles use the generic USB bridge and are saved separately in `settings.mouse-library.json`. They can use the standard mouse button and wheel events Linux receives on the selected interface. Manufacturer-specific buttons may require a dedicated decoder. If a button generates no Linux event, it cannot be learned through this screen.

For community profiles, export from the dashboard and share the JSON with the hardware name. The version 1 `hwac-mouse-profile` format contains a display name, a USB vendor/product/interface ID, labels keyed by Linux button code, and mappings. Each user chooses their local receiver in the dashboard. Exports omit local device paths and dashboard credentials.

### Hardware compatibility

The bridge needs USB host mode for the physical receiver and an independent USB peripheral port for the desktop. Linux must expose a USB device controller with ConfigFS and FunctionFS support.

| Board | Native bridge suitability |
| --- | --- |
| Raspberry Pi 4 Model B | Tested with the Logitech C547 receiver. The installer sets up the boot overlay. |
| Raspberry Pi 3B and 3B+ | Their micro-USB port supplies power, and their USB-A ports are host-only in the stock layout. |
| Raspberry Pi Zero 2 W | Its one USB data port can serve either role. The stock board lacks a second independent data port. |
| Other Linux boards | Possible with separate host and peripheral ports. Configure the device controller for that board first and verify its USB and FunctionFS behavior. |

## Generic mouse bridge

The generic bridge exposes a standard USB mouse and supports common mouse buttons, wheel remapping, repeat, and pull-down. Its extended USB profile adds three buttons and horizontal scrolling. The manual setup below is for this generic bridge. Use the native installer above to retain the Logitech receiver interface and G HUB support.

## Set up the Pi

1. Install Raspberry Pi OS on a Pi 4. Enable SSH with an account you can log into over your wired network. Verify you can SSH in before changing the USB configuration.
2. Use a known-good USB-C data cable. Confirm the downstream port can supply the Pi's required 5 V power and carry USB data. A typical desktop port may supply too little current. Use a properly powered data connection when needed and check for undervoltage on the Pi. Keep a second mouse attached directly to the desktop for initial testing.
3. Add the following under the applicable `[all]` section of `/boot/firmware/config.txt` on current Raspberry Pi OS, then reboot.

   ```ini
   dtoverlay=dwc2,dr_mode=peripheral
   ```

4. On the Pi, plug the receiver into USB-A. Clone PiUsbDebug, install the event-device bindings, and check that the USB device controller and receiver are present.

   ```bash
   sudo apt update
   sudo apt install git python3-evdev
   git clone --branch main --single-branch https://github.com/reamnet/PiUsbDebug.git ~/PiUsbDebug
   cd ~/PiUsbDebug
   ls /sys/class/udc
   ls /dev/input/by-id/*-event-mouse /dev/input/by-path/*-event-mouse
   ```

5. Start the USB gadget. The example VID/PID is the Linux gadget test identity for local prototyping. Use IDs assigned to you for distribution. The script uses a fresh bridge identity and Windows may label it **HID-compliant mouse**.

   ```bash
   sudo bash pi_bridge/gadget.sh start 0x1d6b 0x0104
   ```

6. Give the trusted Pi login account access to the mouse event device and the new HID gadget. The `input` group can read input devices on the Pi. Log back in over SSH after adding the group. Use the gadget node printed in step 5 if it differs from `/dev/hidg0`.

   ```bash
   sudo usermod -aG input "$USER"
   sudo chown "$USER" /dev/hidg0
   ```

7. From the checkout on the Pi, launch the bridge as your regular user. It keeps settings in `~/.config/hwac-pi/settings.json`. Leave it running during the test.

   ```bash
   python3 -m pi_bridge.service
   ```

## Configure it from Windows

From PowerShell, use the Pi login and Ethernet hostname or IP address. Leave this connection open and visit **http://127.0.0.1:8765** in your Windows browser.

```powershell
ssh -N -L 8765:127.0.0.1:8765 your-pi-user@your-pi-address
```

The settings server listens on the Pi's loopback interface. SSH authenticates and encrypts the network connection, and the page changes settings without placing a control port on the LAN. Select the receiver, then choose **Apply settings**. Check movement, normal clicks, wheel scrolling, and side buttons in Windows before enabling automation.

To test repeat, enable it with **Side** as the trigger and **Left** as the output. The defaults request 40–60 ms holds and 110–160 ms between the start of successive clicks. Enable **Keep the trigger press on the Pi** to keep that physical button from reaching Windows while repeat is enabled. To test pull-down, enable it and hold both physical main buttons. Applying settings or reconnecting cancels active automation until a fresh physical trigger.

### Map a Logitech G502 X Lightspeed RGB

Under **Button and wheel mapping**, press one physical control and refresh the page to check **Last control**. Leave the settings form unapplied while identifying controls. Then choose an output for each row and select **Apply settings**. A button can pass through, do nothing, hold another mouse button, or send one wheel step when pressed. Each wheel direction can be forwarded, redirected, or ignored. Repeat continues to use the physical trigger button and pull-down continues to use the physical left/right chord.

The selected Linux mouse interface determines which extra buttons are available. A DPI, profile, or other control handled inside the mouse or receiver might produce no Linux button event. If a button never appears, share the mouse model, the button you pressed, and **Receiver details** from the settings page. That panel identifies the selected USB interface and the other interfaces on the same receiver. Windows still sees the bridge's generic mouse at this stage.

For the captured **G502 X RGB receiver profile (046d:c547, paired slot 1)**, enable **G502 X G6–G9** and apply settings. The four Logitech buttons then appear as mapping rows and repeat-trigger choices. G6 is DPI Shift. Assigning a bridge action does not suppress any DPI or profile action performed inside the mouse. The Pi service account needs read access to the same vendor `/dev/hidrawN` node shown by the capture tool. Leave this profile off for other mouse models sharing the receiver ID.

#### Diagnose missing controls on receiver 046d:c547

While the bridge is running, open a second SSH session and run the capture from the Pi checkout:

```bash
cd ~/PiUsbDebug
python3 -m pi_bridge.logitech_capture --seconds 45
```

Press and release G6, G7, G8, G9, and DPI Shift in that order, with a few seconds between each control. Note any DPI or profile changes and include the order when sharing the output. The tool reads unsolicited device notifications from the selected receiver's vendor HID interface and leaves receiver settings alone. If the Pi login cannot read the raw HID node, use:

```bash
sudo python3 -m pi_bridge.logitech_capture --config "$HOME/.config/hwac-pi/settings.json" --seconds 45
```

Some controls act inside the mouse. If they produce no default notification, Solaar can query supported HID++ features on the Pi. Read-only discovery starts with `solaar show` and `solaar config "DEVICE NAME" divert-keys`, using the device name from `show`. Diverting a control can replace its normal action with a HID++ notification. Leave DPI controls in **Regular** mode while testing their built-in behavior.

### Check native passthrough support

A native USB proxy has to handle the receiver's USB interfaces, class and vendor requests, and reports in both directions before selectively intercepting a control. The generic bridge and the captured G6–G9 mappings use a separate USB gadget and do not expose those interfaces to G HUB. Check the Pi's installed kernel before trying a native proxy:

```bash
uname -r
ls /sys/class/udc
modinfo -F filename raw_gadget
modinfo -F filename gadgetfs
ls -l /dev/raw-gadget
```

A missing `/dev/raw-gadget` node can mean the module is unloaded or unavailable. The commands above only inspect the system and can be run while the mouse bridge is active. A native experiment will need exclusive use of the Pi's USB device controller and should first verify ordinary mouse input and G HUB traffic with all interception off.

#### Try the three-interface GadgetFS probe

For Pi kernels with GadgetFS, start with the read-only command while the regular bridge is running:

```bash
cd ~/PiUsbDebug
python3 -m pi_bridge.gadgetfs_probe
```

It reads the selected C547 receiver's configuration from Linux and reports its interface endpoints and HID report descriptor lengths. GadgetFS has a 256-byte control transfer limit which can prevent forwarding a longer descriptor.

If the read-only check succeeds, keep another mouse directly attached to Windows, leave the receiver on the Pi's USB-A port, and stop the regular bridge with Ctrl+C. Run the following as root on the Pi:

```bash
bash pi_bridge/gadget.sh stop
modprobe gadgetfs
mkdir -p /run/hwac-gadgetfs
mount -t gadgetfs gadgetfs /run/hwac-gadgetfs
python3 -m pi_bridge.gadgetfs_probe --bind-test
```

The 30-second probe uses the generic Linux gadget test ID and the receiver's three interrupt IN endpoint layouts. It exposes generic HID descriptors and never forwards traffic from the receiver. The useful result is the terminal reporting that the host configured endpoints 81, 82, and 83 and read all three HID report descriptors. This tests GadgetFS enumeration independently of Logitech traffic and is not a G HUB test.

When the probe exits, restore the working bridge:

```bash
umount /run/hwac-gadgetfs
bash pi_bridge/gadget.sh start 0x1d6b 0x0104
python3 -m pi_bridge.service
```

If you were using the extended profile, add `--extended` to the start command again. For a non-root bridge account, restore that account's access to the recreated `/dev/hidgN` node before launching the service.

#### Try native receiver forwarding

Once the generic GadgetFS probe passes, the native test can use the connected C547 receiver's device identity, HID descriptors, and three interrupt IN endpoints. It forwards reports and HID control requests without remapping. GadgetFS uses full-speed USB for this test and requires remote wake to be omitted from the forwarded configuration. It cannot relay all upstream OUT error statuses or arbitrary vendor control requests. G HUB recognition still needs a Windows hardware test.

Use only the selected C547 receiver, keep a second mouse connected directly to Windows, and use an SSH session on the Pi. The runtime library `libusb-1.0-0` is required. If it is missing, install it with `apt install libusb-1.0-0`. Run a preflight as root while the normal bridge remains active:

```bash
cd ~/PiUsbDebug
git pull --ff-only origin main
python3 -m pi_bridge.native_passthrough
```

If the regular service uses a different account, pass its saved settings with `--config /home/your-user/.config/hwac-pi/settings.json`. The preflight checks the attached receiver without claiming its interfaces. To run the timed native test, stop the normal service with Ctrl+C and then run these commands as root:

```bash
bash pi_bridge/gadget.sh stop
modprobe gadgetfs
mkdir -p /run/hwac-gadgetfs
mountpoint -q /run/hwac-gadgetfs || mount -t gadgetfs gadgetfs /run/hwac-gadgetfs
python3 -m pi_bridge.native_passthrough --connect --seconds 120
```

Check Device Manager for the receiver, try moving and clicking, and check whether G HUB shows the mouse. The relay exits when the timer expires or on Ctrl+C. Restore the regular bridge using the same commands as after the GadgetFS probe above.

If G HUB recognizes the mouse but a setting does not take effect, run the native test with `--trace-hidpp`. Change one setting and note which one you changed. The trace shows HID++ command and reply headers with their feature, function, and software IDs, plus any receiver error code. Report payloads are omitted. An accepted USB write can still be followed by a HID++ error or no reply.

#### Try FunctionFS for interrupted G HUB requests

If standard mouse input works through GadgetFS but G HUB discovery fails on an interrupted control write, stop the regular bridge or native relay first. As root, run:

```bash
cd ~/PiUsbDebug
git pull --ff-only origin main
bash pi_bridge/gadget.sh stop
if mountpoint -q /run/hwac-gadgetfs; then umount /run/hwac-gadgetfs; fi
modprobe libcomposite
python3 -m pi_bridge.native_passthrough --backend functionfs --connect --seconds 120 --trace-hidpp
```

FunctionFS queues each USB control write when the relay reads it rather than prequeuing the data in GadgetFS. The relay creates and removes a separate gadget for the timed test. When it reports that Windows enabled the receiver interfaces, reopen G HUB and try one DPI change if the mouse appears. Record any FunctionFS interruption and whether the seven-byte HID++ write is accepted and receives a reply. The physical Windows test is still required.

#### Compare desktop USB high speed

The native boot service requests high-speed USB with a 125 µs mouse polling interval. Standard full-speed descriptors remain available if the link negotiates full speed. The physical Logitech receiver still determines how often new reports arrive, and G HUB control traffic continues through the same relay. A dashboard update or checkout update takes effect the next time the existing service starts.

On an installed Pi, check the negotiated speed in **Diagnostics → Desktop USB** and capture a **Motion trace**. To compare with full-speed USB, temporarily stop the service and run this three-minute test from SSH.

```bash
sudo bash -c '
  cd /root/PiUsbDebug || exit
  systemctl stop hwac-native.service || exit
  trap "systemctl start hwac-native.service" EXIT
  python3 -m pi_bridge.native_passthrough --backend functionfs --connect --seconds 180 \
    --enable-mappings --listen 0.0.0.0 --desktop-usb full-speed --config /root/.config/hwac-pi/settings.json
'
```

When the test ends or you press Ctrl+C, the service starts again with its regular options. During the test, verify **Desktop USB** shows `full-speed` and a **1,000 µs advertised mouse interval**. Capture another motion trace under the same conditions and compare **Desktop write duration**. Check G HUB and G8 at both speeds.

To force full-speed at boot, run `sudo systemctl edit hwac-native.service` and add the following override for the standard install. If your service already has a customized command, keep its arguments and append `--desktop-usb full-speed`.

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -m pi_bridge.native_passthrough --backend functionfs --connect --forever --enable-mappings --listen 0.0.0.0 --config /root/.config/hwac-pi/settings.json --desktop-usb full-speed
```

Run `sudo systemctl restart hwac-native.service` to apply the override.

#### Repeat clicks through the native Logitech mouse

Start with a working FunctionFS connection. Stop the relay with Ctrl+C and run the following from the Pi checkout as root:

```bash
git pull --ff-only origin main
modprobe libcomposite
python3 -m pi_bridge.native_passthrough --backend functionfs --connect --seconds 180 --enable-mappings
```

Move the mouse once, then hold G8. By default the Pi sends left-button presses and releases through the Logitech mouse interface. The rate is 13 clicks per second with ±10% variation and a 35–50 ms button hold. Release G8 to stop. Normal movement, scrolling, and physical button inputs still flow during repeat. Holding physical left keeps left down while repeat runs.

Use the same SSH tunnel as for the regular bridge to open the native settings at `http://127.0.0.1:8765/`. Select G6, G7, G8, or G9 as the trigger and choose any button listed for the receiver's mouse report. The settings page also shows the last detected G6–G9 transition after refresh. Repeat settings apply during the test and are saved in `settings.native-repeat.json` beside the default `settings.json`. Use `--port` if the tunnel uses a different Pi port.

Use **Mouse sequence** to run several mouse-button clicks. For example, enter `Left 35 40` on one line and `Right 45 70` on the next to alternate buttons with separate hold times and release gaps. The times are in milliseconds. In repeat mode, releasing the trigger cancels the sequence. Physical movement passes through while it runs.

The **Hide the trigger** option clears the chosen bit in the captured Logitech button notification. The receiver's HID++ commands and replies continue through the relay for G HUB. The mouse may still perform DPI changes or other actions configured on board. The native mapping currently uses the captured G502 X notification layout. Run the same FunctionFS command without `--enable-mappings` for plain forwarding.

If movement stutters in native mapping mode, move the mouse continuously for a few seconds and stop the relay with Ctrl+C. The terminal prints recent receiver intervals, time spent before submitting to Windows, and desktop write durations as median, 95th percentile, and maximum. The mouse report queue wait count shows how often Windows forwarding fell behind the receiver during the run.

For cursor jumps, open **Diagnostics → Motion trace and input graphs**. Choose a 10-, 30-, or 60-second **Capture window** and select **Start capture**. To give yourself time to get ready, enter a **Start delay** of up to 3,600 seconds. **Start rolling** keeps the most recent selected window until you select **Stop**. Both modes run on the Pi when the dashboard tab is closed. A service restart clears the raw capture. **Download diagnostics** includes the trace, timing, peak X/Y reports, and recent Logitech button transitions seen during the capture.

Graphs appear automatically during a capture while this panel is open and on screen. They refresh about once per second. Switching tabs or collapsing the panel pauses graph requests. Reopen it to catch up without stopping the capture. Each browser can choose its own view. Live time is relative to the displayed window, with a partial bucket at the right edge.

After a timed capture ends or you stop rolling, select **Show graphs** to inspect the final capture. Switch between X/Y movement, vertical and horizontal scroll, button presses (including G6–G9), report counts, and USB timing. The graph uses 50–150 ms buckets based on capture length. Movement shows the largest signed report per bucket, timing shows the maximum delay, and scroll shows the net counts. Use the time slider to read the receiver and desktop values for a bucket. **Download capture (JSON)** exports the ungrouped input samples, generated reports, and timing in microseconds. The Pi keeps one bounded capture in memory and decodes the graph data only when requested. The dashboard draws the graphs in the browser.

Open **Diagnostics → Lifetime mouse totals** and select **Enable lifetime logging** to keep report and queue-wait totals across reboots. The daily graph contains the most recent 30 UTC days with activity. The Pi samples the existing counters every minute and saves changes at most every five minutes during normal operation, plus at a clean shutdown. Use **Download lifetime totals (JSON)** to export the daily and all-time aggregates. A sudden power loss can lose the updates since the most recent save.

- **Physical reports with changed X/Y** compares what arrived from the receiver with what the Pi sent to the desktop. Native motion keeps the receiver's counts unless a configured helper such as pull-down or cursor wiggle adds movement. Compare the generated motion count as well.
- **Receiver motion gap** and **Desktop motion gap** report the timing of reports containing movement. The desktop timestamp marks a completed USB write on the Pi. Gaps over 100 ms are excluded from both interval summaries. Compare these with the queue delay to look for reports arriving in clusters on either side of the Pi.
- The trace reports relative HID counts. If the reports match and the queue stays short, compare the active DPI profile in G HUB and Windows **Enhance pointer precision**. Hardware DPI up, down, or shift can change the receiver counts when its original assignment remains active on the mouse.

Stop the service with Ctrl+C on the Pi. To remove the mouse interface from Windows, run `sudo bash pi_bridge/gadget.sh stop`. After reboot, rerun the gadget start, gadget ownership, and service launch steps.

#### Use the native dashboard

- **Bindings** offers repeat, once-per-press click or sequence, and hold until release. Choose any detected physical mouse button or a captured G6–G9 control. **Use last press** selects the last button the Pi received. Timed clicks can use different hold and rate ranges, with optional cursor wiggle. **Pause automation** releases generated button holds and restores ordinary passthrough.
- **Remapping** offers passthrough, hold, click, or ignore for individual physical and Logitech buttons, plus wheel direction mappings. Logitech DPI or profile actions stored in the mouse can still run onboard.
- **Movement** configures pull-down while physical left and right are held. Turn on **Also activate with the repeat-click trigger** to activate pull-down for the full time an enabled **Repeat while held** binding is active, including the gaps between clicks. Set speed, speed variation, and angle variation, or store and load named presets. Set **Hold to pause pull-down** to a physical button or Logitech G6–G9 to pause either activation method. Release the pause button to resume if a trigger is still active. **Pause button input** can follow the existing mapping, pass the original button through even if remapping or trigger suppression would hide it, or block it. Separate click bindings and onboard mouse actions still run.
- **Profiles** stores complete mouse settings by name. Load a profile, then enable automation and apply it when ready. Export or import JSON to move settings and presets between installs. Import pauses automation so you can review the settings.
- **Multi-press toggle** under Movement is off by default. Choose a physical or Logitech G6–G9 control, 2–8 presses and a total window of 100–5,000 ms (defaults to three presses within 600 ms). Each new down counts once, with a release between presses. Other mappings and on-board actions still run, so choose a button that is convenient and safe to press repeatedly. Generated clicks never count. Pause automation disables the gesture. Turning pull-down on while an activation chord or repeat is held requires release before it can move.
- The toggle changes the running session. The status and unedited Enabled checkbox follow it. **Apply & save** persists the checkbox and gesture in the native profile. Applying settings, loading a profile or restarting replaces the session override. The status API shows live pull-down while the settings backup keeps saved values.
- **Diagnostics** displays recent input, live USB report counts and timings, and a browser CPS test. Select the button and duration, start the test, then click in the test area. The results measure clicks that reached the browser. Download diagnostics for a snapshot of the bridge and recent input.

#### Start the native relay at boot

After the timed FunctionFS test works, stop it with Ctrl+C. From the root shell on the Pi, install the systemd unit once:

```bash
cd /root/PiUsbDebug
git pull --ff-only origin main
install -m 0644 pi_bridge/hwac-native.service /etc/systemd/system/hwac-native.service
systemctl daemon-reload
systemctl enable hwac-native.service
systemctl restart hwac-native.service
```

The unit uses `/root/PiUsbDebug` and `/root/.config/hwac-pi/settings.json`. If you ran the working test from a different checkout or used `--config`, set `WorkingDirectory` and the `--config` path in the installed unit to match. The relay loads `settings.native-repeat.json` next to the selected settings file, so the G8 controls saved through the web page apply at boot.

Open `http://<pi-ip>:8765` from any machine that can reach the Pi. Sign in as **hwac** with the password generated on the Pi. From the root shell, run `cat /root/.config/hwac-pi/web-password` to read it. The unit listens on every IPv4 interface. The dashboard uses HTTP, so use direct access on a trusted network. For loopback-only access through SSH, set `--listen 127.0.0.1` in the installed unit, reload systemd, and restart the service.

The service runs without a timer. It waits for Windows to connect, and systemd restarts it after five seconds when the relay exits after a USB disconnect or a receiver error. Use `systemctl status hwac-native.service` to check it and `journalctl -u hwac-native.service -f` for live logs. After pulling a code update, apply it with `systemctl restart hwac-native.service`. Use `systemctl disable --now hwac-native.service` to stop it and remove automatic startup.

## Replace the USB descriptor after an update

If Windows reports Device Manager Code 10 and says the HID Report Descriptor failed validation, stop the Python service with Ctrl+C, then update and rebind the gadget from the Pi checkout. Rebinding disconnects and reconnects the USB function, so the desktop can read the updated descriptor without a Pi reboot.

```bash
cd ~/PiUsbDebug
git pull --ff-only origin main
sudo bash pi_bridge/gadget.sh stop
sudo bash pi_bridge/gadget.sh start 0x1d6b 0x0104
sudo chown "$USER" /dev/hidg0
python3 -m pi_bridge.service
```

Use the gadget node reported by the start command if it differs from `/dev/hidg0`. Start with the standard profile and confirm Windows sees a working mouse. If you need the extra buttons as desktop output or horizontal scrolling, stop the service and gadget again, add `--extended` to the gadget start command, and relaunch the service. Either profile can use the extra physical buttons as local triggers. If Code 10 persists, compare the active bytes with `sudo od -An -tx1 /sys/kernel/config/usb_gadget/hwac_mouse/functions/hid.usb0/report_desc`.

## Check pointer delay

Refresh the settings page after moving the mouse. It reports the desktop USB link speed, queue resets, and clipped movement batches. A fast receiver can deliver several samples before Windows polls again. The bridge combines pending movement within each button state and caps very large bursts to avoid replaying stale cursor movement.

For a lag test, disable repeat and pull-down, move the mouse continuously for 10 seconds, then refresh the page. **Motion timing** shows the median, 95th percentile, and maximum of recent samples:

- **Receiver event interval** shows how often Linux receives movement events during active motion. Long gaps of 250 ms or more are excluded to reduce the effect of idle time.
- **Linux event to bridge read** measures how long events waited on the Pi before the bridge read them. This line requires monotonic timestamps from the receiver's Linux event device.
- **Bridge read to HID submit** measures the Pi's processing and report-queue delay. A coalesced report retains the timestamp of its oldest movement sample.
- **HID submit to writable again** measures when the Linux gadget is ready for another report. It can include USB polling and thread scheduling. It does not measure Windows cursor rendering.

Try the same receiver plugged directly into Windows for comparison. If available, test a wired mouse through the Pi too. This helps distinguish receiver behavior from delays in the bridge.

On Raspberry Pi's Linux HID gadget driver, a **full-speed** link can have a 10 ms mouse polling interval. A **high-speed** link can use a 1 ms interval. If the status shows `full-speed`, try a different direct desktop port or a cable that supports USB high-speed data, using a suitable power source.

For an update that changes only the Python bridge, stop it with Ctrl+C and run `git pull --ff-only origin main` and `python3 -m pi_bridge.service` from the Pi checkout. The existing mouse gadget can stay bound during this update.

## Validation

From the repository root, run the Pi bridge tests:

```bash
python3 -m unittest pi_bridge.test_bridge pi_bridge.test_gadgetfs_probe pi_bridge.test_native_passthrough \
  pi_bridge.test_functionfs_passthrough pi_bridge.test_native_repeat pi_bridge.test_mouse_profiles \
  pi_bridge.test_release_update pi_bridge.test_dashboard_auth pi_bridge.test_motion_debug pi_bridge.test_mouse_history
bash -n pi_bridge/gadget.sh
```

The tests cover HID packet generation, button ownership, settings, profile portability, simulated GadgetFS and FunctionFS report forwarding, and release application in a temporary Git checkout. USB enumeration, receiver compatibility, and latency still require a physical Pi 4 and desktop.

### Local dashboard simulation

Run `python3 -m scripts.simulate_dashboard` from the repository root and open [the simulated dashboard](http://127.0.0.1:8876/#diagnostics). It binds to loopback, creates temporary settings and generates synthetic C547 input without accessing USB. Add `--auth` to test password controls. Press Ctrl+C to stop. The [WSL handoff](../docs/WSL-HANDOFF.md) describes browser tests, benchmarks and outstanding hardware checks.

### Publish a PiUsbDebug release

Set `pi_bridge/VERSION` to the stable tag, run the Pi bridge tests, and push the source to `main`. Publish a release from that commit. For example, with `v3.1.0` in `pi_bridge/VERSION` and the release commit checked out on `main`:

```bash
gh release create v3.1.0 --repo reamnet/PiUsbDebug --target "$(git rev-parse HEAD)" --latest
```

For a candidate, use a separate tag such as `v3.1.0-rc.1` and publish it with `--prerelease`. The dashboard offers stable published releases. The release tag must match the source version and point to a commit reachable from `main`.
