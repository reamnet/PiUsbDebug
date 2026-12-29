# PiUsbDebug local handoff

Work in Ubuntu WSL2 in ~/projects/PiUsbDebug on local/v3.0.11. Keep changes local until explicitly authorized. No Pi installer, gadget setup, real receiver operations, service changes, pushes or releases in this workflow.

## Verified baseline · 2026-12-29

GitHub HEAD, main and latest v3.0.10 resolve to a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007 (release 2026-12-14 UTC). Full checkout has 53 commits through that point, including imported HWAutoClick history and 11 Pi releases. The related reamnet/HWAutoClick repository is separate. No prior live implementation found.

Python 3.14.4, Node 26, g++, libusb and Git are local. Recreate ignored dependencies with `python3 -m venv artifacts/dev`, `artifacts/dev/bin/pip install evdev==2.0.0 playwright==1.66.1`, `artifacts/dev/bin/playwright install chromium` and Microsoft dotnet-install.sh with `--version 10.0.403 --install-dir "$PWD/artifacts/dotnet"`. Production remains Python 3.10+ on Raspberry Pi OS.

- `scripts/test-pi.sh` runs all modules including history with package-relative imports, JS syntax checks and installer syntax. Plain discover from pi_bridge breaks relative imports. Baseline 98 tests passed.
- `scripts/test-firmware.sh` passed 91 simulated checks.
- `artifacts/dotnet/dotnet run --project tests/HWAutoClick.Tests` passed 283 checks. Windows packaging and AVR board compilation are separate CI jobs.

## Architecture

install-pi.sh manages the root checkout and hwac-native service. mouse_runtime selects native FunctionFS C547 or portable settings.mouse-library.json profiles. native_passthrough queues physical input separately from desktop writes. native_repeat owns native mappings, settings.native-repeat.json and the web context. service.serve handles HTTP, CSRF and authentication. MotionDebug retains bounded raw data and freezes it for summary/export. MouseHistory checkpoints optional counters separately. ReleaseUpdater checks stable tags, verifies a clean fast-forward and stages managed restarts. Keep the release VERSION aligned with the published tag until release preparation.

Pending at baseline — live feed, opt-in LAN access, multi-press control, simulator, qualification and release notes.

## Live capture checkpoint

100 Pi tests and syntax checks passed. GET /api/motion-live?cursor=… returns changed bucket replacements, bounded to 200/300/400 bins. Capture tokens reset stale cursors. The first reader decodes retained reports, then all clients share incremental processing. Browser qualification pending.

## Network access checkpoint

101 Pi tests passed. Native, mouse library and custom dashboards share the same credential and separate dashboard-auth.json. The operator must supply the password to change access. Missing policy keeps network sign-in enabled. Local SSH mode remains unchanged. Rerunning the installer keeps the service policy in place and never imports a password-free policy from another account.

## Native toggle checkpoint

104 Pi tests passed. Gesture configuration is stored in the native profile. Session overrides avoid USB-thread disk writes, never arm automation, and require a fresh activation after enabling. Default gesture is off. The portable custom mouse schema and PullDown.sample movement calculations remain unchanged.
