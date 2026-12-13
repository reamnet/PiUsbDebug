#pragma once
#include <stdint.h>
#include <vector>

constexpr uint8_t REQUEST_DEVICETOHOST = 0x80, REQUEST_STANDARD = 0, REQUEST_DEVICE = 0;
constexpr uint8_t GET_DESCRIPTOR = 6, USB_STRING_DESCRIPTOR_TYPE = 3, IPRODUCT = 2, TRANSFER_PGM = 0x80;
struct USBSetup { uint8_t bmRequestType, bRequest, wValueL, wValueH; };

inline std::vector<uint8_t> usbControlResponse;
inline int USB_SendControl(uint8_t, const void* data, int size) {
  auto bytes = static_cast<const uint8_t*>(data);
  usbControlResponse.insert(usbControlResponse.end(), bytes, bytes + size);
  return size;
}

class PluggableUSBModule {
public:
  PluggableUSBModule(uint8_t, uint8_t, uint8_t*) {}
  int descriptor(USBSetup& request) { return getDescriptor(request); }
  uint8_t serialSuffix(char* name) { return getShortName(name); }
protected:
  virtual bool setup(USBSetup&) = 0;
  virtual int getInterface(uint8_t*) = 0;
  virtual int getDescriptor(USBSetup&) = 0;
  virtual uint8_t getShortName(char*) = 0;
};

struct FakePluggableUSB {
  bool plug(PluggableUSBModule*) { return true; }
};
inline FakePluggableUSB& PluggableUSB() {
  static FakePluggableUSB usb;
  return usb;
}
