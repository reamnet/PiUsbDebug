#pragma once
#include <HID.h>

namespace Hwac {
constexpr uint8_t MouseLeft = 1, MouseRight = 2, MouseMiddle = 4;

class MouseOutput : public PluggableUSBModule {
  // Generic Desktop Mouse with three buttons and relative X/Y. The three-byte
  // report has the same layout in both HID report and boot protocols.
  static constexpr uint8_t bootDescriptor[] PROGMEM = {
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, // Mouse application
    0x09, 0x01, 0xA1, 0x00,             // Pointer physical collection
    0x05, 0x09, 0x19, 0x01, 0x29, 0x03, 0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x03, 0x81, 0x02, // Three button bits
    0x75, 0x05, 0x95, 0x01, 0x81, 0x03, // Five padding bits
    0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x15, 0x81, 0x25, 0x7F,
    0x75, 0x08, 0x95, 0x02, 0x81, 0x06, // Relative X and Y
    0xC0, 0xC0
  };
  const bool dedicated;
  uint8_t endpointType = EP_TYPE_INTERRUPT_IN;
  volatile uint8_t buttons = 0;
  volatile uint8_t protocol = HID_REPORT_PROTOCOL;
  volatile uint8_t idle = 0; // Duration is in 4 ms units. Zero sends on change only.
  uint32_t lastReport = 0;

  void setButtons(uint8_t next) {
    if (buttons == next) return;
    buttons = next;
    move(0, 0);
  }

public:
  explicit MouseOutput(bool separate) : PluggableUSBModule(1, 1, &endpointType), dedicated(separate) {
    if (dedicated) {
      PluggableUSB().plug(this);
      return;
    }
    // Shared report layout from Arduino Mouse 1.0.1, LGPL-2.1-or-later.
    // Copyright (c) 2015 Arduino LLC and (c) 2011 Peter Barrett.
    static const uint8_t sharedDescriptor[] PROGMEM = {
      0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x09, 0x01, 0xA1, 0x00, 0x85, 0x01,
      0x05, 0x09, 0x19, 0x01, 0x29, 0x03, 0x15, 0x00, 0x25, 0x01,
      0x95, 0x03, 0x75, 0x01, 0x81, 0x02, 0x95, 0x01, 0x75, 0x05, 0x81, 0x03,
      0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x09, 0x38, 0x15, 0x81, 0x25, 0x7F,
      0x75, 0x08, 0x95, 0x03, 0x81, 0x06, 0xC0, 0xC0
    };
    static HIDSubDescriptor sharedNode(sharedDescriptor, sizeof(sharedDescriptor));
    HID().AppendDescriptor(&sharedNode);
  }

  void press(uint8_t mask) { setButtons(buttons | mask); }
  void release(uint8_t mask) { setButtons(buttons & ~mask); }

  void move(int8_t x, int8_t y) {
    const uint8_t report[] = {buttons, (uint8_t)x, (uint8_t)y, 0};
    if (dedicated) {
      lastReport = millis();
      USB_Send(pluggedEndpoint | TRANSFER_RELEASE, report, 3);
    } else {
      HID().SendReport(1, report, sizeof(report));
    }
  }

  void serviceIdle() {
    const uint8_t interval = idle;
    if (interval && (uint32_t)(millis() - lastReport) >= (uint16_t)interval * 4) move(0, 0);
  }

protected:
  int getInterface(uint8_t* interfaceCount) override {
    ++*interfaceCount;
    const HIDDescriptor descriptor = {
      D_INTERFACE(pluggedInterface, 1, USB_DEVICE_CLASS_HUMAN_INTERFACE, HID_SUBCLASS_BOOT_INTERFACE, HID_PROTOCOL_MOUSE),
      D_HIDREPORT(sizeof(bootDescriptor)),
      D_ENDPOINT(USB_ENDPOINT_IN(pluggedEndpoint), USB_ENDPOINT_TYPE_INTERRUPT, USB_EP_SIZE, 1)
    };
    return USB_SendControl(0, &descriptor, sizeof(descriptor));
  }

  bool setup(USBSetup& request) override {
    if (request.wIndex != pluggedInterface) return false;
    if (request.bmRequestType == REQUEST_DEVICETOHOST_CLASS_INTERFACE && request.wValueL == 0) {
      if (request.bRequest == HID_GET_REPORT && request.wValueH == HID_REPORT_TYPE_INPUT) {
        const uint8_t report[] = {buttons, 0, 0};
        return USB_SendControl(0, report, sizeof(report)) >= 0;
      }
      if (request.bRequest == HID_GET_PROTOCOL && request.wValueH == 0) {
        const uint8_t value = protocol;
        return USB_SendControl(0, &value, 1) >= 0;
      }
      if (request.bRequest == HID_GET_IDLE && request.wValueH == 0) {
        const uint8_t value = idle;
        return USB_SendControl(0, &value, 1) >= 0;
      }
    }
    if (request.bmRequestType != REQUEST_HOSTTODEVICE_CLASS_INTERFACE || request.wLength != 0) return false;
    if (request.bRequest == HID_SET_PROTOCOL && request.wValueH == 0 && request.wValueL <= HID_REPORT_PROTOCOL) {
      protocol = request.wValueL;
      return true;
    }
    if (request.bRequest == HID_SET_IDLE && request.wValueL == 0) {
      idle = request.wValueH;
      return true;
    }
    return false;
  }

  int getDescriptor(USBSetup& request) override {
    if (request.bmRequestType != REQUEST_DEVICETOHOST_STANDARD_INTERFACE ||
        request.bRequest != GET_DESCRIPTOR || request.wIndex != pluggedInterface || request.wValueL != 0) return 0;
    if (request.wValueH == HID_HID_DESCRIPTOR_TYPE) {
      const HIDDescDescriptor descriptor = D_HIDREPORT(sizeof(bootDescriptor));
      return USB_SendControl(0, &descriptor, sizeof(descriptor));
    }
    if (request.wValueH != HID_REPORT_DESCRIPTOR_TYPE) return 0;
    return USB_SendControl(TRANSFER_PGM, bootDescriptor, sizeof(bootDescriptor));
  }

  uint8_t getShortName(char* name) override {
    // Give Windows a distinct instance for this layout under the board's VID/PID.
    memcpy(name, "MOUSE", 5);
    return 5;
  }
};

constexpr uint8_t MouseOutput::bootDescriptor[];
}
