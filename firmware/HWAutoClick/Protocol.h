#pragma once
#include <stdint.h>
namespace Hwac {
constexpr uint8_t Sync = 0xA5;
constexpr uint8_t FrameSize = 5;
constexpr uint16_t ClickWiggleFlag = 0x8000;
inline uint8_t crc8(const uint8_t* bytes, uint8_t size) {
  uint8_t crc = 0;
  for (uint8_t i = 0; i < size; ++i) {
    crc ^= bytes[i];
    for (uint8_t bit = 0; bit < 8; ++bit) crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 7) : (uint8_t)(crc << 1);
  }
  return crc;
}
// Fixed-size parser. Bad frames never execute; resynchronize on the next complete frame.
class Parser {
  uint8_t data[FrameSize] = {};
  uint8_t used = 0;
  uint32_t last = 0;
public:
  uint32_t errors = 0;
  bool push(uint8_t b, uint32_t now, uint8_t& op, uint16_t& value) {
    if (used && (uint32_t)(now - last) > 50) { used = 0; ++errors; }
    last = now;
    if (!used && b != Sync) return false;
    data[used++] = b;
    if (used != FrameSize) return false;
    used = 0;
    if (crc8(data, 4) != data[4]) { ++errors; return false; }
    op = data[1]; value = (uint16_t)data[2] | ((uint16_t)data[3] << 8);
    return true;
  }
};
}
