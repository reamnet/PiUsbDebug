#pragma once
#include <stdint.h>
#include <stdio.h>
#include <deque>
#include <string>
#include <vector>
#include <sstream>
#define F(x) x
#define MOUSE_LEFT 1
#define MOUSE_RIGHT 2
#define MOUSE_MIDDLE 4
extern uint32_t fakeUs;
inline uint32_t micros() { return fakeUs; }
inline uint32_t millis() { return fakeUs / 1000; }
struct FakeMouse {
 struct Event { uint8_t buttons; uint32_t time; };
 struct Motion { int8_t x, y, wheel; uint8_t buttons; };
 uint8_t buttons = 0; std::vector<Event> events; std::vector<Motion> movements;
 void move(int8_t x, int8_t y, int8_t wheel) { movements.push_back({x, y, wheel, buttons}); }
 void begin() {}
 void press(uint8_t mask) { uint8_t next = buttons | mask; if (next != buttons) { buttons = next; events.push_back({buttons, micros()}); } }
 void release(uint8_t mask) { uint8_t next = buttons & ~mask; if (next != buttons) { buttons = next; events.push_back({buttons, micros()}); } }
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
