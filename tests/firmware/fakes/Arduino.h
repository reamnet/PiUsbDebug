#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <deque>
#include <string>
#include <vector>
#include <sstream>
#define F(x) x
extern uint64_t fakeUs;
inline uint32_t micros() { return fakeUs; }
inline uint32_t millis() { return fakeUs / 1000; }
struct FakeMouse {
 struct Event { uint8_t buttons; uint32_t time; };
 struct Motion { int8_t x, y, wheel; uint8_t buttons; };
 uint8_t buttons = 0; std::vector<Event> events; std::vector<Motion> movements;
 void report(const uint8_t* data) {
   if (buttons != data[0]) {
     buttons = data[0];
     events.push_back({buttons, micros()});
   } else {
     movements.push_back({(int8_t)data[1], (int8_t)data[2], (int8_t)data[3], buttons});
   }
 }
};
inline FakeMouse Mouse;
struct FakeSerial {
 bool open = true; std::deque<uint8_t> input; std::string output;
 void begin(int) {} explicit operator bool() const { return open; }
 int available() { return (int)input.size(); }
 int read() { auto b = input.front(); input.pop_front(); return b; }
 template<class T> void print(T value) { std::ostringstream s; s << value; output += s.str(); }
 template<class T> void println(T value) { print(value); output += "\r\n"; }
};
inline FakeSerial Serial;
struct FakeUsb { bool online = true; bool configured() { return online; } };
inline FakeUsb USBDevice;
