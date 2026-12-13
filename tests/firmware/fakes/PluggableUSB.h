#pragma once
#include <stdint.h>
#include <vector>

constexpr uint8_t REQUEST_DEVICETOHOST = 0x80, REQUEST_STANDARD = 0, REQUEST_DEVICE = 0;
constexpr uint8_t GET_DESCRIPTOR = 6, USB_STRING_DESCRIPTOR_TYPE = 3, IPRODUCT = 2, TRANSFER_PGM = 0x80;
constexpr uint8_t REQUEST_DEVICETOHOST_STANDARD_INTERFACE = 0x81;
constexpr uint8_t REQUEST_DEVICETOHOST_CLASS_INTERFACE = 0xA1, REQUEST_HOSTTODEVICE_CLASS_INTERFACE = 0x21;
constexpr uint8_t EP_TYPE_INTERRUPT_IN = 0xC1, TRANSFER_RELEASE = 0x40, USB_EP_SIZE = 64;
constexpr uint8_t USB_DEVICE_CLASS_HUMAN_INTERFACE = 3, USB_ENDPOINT_TYPE_INTERRUPT = 3;
struct USBSetup { uint8_t bmRequestType, bRequest, wValueL, wValueH; uint16_t wIndex = 0, wLength = 0; };

inline std::vector<uint8_t> usbControlResponse;
inline int USB_SendControl(uint8_t, const void* data, int size) {
  auto bytes = static_cast<const uint8_t*>(data);
  usbControlResponse.insert(usbControlResponse.end(), bytes, bytes + size);
  return size;
}
struct FakeUsbReport { uint8_t endpoint; std::vector<uint8_t> data; };
inline std::vector<FakeUsbReport> usbReports;
inline int USB_Send(uint8_t endpoint, const void* data, int size) {
  auto bytes = static_cast<const uint8_t*>(data);
  usbReports.push_back({endpoint, {bytes, bytes + size}});
  return size;
}

class PluggableUSBModule {
public:
  PluggableUSBModule(uint8_t, uint8_t, uint8_t*) {}
  int descriptor(USBSetup& request) { return getDescriptor(request); }
  uint8_t serialSuffix(char* name) { return getShortName(name); }
  int interfaceDescriptor(uint8_t* count) { return getInterface(count); }
  bool control(USBSetup& request) { return setup(request); }
protected:
  uint8_t pluggedInterface = 2, pluggedEndpoint = 4;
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
