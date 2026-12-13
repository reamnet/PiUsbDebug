#pragma once
#include <stdint.h>
#include <vector>
#define PROGMEM
struct HIDSubDescriptor {
  const void* data;
  uint16_t length;
  HIDSubDescriptor(const void* d, uint16_t size) : data(d), length(size) {}
};
struct HID_ {
  static inline HID_* latest = nullptr;
  HID_() { latest = this; }
  struct Report { uint8_t id; std::vector<uint8_t> data; };
  std::vector<Report> reports;
  std::vector<uint8_t> descriptor;
  void AppendDescriptor(HIDSubDescriptor* node) {
    const auto* bytes = static_cast<const uint8_t*>(node->data);
    descriptor.assign(bytes, bytes + node->length);
  }
  int SendReport(uint8_t id, const void* data, int size) {
    const auto* bytes = static_cast<const uint8_t*>(data);
    reports.push_back({id, std::vector<uint8_t>(bytes, bytes + size)});
    return size;
  }
  bool f24Down() const { return !reports.empty() && reports.back().id == 2 && reports.back().data.size() == 8 && reports.back().data[2] == 0x73; }
};
inline HID_& HID() { static HID_ instance; return instance; }
