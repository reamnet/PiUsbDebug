#pragma once
#include <EEPROM.h>
#include <PluggableUSB.h>

namespace Hwac {
class UsbProductName : public PluggableUSBModule {
  static constexpr int EepromAddress = 20; // After the pairing record and LED settings.
  static constexpr uint16_t HwacNameMarker = 0xA65B;
  bool saved;
  const bool active;

  static bool readPreference() {
    uint16_t marker;
    EEPROM.get(EepromAddress, marker);
    return marker == HwacNameMarker;
  }

public:
  UsbProductName() : PluggableUSBModule(0, 0, nullptr), saved(readPreference()), active(saved) {
    PluggableUSB().plug(this);
  }

  bool savedHwacName() const { return saved; }
  bool activeHwacName() const { return active; }

  void save(bool useHwacName) {
    if (saved == useHwacName) return;
    const uint16_t marker = useHwacName ? HwacNameMarker : 0;
    EEPROM.put(EepromAddress, marker);
    saved = useHwacName;
  }

protected:
  int getInterface(uint8_t*) override { return 0; }
  bool setup(USBSetup&) override { return false; }
  uint8_t getShortName(char*) override { return 0; }

  int getDescriptor(USBSetup& request) override {
    if (!active || request.bmRequestType != (REQUEST_DEVICETOHOST | REQUEST_STANDARD | REQUEST_DEVICE) ||
        request.bRequest != GET_DESCRIPTOR || request.wValueH != USB_STRING_DESCRIPTOR_TYPE ||
        request.wValueL != IPRODUCT) return 0;

    static const char16_t product[] PROGMEM = u"HWAC USB Input";
    // Replace the UTF-16 terminator with the two-byte USB string header.
    const uint8_t header[] = {sizeof(product), USB_STRING_DESCRIPTOR_TYPE};
    if (USB_SendControl(0, header, sizeof(header)) < 0) return -1;
    return USB_SendControl(TRANSFER_PGM, product, sizeof(product) - sizeof(char16_t));
  }
};
}
