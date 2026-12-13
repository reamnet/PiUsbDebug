#include <HID.h>
#include <EEPROM.h>
#include "Protocol.h"
#include "F24Keyboard.h"
#include "MouseOutput.h"
#include "BoardLeds.h"
#include "UsbProductName.h"

// Native USB CDC + HID; 5V/16MHz ATmega32U4 only. No GPIO or external wiring.
namespace {
Hwac::UsbProductName usbProductName;
Hwac::MouseOutput mouse(usbProductName.activeMode() == Hwac::UsbMode::Mouse);
F24Keyboard keyboard;
Hwac::BoardLeds leds;
const int LedEepromAddress = 16; // Leave the existing 12-byte pairing record at address zero.
struct SavedLeds { uint16_t value; uint16_t inverse; };
const uint8_t F24Key = 8; // Internal queue target; never accepted as a mouse-button mask.
const uint32_t Magic = 0x48574131UL;
struct Identity { uint32_t magic; uint32_t id; uint32_t inverse; };
uint32_t boardId = 0;
uint16_t pairLow = 0;
bool pairPending = false;
uint32_t pairAt = 0;
Hwac::Parser parser;
struct Click { uint8_t button; uint16_t duration; bool wiggle; };
Click queue[16];
uint8_t head = 0, count = 0, manual = 0, active = 0;
uint16_t defaultDuration = 5;
uint32_t deadline = 0, releasedAt = 0, lastContact = 0, manualSince = 0;
bool waitingForReportGap = false;
uint32_t clicks = 0, errors = 0, overflow = 0;
bool armed = false;

void startReportGap() {
  releasedAt = micros();
  waitingForReportGap = true;
}

void releaseAll() {
  bool wasHeld = active || manual;
  mouse.release(Hwac::MouseLeft | Hwac::MouseRight | Hwac::MouseMiddle);
  if (active == F24Key) keyboard.setPressed(false);
  active = manual = count = head = 0;
  if (wasHeld) startReportGap();
}
void identify() {
  char id[9]; snprintf(id, sizeof(id), "%08lX", (unsigned long)boardId);
  Serial.print(F("HWAC/1|1.6.1|")); Serial.print(id); Serial.print('|');
  Serial.print(clicks); Serial.print('|'); Serial.print(errors + parser.errors); Serial.print('|'); Serial.print(overflow); Serial.print('|'); Serial.println(armed ? 1 : 0);
}
void reportLeds() {
  Serial.print(F("LED|"));
  Serial.println(leds.value());
}

void reportUsbName() {
  Serial.print(F("USBNAME|"));
  Serial.print((int)usbProductName.savedMode());
  Serial.print('|');
  Serial.println((int)usbProductName.activeMode());
}

bool buttonMask(uint16_t value) { return value == 1 || value == 2 || value == 4; }
void command(uint8_t op, uint16_t value) {
  lastContact = millis();
  if (op == '?' && value == 0) { identify(); return; }
  if (op == 'Y' && value == 0) { reportLeds(); return; }
  if (op == 'Z' && value == 0) { reportUsbName(); return; }
  if (op == 'N') {
    if (!boardId || value > (uint16_t)Hwac::UsbMode::Mouse) { ++errors; return; }
    usbProductName.save(static_cast<Hwac::UsbMode>(value));
    reportUsbName(); return;
  }
  if (op == 'L') {
    if (!boardId || !Hwac::BoardLeds::valid(value)) { ++errors; return; }
    if (value != leds.value()) {
      const SavedLeds saved = {value, (uint16_t)~value};
      EEPROM.put(LedEepromAddress, saved);
      leds.configure(value);
    }
    reportLeds(); return;
  }
  if (op == 'X' && value == 0) { releaseAll(); armed = boardId != 0; return; }
  if (op == 'K' && value == 0) return;
  if (!boardId && op == 'P') { pairLow = value; pairPending = true; pairAt = millis(); return; }
  if (!boardId && op == 'Q' && pairPending && (uint32_t)(millis() - pairAt) < 2000) {
    uint32_t candidate = (uint32_t)value << 16 | pairLow;
    pairPending = false;
    if (!candidate || candidate == 0xFFFFFFFFUL) { ++errors; return; }
    // Commit marker last so interrupted pairing cannot create a valid half-written ID.
    Identity saved = {0, candidate, ~candidate}; EEPROM.put(0, saved); EEPROM.put(0, Magic);
    boardId = candidate; identify(); return;
  }
  if (!boardId || !armed) { ++errors; return; }
  if (op == 'V') {
    int8_t x = (int8_t)(value & 0xFF), y = (int8_t)(value >> 8);
    if (x == -128 || y < 0) { ++errors; return; }
    if (x || y) leds.signalOutput(millis());
    mouse.move(x, y); // A single relative report; no autonomous motion or deferred movement queue.
    return;
  }
  if (op == 'T' && value >= 1 && value <= 1000) { defaultDuration = value; return; }
  if (op == 'D' && buttonMask(value)) {
    if (active & value) active = 0; // Transfer a timed press to manual ownership without an extra edge.
    if (!manual) manualSince = millis();
    manual |= value; mouse.press(value); leds.signalOutput(millis()); return;
  }
  if (op == 'U' && buttonMask(value)) {
    manual &= ~value;
    if (!(active & value)) { mouse.release(value); startReportGap(); }
    return;
  }
  if (op == 'C' || op == 'R' || op == 'M' || op == 'F') {
    bool wiggle = op != 'F' && (value & Hwac::ClickWiggleFlag);
    if (wiggle) value &= ~Hwac::ClickWiggleFlag;
    uint16_t duration = value ? value : defaultDuration;
    if (duration < 1 || duration > 1000) { ++errors; return; }
    if (count == 16) { ++overflow; return; }
    queue[(head + count) % 16] = {(uint8_t)(op == 'F' ? F24Key : op == 'C' ? Hwac::MouseLeft : op == 'R' ? Hwac::MouseRight : Hwac::MouseMiddle), duration, wiggle};
    ++count; return;
  }
  ++errors;
}
void tick() {
  uint32_t now = micros();
  if (active && (int32_t)(now - deadline) >= 0) {
    if (active == F24Key) keyboard.setPressed(false); else mouse.release(active);
    active = 0;
    startReportGap(); // At least one HID poll between up and another down.
  }
  // Retire the gap even with an empty queue so a long idle cannot revive it.
  if (waitingForReportGap && (uint32_t)(micros() - releasedAt) >= 1000) waitingForReportGap = false;
  if (!active && count && !waitingForReportGap) {
    Click click = queue[head];
    if (!(manual & click.button)) {
      head = (head + 1) % 16; --count;
      active = click.button;
      if (click.wiggle && !manual) {
        mouse.move(1, 0);
        mouse.move(-1, 0);
        now = micros();
      }
      if (active == F24Key) keyboard.setPressed(true); else mouse.press(active);
      ++clicks;
      leds.signalOutput(millis());
      deadline = micros() + (uint32_t)click.duration * 1000;
    }
  }
  if (armed && ((uint32_t)(millis() - lastContact) > 1000 || (manual && (uint32_t)(millis() - manualSince) > 30000))) {
    releaseAll(); armed = false; // Requires an explicit X from the host before accepting more output.
  }
}
}
void setup() {
  Serial.begin(115200); // Nominal CDC setting, not USB throughput control. Never wait for Serial.
  releaseAll();
  Identity saved; EEPROM.get(0, saved);
  SavedLeds light; EEPROM.get(LedEepromAddress, light);
  leds.configure((uint16_t)(light.value ^ light.inverse) == UINT16_MAX && Hwac::BoardLeds::valid(light.value) ? light.value : Hwac::BoardLeds::Default);
  leds.update(millis(), false, false);
  if (saved.magic == Magic && saved.id && saved.id != 0xFFFFFFFFUL && saved.inverse == ~saved.id) boardId = saved.id;
}
void loop() {
  if (!USBDevice.configured() || !Serial) {
    if (armed || active || manual || count) releaseAll();
    armed = false;
    leds.update(millis(), false, false);
    return;
  }
  // Bounded parsing ensures a serial flood cannot starve release timers.
  for (uint8_t i = 0; i < 32 && Serial.available(); ++i) {
    uint8_t op; uint16_t value;
    if (parser.push((uint8_t)Serial.read(), millis(), op, value)) command(op, value);
    tick();
  }
  tick();
  mouse.serviceIdle();
  leds.update(millis(), true, armed);
}
