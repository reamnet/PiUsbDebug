# HWAC wire protocol v1

USB CDC configuration: 115200, 8 data bits, no parity, one stop bit, no flow control, DTR asserted, RTS deasserted. Native CDC carries USB packets; the nominal baud rate is not the USB bus speed. The app never uses the 1200-baud bootloader trigger.

Every host command is **five bytes**:

| Offset | Meaning |
|---|---|
| 0 | `A5` sync |
| 1 | ASCII opcode |
| 2 | Argument low byte |
| 3 | Argument high byte |
| 4 | CRC-8 over bytes 0–3: polynomial 0x07, initial 0, no reflection, xor-out 0 |

Standard CRC test: ASCII `123456789` → `F4`. Default left click: `A5 43 05 00 CB`. Unframed characters, including a raw `C`, are ignored. This framing prevents startup text or incomplete commands from being interpreted as clicks. Host and firmware tests enforce the same golden vector.

| Opcode | Argument | Effect |
|---|---|---|
| `?` | 0 | Identity/health response, no mouse output |
| `P` | low 16 ID bits | Begin pairing **only if unpaired** |
| `Q` | high 16 ID bits | Commit ID within 2 seconds of P, then identify; ID cannot be 0 or FFFFFFFF |
| `X` | 0 | Cancel click queue, release all, arm if paired |
| `K` | 0 | Heartbeat; cannot rearm an expired lease |
| `Y` (firmware 1.3.0+) | 0 | Read stored LED settings |
| `L` (firmware 1.3.0+) | Packed LED configuration | Save settings on a paired board and acknowledge the saved value |
| `Z` (firmware 1.5.0+) | 0 | Read saved and active USB product name modes |
| `N` (firmware 1.5.0+) | 0 = board default, 1 = HWAC USB Input, 2 = HWAC USB Mouse (1.6.0+) | Save the USB mode on a paired board and return both modes |
| `C` | 1–1000 ms, or 0 for firmware default | Enqueue one left click |
| `R` | same | Enqueue one right click |
| `M` | same | Enqueue one middle click |
| `F` (firmware 1.2.0+) | 1–1000 ms, or 0 for firmware default | Enqueue one F24 keyboard tap; HID report ID 2, Keyboard/Keypad usage 0x73, followed by an empty keyboard report at the release deadline |
| `V` (firmware 1.1.0+) | low byte = signed relative X (-127…127), high byte = relative Y (0…127) | Send exactly one relative movement report, preserving button state; no movement queue or autonomous repeat |
| `T` | 1–1000 ms | Set default duration, initially 5; Windows normally sends explicit duration per click |
| `D` | 1=left, 2=right, 4=middle | Hold a button; duplicate down is idempotent |
| `U` | 1=left, 2=right, 4=middle | Release a manual hold |

Firmware 1.4.0 and later accepts bit 15 on `C`, `R`, and `M` to request a cursor wiggle. The remaining bits give the normal click duration. When the board starts the click with no manual hold active, it sends relative X movements of +1 and −1 before pressing the button. The Windows app sends ordinary clicks to older firmware.

`Z` and a successful `N` reply with `USBNAME|<saved>|<active>` followed by CRLF. The board loads the saved mode from EEPROM address 20 at power-up, before USB enumeration. Modes 0 and 1 share a HID interface between the mouse and keyboard. Mode 2 puts the F24 keyboard on a second HID interface, leaving the standard Arduino Mouse report on the first. All modes use the same CDC commands.

Discovery and pairing use `?`, `P`, and `Q`. `K` renews the lease, `X` releases all and arms a paired board, and `Y` reads the LEDs. `L` requires pairing. D and U accept a single-button mask. Pairing writes the ID/complement and then the magic marker, so a partially written identity fails validation on boot.

`Y` and a successful `L` return `LED|<decimal packed value>` terminated by CRLF. Bits 0–1 select Basic (0), Silent (1), or Custom (2). Bits 2–4 select the RX rule and bits 5–7 select the TX rule. Rules are Off (0), USB activity (1), Controller connected (2), Board armed (3), Output activity (4), On (5), and Blink (6). Bits 8–15 specify the output pulse in milliseconds (20–250). Firmware stores the value and its complement starting at EEPROM address 16. The pairing record occupies the first 12 bytes. The identity reply stays in the v1 format.

Identity response is bounded ASCII terminated by CRLF:

```text
HWAC/1|1.2.0|1234ABCD|42|0|0|1
```

Fields: protocol, firmware version, eight-digit hexadecimal EEPROM ID, clicks **started** (including F24 taps since 1.2.0), parser/command errors, click queue overflows, armed flag 0/1. A new board reports ID 00000000. Statistics reset on MCU reset and counters can wrap. A complete handshake checks the ID before output, sends X, and verifies armed status. The app polls health once per second and sends K at least every 250 ms while connected. Missing health for 3 seconds or an unarmed/changed identity closes and retries the connection. An EEPROM ID may be duplicated if manually cloned; multiple automatic matches are rejected.

The firmware's main loop parses at most 32 bytes per iteration, checks release timers between frames, and has a 16-entry FIFO in addition to one active click. First mouse-down has no scheduled pre-delay. Clicks are serialized; at least a 1 ms gap separates a release from a following queued press to avoid collapsed reports. A hold can take ownership of an already active click without another down edge. A queued click targeting a manually held button waits for its release. X clears everything. The default case handles one click with an immediate down and a timed up; rapid bursts may queue and accumulate delay. Overflow is counted, not silently disguised as success.

A parser inter-byte gap over 50 ms discards the incomplete frame. CRC failures increment errors and execute nothing; framing resumes at the next sync. Unknown commands and invalid arguments cannot produce output. A firmware lease expires after 1000 ms without a CRC-valid frame, releasing and disarming. CDC/USB deconfiguration does the same when detectable. Manual holds have an independent 30-second absolute cap. The app must reconnect/rearm after expiry and wait for fresh key-downs. These limits apply even to a continuous trigger hold.

No normal click acknowledgment is sent. Host transmitted/dropped counters, firmware click/error/overflow counters, and timestamps support diagnosis but cannot uniquely measure missed HID events. Host writes can succeed even if a board subsequently resets or a target application ignores a click. Debug latency is hook detection → completed serial write, **not** USB receipt, HID delivery, target processing, or G HUB latency. There is no end-to-end or zero-latency claim.

## Relative movement and host cancellation

The frame format and protocol identifier remain v1. Firmware 1.1.0 adds V; older firmware rejects the command, so the app checks the advertised firmware version before allowing motion. Example signed vector X=-3, Y=+7 has argument bytes `FD 07`; the usual frame CRC applies. Byte `80` is invalid for X; negative signed Y is rejected. The firmware does not calculate random variation, infer physical mouse state, or create a continuing motion loop. It simply sends the single bounded relative HID report requested by the verified host.

The Windows controller uses raw button edges from one physical mouse, excluding serial-board USB identities. A dedicated high-resolution waitable timer targets one motion update every 4 ms; older Windows versions fall back to a standard waitable timer with a diagnostic notice. Speed/angle targets change every 0.4–1.0 seconds and ease with a 250 ms time constant, independent of callback frequency. Fractional counts are retained. Each update integrates at most 8 ms of elapsed time; excess delayed time is discarded, not replayed. Movement bypasses the normal FIFO: only the most recent pending vector survives until the serial worker takes it. Release, toggle-off, Apply, master Disable, device removal, disconnect, and emergency stop clear pending motion. A report already being written or delivered cannot be withdrawn. Motion workers halt on an input-pump heartbeat older than 500 ms or a scheduler gap longer than 100 ms; no catch-up distance is accumulated. Stop/re-enable requires a new physical button chord.


## F24 keyboard output (firmware 1.2.0+)

The F opcode uses the existing five-byte frame and shared 16-entry timed-output FIFO. Argument zero uses the default duration; explicit durations are 1–1000 ms. Keyboard report ID 2 is separate from Mouse report ID 1. Its eight-byte payload has zero modifiers/reserved byte, F24 usage 0x73 in the first key slot, and zero remaining slots. An all-zero payload releases the key. A tap does not change mouse-button state. The normal release gap, overflow counting, arming, CRC checks, X cancellation, CDC/USB disconnect handling, and communication lease apply to keyboard output too. The host requires advertised firmware 1.2.0 or newer before queuing F; older boards continue to support their existing operations.

Software F24 is a Windows input operation, not a serial opcode: the app submits a VK_F24 (0x87) down/up pair through SendInput, marked so its own mapping/toggle logic ignores that output. It does not require a board. A successful native submission is not an acknowledgment from G HUB or the focused application.


## Host repeat intervals and cancellation

RepeatLeft/RepeatRight choose a new interval uniformly between configured minimum/maximum milliseconds after each request. The first request is immediate; holding a key or standard X1/X2 continues until key-up. Legacy CPS/jitter-only settings derive the same bounds from 1000/CPS ± jitter. Click duration is distinct from the interval, and the shortest interval must allow duration + 1 ms. Windows waitable timers avoid depending solely on the coarse ThreadPool timer cadence; OS/USB timing is still not guaranteed. Each repeat has cancellation metadata only inside the host: superseded pending requests and key-up/disconnect/disable/emergency cancellation invalidate unsent serial-queue items. This metadata is not transmitted; the five-byte frame and firmware protocol remain unchanged. Already transmitted output cannot be recalled. Side-button ownership is tracked across devices, and the Pro Micro's own mouse input is excluded from triggering.
