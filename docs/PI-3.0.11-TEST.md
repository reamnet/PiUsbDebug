# PiUsbDebug v3.0.11 physical test guide

**For ordinary stable upgrades and for returning detached testers to main, use the [dashboard upgrade guide](PI-3.0.11-UPDATES.md).**

This is a candidate for an existing Raspberry Pi 4 Model B installation. The production installer follows main. The dashboard updater requires a clean main checkout and a newer published stable tag. Neither selects an unpublished branch. The procedure below leaves main at v3.0.10, keeps the existing service definition and boot configuration, and checks out the test commit in detached HEAD mode.

## Before switching

- Use SSH with sudo. Keep a separate mouse attached to the desktop. Save any raw capture you need. Pause automation, release controls, and close dashboard tabs before switching. The service stop interrupts USB and clears volatile captures.
- Confirm the existing installation uses /root/PiUsbDebug, /root/.config/hwac-pi/settings.json and hwac-native.service. This helper targets a clean main at a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007 with an existing web-password and Python 3.10+. For a different layout or revision, stop and review the differences. Do not reset local work.
- Keep the Pi isolated. Do not expose HTTP port 8765 to guests or the internet. Record the v3.0.10 desktop link speed, queue waits, timings, profile selection and lifetime counts for comparison.

```bash
sudo git -C /root/PiUsbDebug status --short --branch
sudo git -C /root/PiUsbDebug rev-parse HEAD
sudo systemctl is-active hwac-native.service
sudo systemctl show -p WorkingDirectory -p ExecStart hwac-native.service
```

## Install the candidate

Use the full 40-character SHA from the qualification report when prompted. This explicit fetch also works with the single-branch clone made by install-pi.sh. The script verifies the pinned branch tip before running its helper. A changed tip aborts the command.

```bash
read -r -p 'Qualified v3.0.11 commit: ' candidate
sudo bash -euo pipefail -c '
  cd /root/PiUsbDebug
  git fetch --no-tags https://github.com/reamnet/PiUsbDebug.git refs/heads/local/v3.0.11
  test "$(git rev-parse FETCH_HEAD)" = "$1"
  git show "$1:scripts/pi_candidate.py" | /usr/bin/python3 -B - install "$1"
' bash "$candidate"
```

The helper locks out concurrent installers, stops the service, copies the complete configuration into a private /root/piusbdebug-before-install-* directory, switches code and starts the service. Save the printed path. The backup contains credentials. Keep it root-only and do not upload it. The checkout switch does not edit the service configuration. Normal activity can advance counters and update timestamps.

Verify the checked-out SHA, version and service after each switch. Allow time for startup and watch for a restart loop.

```bash
sudo git -C /root/PiUsbDebug rev-parse HEAD
sudo cat /root/PiUsbDebug/pi_bridge/VERSION
sudo systemctl show -p ActiveState -p SubState -p NRestarts -p MemoryCurrent hwac-native.service
sudo journalctl -u hwac-native.service -n 50 --no-pager
```

## Acceptance checklist

1. Confirm the dashboard reports v3.0.11, login is required in a fresh browser and the existing password works. Check the native profile, custom library, motion presets and lifetime totals. The toggle should initially be off on migrated profiles.
2. With automation paused, check C547 enumeration, G HUB, physical buttons, wheel, horizontal scroll, G6–G9 and movement at rest and under load. Confirm the desktop USB speed and compare latency and queue waits with the baseline. Check replug recovery with all buttons released.
3. Test delayed, timed and rolling captures at 10, 30 and 60 seconds. In two browsers select different graphs, collapse one, then close both for longer than a window while moving the mouse. Reconnect, confirm recent input, stop and export diagnostics and raw JSON. Check for no gaps attributable to refresh, sustained growth or increasing queue waits. Compare first open after a full 60 seconds with steady updates. Sample CPU and resident memory using the command below.
4. In a safe local test area, verify normal mappings, held-repeat release, hold-to-pause and emergency Pause. Test a deliberately configured spare button, press count and window. A held press counts once. Enabling while an activation trigger is held must wait for release. Pause must release generated holds and prevent toggling. Check the saved profile after reloading, then return to the original settings.
5. Only on an isolated test network, use **Password & access** with the current password and isolation confirmation. Verify the warning, a fresh client's read access and a harmless write such as Pause. All reachable clients can edit mappings, arm automation, switch profiles and request eligible updates. Re-enable login and verify an anonymous session receives HTTP 401 and the original password works. Check for updates without installing. Do not use the production installer during this test.
6. Check custom profile selection and return to native. Confirm lifetime totals survive an operator-controlled service restart. Record OS and kernel, receiver model, desktop link speed, results, timings and any failures. Do not include authentication headers, configuration backups or raw personal input in reports.

```bash
sudo ps -p "$(sudo systemctl show -p MainPID --value hwac-native.service)" -o pid,etime,pcpu,rss,comm
```

## Roll back offline to v3.0.10

Pause and release controls again if possible. Use the same full candidate SHA even in a new SSH session. This command works with a failed candidate service as long as the checkout is clean and at the pinned revision.

```bash
read -r -p 'Qualified v3.0.11 commit: ' candidate
sudo /usr/bin/python3 -B /root/PiUsbDebug/scripts/pi_candidate.py rollback "$candidate"
```

The helper takes a second private snapshot under /root/piusbdebug-before-rollback-*, returns to the unchanged main and strips the three unsupported pull_toggle_* fields from the live native settings and nested profiles. It checks the converted file with the v3.0.10 parser before replacing it. The snapshot retains the complete candidate settings and access policy. The active policy file is removed so sign-in remains required on future upgrades. Current credentials, ordinary mapping changes, portable profiles and statistics stay in place. A detached-commit warning on switch is expected.

Repeat the version and service checks. Expect v3.0.10 on main at a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007. Verify login, profile selection, totals and physical input again. If the switch failed, inspect HEAD and the journal before taking action. A failed conversion can leave the candidate stopped. Do not feed a v3.0.11 backup to v3.0.10. For emergency recovery of the original native profile only, after confirming v3.0.10 is checked out, use the **before-install** snapshot and keep the current file separately. Restoring old settings can re-arm automation.

```bash
read -r -p 'Full before-install recovery directory: ' backup
sudo bash -eu -c '
  test "$(git -C /root/PiUsbDebug rev-parse HEAD)" = a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007
  test -f "$1/hwac-pi/settings.native-repeat.json"
  systemctl stop hwac-native.service
  cd /root/.config/hwac-pi
  if test -f settings.native-repeat.json; then
    cp -a settings.native-repeat.json "$(mktemp /root/piusbdebug-rescue-XXXXXXXX)"
  fi
  install -m 0600 "$1/hwac-pi/settings.native-repeat.json" settings.native-repeat.json
  systemctl start hwac-native.service
' bash "$backup"
```
