#pragma once
#include <stdint.h>

#if defined(__AVR_ATmega32U4__) && defined(ARDUINO_AVR_PROMICRO)
#include <util/atomic.h>
#endif

namespace Hwac {
enum class LedMode : uint8_t { Basic, Silent, Custom };
enum class LedRule : uint8_t { Off, UsbActivity, Connected, Armed, OutputActivity, On, Blink };
enum class LedDrive : uint8_t { Off, UsbActivity, On };

class BoardLeds {
public:
  // 2 bits mode, 3 RX rule, 3 TX rule, 8 bits pulse duration in milliseconds.
  static constexpr uint16_t Default = (80u << 8) | (1u << 2) | (1u << 5);
  static bool valid(uint16_t value) {
    return (value & 3) <= 2 && ((value >> 2) & 7) <= 6 && ((value >> 5) & 7) <= 6 &&
        (value >> 8) >= 20 && (value >> 8) <= 250;
  }

  uint16_t value() const { return configuration; }

  void configure(uint16_t value) {
    configuration = value;
    outputSignaled = false;
#if defined(__AVR_ATmega32U4__) && defined(ARDUINO_AVR_PROMICRO)
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
      TXLED0;
      RXLED0;
    }
#endif
  }

  void signalOutput(uint32_t now) {
    lastOutput = now;
    outputSignaled = true;
  }

  struct Drive { LedDrive rx, tx; };

  Drive update(uint32_t now, bool connected, bool armed) {
    if (outputSignaled && (uint32_t)(now - lastOutput) >= (uint32_t)(configuration >> 8)) outputSignaled = false;

    Drive drive = {LedDrive::UsbActivity, LedDrive::UsbActivity};
    switch ((LedMode)(configuration & 3)) {
      case LedMode::Basic: break;
      case LedMode::Silent: drive = {LedDrive::Off, LedDrive::Off}; break;
      case LedMode::Custom:
        drive = {resolve((LedRule)((configuration >> 2) & 7), now, connected, armed),
                 resolve((LedRule)((configuration >> 5) & 7), now, connected, armed)};
        break;
    }

#if defined(__AVR_ATmega32U4__) && defined(ARDUINO_AVR_PROMICRO)
    // The USB core toggles the active-low PORT latches. Tri-state the driver when off
    // so USB interrupts cannot illuminate an LED in Silent or a custom off interval.
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
      if (drive.rx == LedDrive::Off) DDRB &= (uint8_t)~_BV(0);
      else {
        if (drive.rx == LedDrive::On) { RXLED1; }
        DDRB |= _BV(0);
      }
      if (drive.tx == LedDrive::Off) DDRD &= (uint8_t)~_BV(5);
      else {
        if (drive.tx == LedDrive::On) { TXLED1; }
        DDRD |= _BV(5);
      }
    }
#endif
    return drive;
  }

private:
  uint16_t configuration = Default;
  uint32_t lastOutput = 0;
  bool outputSignaled = false;

  LedDrive resolve(LedRule rule, uint32_t now, bool connected, bool armed) const {
    bool on = false;
    switch (rule) {
      case LedRule::UsbActivity: return LedDrive::UsbActivity;
      case LedRule::Connected: on = connected; break;
      case LedRule::Armed: on = connected && armed; break;
      case LedRule::OutputActivity: on = outputSignaled; break;
      case LedRule::On: on = true; break;
      case LedRule::Blink: on = (now / 500) % 2 == 0; break;
      case LedRule::Off: break;
    }
    return on ? LedDrive::On : LedDrive::Off;
  }
};
}
