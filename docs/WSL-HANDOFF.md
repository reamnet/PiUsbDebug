# PiUsbDebug local handoff

Use the repository root in Ubuntu WSL2 on local/v3.0.11. Only publication of the qualified candidate branch is authorized. Leave main, release tags, GitHub releases and physical equipment unchanged. See the [physical qualification guide](PI-3.0.11-TEST.md) for operator-run commands.

## Verified baseline · 2026-12-29

GitHub HEAD, main and latest v3.0.10 resolve to a7ac9ea78f0a66ec4ffe282d65b2f4237bf59007 (release 2026-12-14 UTC). Full checkout has 53 commits through that point, including imported HWAutoClick history and 11 Pi releases. The related reamnet/HWAutoClick repository is separate. No prior live implementation found.

Python 3.14.4, Node 26, g++, libusb and Git are local. Recreate ignored dependencies with `python3 -m venv artifacts/dev`, `artifacts/dev/bin/pip install evdev==2.0.0 playwright==1.66.1`, `artifacts/dev/bin/playwright install chromium` and Microsoft dotnet-install.sh with `--version 10.0.403 --install-dir "$PWD/artifacts/dotnet"`. Production remains Python 3.10+ on Raspberry Pi OS.

- `scripts/test-pi.sh` runs all modules including history with package-relative imports, JS syntax checks and installer syntax. Plain discover from pi_bridge breaks relative imports. Baseline 98 tests passed.
- `scripts/test-firmware.sh` passed 91 simulated checks.
- `artifacts/dotnet/dotnet run --project tests/HWAutoClick.Tests` passed 283 checks. Windows packaging and AVR board compilation are separate CI jobs.

## Architecture

install-pi.sh manages the root checkout and hwac-native service. mouse_runtime selects native FunctionFS C547 or portable settings.mouse-library.json profiles. native_passthrough queues physical input separately from desktop writes. native_repeat owns native mappings, settings.native-repeat.json and the web context. service.serve handles HTTP, CSRF and authentication. MotionDebug retains bounded raw data and freezes it for summary/export. MouseHistory checkpoints optional counters separately. ReleaseUpdater checks stable tags, verifies a clean fast-forward and stages managed restarts. VERSION is prepared for v3.0.11. A matching stable tag and publication remain pending.

Local checkpoints on this branch include 2f5a1ee (baseline), 0dafd3f (graphs), 640591d (network access), 67e3c7e (toggle) a331b1c (qualification) and 7d2c04c (initial notes). Use `git log --oneline main..HEAD` for the complete list.

## Live capture checkpoint

100 Pi tests and syntax checks passed. GET /api/motion-live?cursor=… returns changed bucket replacements, bounded to 200/300/400 bins. Capture tokens reset stale cursors. The first reader decodes retained reports, then all clients share incremental processing.

## Network access checkpoint

101 Pi tests passed. Native, mouse library and custom dashboards share the same credential and separate dashboard-auth.json. The operator must supply the password to change access. Missing policy keeps network sign-in enabled. Local SSH mode remains unchanged. Rerunning the installer keeps the service policy in place and never imports a password-free policy from another account.

## Native toggle checkpoint

104 Pi tests passed. Gesture configuration is stored in the native profile. Session overrides avoid USB-thread disk writes, never arm automation, and require a fresh activation after enabling. Default gesture is off. The portable custom mouse schema and PullDown.sample movement calculations remain unchanged.

## Local qualification · 2026-12-29

The local suite passed 106 Pi tests, 91 firmware simulation checks and 283 .NET checks. JS syntax and shell syntax passed. Chromium 161 passed the browser test with a second narrow-screen client, delayed rolling capture, collapsed-panel polling stop, reconnect, JSON export, native settings, password-free writes, live warning and form-token refresh, Pause in an existing tab and restored login.

Run these commands from the repository root.

```bash
PYTHON=artifacts/dev/bin/python scripts/test-pi.sh
scripts/test-firmware.sh
artifacts/dotnet/dotnet run --project tests/HWAutoClick.Tests
artifacts/dev/bin/python -m scripts.test_dashboard
artifacts/dev/bin/python -m scripts.benchmark_graphs
artifacts/dev/bin/python -m scripts.benchmark_graphs 60 10800 4
artifacts/dev/bin/python -m scripts.test_candidate
artifacts/dev/bin/python -m scripts.simulate_dashboard
```

The release rehearsal uses a temporary clone, mocked service calls and a disposable upstream. Run it with main at the original baseline and the candidate branch checked out. A simulator left running from an earlier checkout serves its original loaded code. Start a new one on a free port for each revision.

The demo listens on http://127.0.0.1:8876/#diagnostics using the existing local-only access mode. Choose **Motion trace and input graphs** and **Start rolling**. Try **G9** with the default three presses to use the simulated G9 bursts. Ctrl+C stops a foreground demo. Add `--auth --port 8877` to exercise network sign-in on loopback with user hwac and the temporary password file printed at startup. The simulator uses disposable settings, synthetic movement, button and scroll reports, and simulated timings. It omits hardware, managed updates and the device library. Test suites cover those backends with mocks and temporary repositories.

### Graph measurements

Accelerated Python 3.14 WSL2 x86-64 run. Each process generated three window lengths at 1,000 reports/s with 5% desktop overlays and four vendor reports/s. Two clients requested data each simulated second after the first full window. CPU includes incremental aggregation and JSON encoding. Bytes are response bodies per client, excluding HTTP, normal status traffic, rendering and post-stop export. RSS includes the Python interpreter, simulator and bounded raw capture, measured as peak increase over the pre-capture high-water mark.

| Window | First read CPU / bytes | Mean update CPU / bytes | Extra client CPU | Peak RSS / increase |
| --- | ---: | ---: | ---: | ---: |
| 10 s | 49 ms / 21,413 | 4.85 ms / 2,362 | 0.08 ms | 33.6 / 4.0 MiB |
| 30 s | 142 ms / 35,959 | 4.91 ms / 1,422 | 0.06 ms | 40.9 / 11.2 MiB |
| 60 s | 296 ms / 48,633 | 4.84 ms / 1,113 | 0.06 ms | 51.8 / 22.1 MiB |

The capture loop alone used 1.22–1.25 ms CPU per simulated second. The first reader after inactivity can incur a full retained-window decode. Identical receiver and desktop packets are decoded once. Additional readers share the cache. Browser memory for live data is limited by the bucket count. Raw JSON export after stopping still scales with the bounded capture size.

### Final review and extended run

The release review added a guard against delayed writes across access changes, stricter open-mode host and policy checks, serialized raw exports, exact-boundary and idle backfill handling, and a rollback helper. The browser test now closes all tabs and verifies new reports after reconnecting. The v3.0.10 loader rejects new gesture keys even within profiles. Code-only rollback after saving settings is unsafe.

In the extended WSL2 run, four simulated readers requested the 60 s window once per second for three simulated hours, starting after a full window. The process generated 10.8 million mouse reports. After the mouse ring reached 96,000 entries and the slower vendor ring filled at 24,576, peak RSS held at 53.9 MiB through the end. Live bins stayed at or below 400. First read cost 289 ms CPU and 48,750 JSON bytes. Subsequent first-reader updates averaged 5.24 ms and 1,131 bytes. The other three clients at the same sample point added 0.19 ms CPU combined. This accelerated benchmark excludes HTTP and USB scheduling. It cannot establish Pi input latency.

### Dashboard upgrade qualification

The starting candidate ebffb1b already had the required VERSION. The shipped v3.0.10 updater installs via a stable tag on main and the unchanged systemd unit. Normal configurations use read-time defaults. The new snapshot, previous revision and space checks first apply to updates initiated **from** v3.0.11. No independent watchdog or automatic rollback is installed.

Run `artifacts/dev/bin/python -u -m scripts.test_dashboard_upgrade` from the qualified commit. This uses a temporary Git remote, mocked GitHub release metadata and Chromium on loopback. It runs managed workers directly from the published a7ac9ea tree and then the updated HEAD. It exercises the old dashboard with legacy G8, populated native profiles and selected custom settings. Faults cover prereleases, dirty state, fetch failure, inconsistent versions, tags outside main, contention, process interruption before merge, simulated ENOSPC, a failed startup and a damaged file. Recovery of the damaged fixture requires restoration. USB relay and systemd supervision are simulated. The test does not interrupt an actual SD write. Run `artifacts/dev/bin/python -m scripts.test_candidate` for the detached switch, parser-safe rollback and return to main with the earlier access policy and gesture preserved.

The updater review passed 114 Pi tests on Python 3.10.22, 3.11.18 and 3.14.4, shell and JS syntax checks, 91 simulated firmware checks, 283 .NET checks and Chromium 161 dashboard checks. The 60-second synthetic graph run averaged 5.42 ms CPU and 1,113 bytes per steady first-client update. Peak RSS was 50.9 MiB. See the branch push workflow for Windows packaging and AVR compilation.

### Remaining work after explicit authorization

- Run the [Pi acceptance checklist](PI-3.0.11-TEST.md) and record physical evidence, including the initial graph backfill under load. No physical qualification is claimed.
- Recheck GitHub main and stable releases before integration. Use the [publication checklist and detached return procedure](PI-3.0.11-UPDATES.md) to preserve settings on test devices. Obtain separate authorization before integration or stable publication.
