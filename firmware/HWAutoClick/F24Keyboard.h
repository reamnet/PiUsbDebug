#pragma once
#include <HID.h>

// Keyboard report ID 2 is distinct from the shared mouse's report ID 1. F24 is HID usage
// 0x73 on the Keyboard/Keypad page, not an Arduino ASCII/keycode translation.
class F24Keyboard {
public:
  F24Keyboard() {
    static const uint8_t descriptor[] PROGMEM = {
      0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x02, // Keyboard application, report 2
      0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,             // Modifier keys
      0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
      0x95, 0x01, 0x75, 0x08, 0x81, 0x03,             // Reserved byte
      0x19, 0x00, 0x29, 0x73, 0x15, 0x00, 0x25, 0x73, // Includes F24
      0x95, 0x06, 0x75, 0x08, 0x81, 0x00, 0xC0        // Six keyboard usages
    };
    static HIDSubDescriptor node(descriptor, sizeof(descriptor));
    HID().AppendDescriptor(&node);
  }
  void setPressed(bool pressed) {
    uint8_t report[8] = {0, 0, (uint8_t)(pressed ? 0x73 : 0), 0, 0, 0, 0, 0};
    HID().SendReport(2, report, sizeof(report));
  }
};
