#pragma once
#include "Arduino.h"
#include "PluggableUSB.h"
#define PROGMEM
constexpr uint8_t HID_GET_REPORT = 1, HID_GET_IDLE = 2, HID_GET_PROTOCOL = 3, HID_SET_IDLE = 10, HID_SET_PROTOCOL = 11;
constexpr uint8_t HID_HID_DESCRIPTOR_TYPE = 0x21, HID_REPORT_DESCRIPTOR_TYPE = 0x22, HID_REPORT_TYPE_INPUT = 1;
constexpr uint8_t HID_SUBCLASS_BOOT_INTERFACE = 1, HID_PROTOCOL_MOUSE = 2, HID_REPORT_PROTOCOL = 1;
using HIDDescDescriptor = uint8_t[9];
struct HIDDescriptor { uint8_t hid[9]; HIDDescDescriptor desc; uint8_t in[7]; };
#define D_INTERFACE(n, count, cls, subclass, protocol) {9, 4, n, 0, count, cls, subclass, protocol, 0}
#define D_HIDREPORT(length) {9, 0x21, 0x01, 0x01, 0, 1, 0x22, (uint8_t)(length), (uint8_t)((length) >> 8)}
#define D_ENDPOINT(address, attr, size, interval) {7, 5, address, attr, (uint8_t)(size), (uint8_t)((size) >> 8), interval}
#define USB_ENDPOINT_IN(endpoint) (uint8_t)(0x80 | (endpoint))
struct HIDSubDescriptor {
  const void* data;
  uint16_t length;
  HIDSubDescriptor(const void* d, uint16_t size) : data(d), length(size) {}
};
struct HID_ {
  struct Report { uint8_t id; std::vector<uint8_t> data; };
  std::vector<Report> reports;
  std::vector<uint8_t> descriptor;
  void AppendDescriptor(HIDSubDescriptor* node) {
    const auto* bytes = static_cast<const uint8_t*>(node->data);
    descriptor.insert(descriptor.end(), bytes, bytes + node->length);
  }
  int SendReport(uint8_t id, const void* data, int size) {
    const auto* bytes = static_cast<const uint8_t*>(data);
    if (id == 1 && size == 4) {
      Mouse.report(bytes);
      return size;
    }
    reports.push_back({id, std::vector<uint8_t>(bytes, bytes + size)});
    return size;
  }
  bool f24Down() const { return !reports.empty() && reports.back().id == 2 && reports.back().data.size() == 8 && reports.back().data[2] == 0x73; }
};
inline HID_& HID() { static HID_ instance; return instance; }
