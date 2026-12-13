#pragma once
#include <array>
#include <cstring>
struct FakeEeprom {
 std::array<unsigned char, 1024> data;
 FakeEeprom() { data.fill(0xff); }
 template<class T> void get(int at, T& value) { memcpy(&value, data.data() + at, sizeof(T)); }
 template<class T> void put(int at, const T& value) { memcpy(data.data() + at, &value, sizeof(T)); }
};
inline FakeEeprom EEPROM;
