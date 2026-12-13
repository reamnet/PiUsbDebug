#pragma once
#include <EEPROM.h>
#include <PluggableUSB.h>

namespace Hwac {
enum class UsbMode : uint8_t { Board, Input, Mouse };

class UsbProductName : public PluggableUSBModule {
  static constexpr int EepromAddress = 20; // After the pairing record and LED settings.
  static constexpr uint16_t HwacNameMarker = 0xA65B;
  static constexpr uint16_t MouseMarker = 0xC73E;
  UsbMode saved;
  const UsbMode active;

  static UsbMode readPreference() {
    uint16_t marker;
    EEPROM.get(EepromAddress, marker);
    if (marker == MouseMarker) return UsbMode::Mouse;
    if (marker == HwacNameMarker) return UsbMode::Input;
    return UsbMode::Board;
  }

public:
  UsbProductName() : PluggableUSBModule(0, 0, nullptr), saved(readPreference()), active(saved) {
    PluggableUSB().plug(this);
  }

  UsbMode savedMode() const { return saved; }
  UsbMode activeMode() const { return active; }

  void save(UsbMode mode) {
    if (saved == mode) return;
    const uint16_t marker = mode == UsbMode::Mouse ? MouseMarker : mode == UsbMode::Input ? HwacNameMarker : 0;
    EEPROM.put(EepromAddress, marker);
    saved = readPreference();
  }

protected:
  int getInterface(uint8_t*) override { return 0; }
  bool setup(USBSetup&) override { return false; }
  uint8_t getShortName(char*) override { return 0; }

  int getDescriptor(USBSetup& request) override {
    if (active == UsbMode::Board || request.bmRequestType != (REQUEST_DEVICETOHOST | REQUEST_STANDARD | REQUEST_DEVICE) ||
        request.bRequest != GET_DESCRIPTOR || request.wValueH != USB_STRING_DESCRIPTOR_TYPE ||
        request.wValueL != IPRODUCT) return 0;

    static const char16_t input[] PROGMEM = u"HWAC USB Input";
    static const char16_t mouse[] PROGMEM = u"HWAC USB Mouse";
    const bool useMouse = active == UsbMode::Mouse;
    const uint8_t length = useMouse ? sizeof(mouse) : sizeof(input);
    // The two-byte header takes the place of the UTF-16 terminator.
    const uint8_t header[] = {length, USB_STRING_DESCRIPTOR_TYPE};
    if (USB_SendControl(0, header, sizeof(header)) < 0) return -1;
    return USB_SendControl(TRANSFER_PGM, useMouse ? mouse : input, length - sizeof(char16_t));
  }
};
}
