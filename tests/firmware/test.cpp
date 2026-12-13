#include <algorithm>
#include <iostream>
#include <stdexcept>
#include "fakes/Arduino.h"
uint64_t fakeUs = 0;
#include "../../firmware/HWAutoClick/HWAutoClick.ino"
int passed = 0;
void check(bool ok, const char* name) { if (!ok) throw std::runtime_error(name); ++passed; std::cout << "PASS " << name << '\n'; }
void send(uint8_t op, uint16_t value = 0, bool corrupt = false) {
 uint8_t f[] = {Hwac::Sync, op, (uint8_t)value, (uint8_t)(value >> 8), 0}; f[4] = Hwac::crc8(f, 4) ^ (corrupt ? 1 : 0);
 for (auto b : f) Serial.input.push_back(b);
 loop();
}
void advance(uint32_t us) { fakeUs += us; loop(); }
int main() {
 setup(); check(Mouse.buttons == 0 && boardId == 0 && !armed, "Safe unpaired startup");
 send('?'); check(Serial.output.find("HWAC/1|1.6.1|00000000|0|0|0") != std::string::npos && Mouse.events.empty() && HID().reports.empty(), "Identity never clicks or presses keys");
 Serial.input.push_back('C'); loop(); check(Mouse.events.empty(), "Unframed noise never clicks");
 send('N', 2); check(usbProductName.savedMode() == Hwac::UsbMode::Board, "USB mode changes require a paired board");
 send('P', 0x5678); send('Q', 0x1234); check(boardId == 0x12345678 && !armed, "Explicit pairing persists identity without arming");
 send('C', 5); check(Mouse.events.empty(), "Unarmed clicks rejected");
 send('F', 5); check(HID().reports.empty(), "Unarmed F24 rejected");
 send('X'); send('C', 5, true); check(Mouse.events.empty() && parser.errors == 1, "Corrupt CRC never clicks");
 send('C', 5); check(Mouse.buttons == 1 && Mouse.events.back().time == fakeUs, "Click mouse-down immediately after valid frame");
 advance(4999); check(Mouse.buttons == 1, "Click holds selected duration");
 advance(1); check(Mouse.buttons == 0, "Firmware releases at deadline");
 send('C', 5); check(Mouse.buttons == 0, "Distinct up report before next down");
 advance(1000); check(Mouse.buttons == 1, "Next click starts after report gap");
 advance(5000); send('X'); advance(1000);
 send('T', 7); send('R'); check(Mouse.buttons == 2, "Right click uses default duration setting");
 advance(7000); check(Mouse.buttons == 0, "Default duration released");
 send('X'); send('D', 4); check(Mouse.buttons == 4, "Hold middle command");
 send('U', 4); check(Mouse.buttons == 0, "Up command");
 send('D', 1); advance(1001000); check(Mouse.buttons == 0 && !armed && count == 0, "Heartbeat loss releases and disarms");
 send('C', 5); check(Mouse.buttons == 0, "Heartbeat alone cannot resume stale clicks");
 send('K'); send('C', 5); check(Mouse.buttons == 0, "Explicit rearm required");
 send('X'); send('D', 2); fakeUs += 30001000; send('K'); check(Mouse.buttons == 0 && !armed, "Absolute hold cap despite healthy heartbeat");
 send('X'); send('D', 1); Serial.open = false; loop(); check(Mouse.buttons == 0 && !armed, "CDC disconnect releases output"); Serial.open = true;
 send('X'); send('D', 1); USBDevice.online = false; loop(); check(Mouse.buttons == 0 && !armed, "USB deconfiguration releases output"); USBDevice.online = true;
 send('X'); advance(1000); send('C', 5);
 for (int i = 0; i < 25; ++i) send('M', 5);
 check(count == 16 && overflow == 9, "Bounded queue and visible overflow count");
 send('X'); check(Mouse.buttons == 0 && count == 0, "Emergency clears click queue");
 advance(1000); send('C', 5); send('D', 1); advance(5000);
 check(Mouse.buttons == 1, "Manual hold takes ownership of timed click");
 send('C', 5); send('U', 1); check(Mouse.buttons == 0, "Manual up has a report gap before queued click");
 advance(1000); check(Mouse.buttons == 1, "Queued click resumes after manual release gap");
 send('X');
 send('D', 8); check(Mouse.buttons == 0, "Invalid button mask rejected");
 send('C', 1001); check(Mouse.buttons == 0 && count == 0, "Unsafe duration rejected");
 send('P', 1); send('Q', 1); check(boardId == 0x12345678, "Cannot silently replace paired identity");
 setup(); check(boardId == 0x12345678 && Mouse.buttons == 0, "Identity survives reset with buttons released");

 send('X');
 size_t reports = Mouse.movements.size(); send('V', 0x05FD);
 check(Mouse.movements.size() == reports + 1 && Mouse.movements.back().x == -3 && Mouse.movements.back().y == 5 && Mouse.movements.back().wheel == 0, "Relative motion decodes signed X and downward Y");
 advance(20000); check(Mouse.movements.size() == reports + 1, "Movement command never creates autonomous or queued repeats");
 send('D', 1); send('V', 0x0201);
 check(Mouse.buttons == 1 && Mouse.movements.back().buttons == 1, "Movement preserves held button state");
 send('X'); reports = Mouse.movements.size(); send('V', 0xFF01); send('V', 0x0180);
 check(Mouse.movements.size() == reports, "Invalid upward/extreme movement arguments rejected");
 send('V', 0x0501, true); check(Mouse.movements.size() == reports, "Bad CRC movement cannot move cursor");
 advance(1001000); send('V', 0x0501);
 check(Mouse.movements.size() == reports && !armed, "Expired lease blocks all motion");
 send('X'); send('V', 0x0501); Serial.open = false; loop(); reports = Mouse.movements.size(); send('V', 0x0501);
 check(Mouse.movements.size() == reports, "Disconnected CDC cannot send movement"); Serial.input.clear(); Serial.open = true;

 send('X'); advance(1000);
 const uint8_t keyboardApplication[] = {0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x02};
 const auto& sharedDescriptor = HID().descriptor;
 check(sharedDescriptor[10] == 0x85 && sharedDescriptor[11] == 1 &&
  std::search(sharedDescriptor.begin(), sharedDescriptor.end(), std::begin(keyboardApplication), std::end(keyboardApplication)) != sharedDescriptor.end(),
  "The shared interface gives the mouse and keyboard distinct report IDs");
 size_t keys = HID().reports.size(); send('F', 5, true);
 check(HID().reports.size() == keys, "Corrupt F24 frame never presses a key");
 send('F', 1001); check(HID().reports.size() == keys && count == 0, "Invalid F24 duration rejected");
 send('D', 1); size_t mouseEvents = Mouse.events.size(); send('F', 5);
 check(HID().f24Down() && HID().reports.back().data == std::vector<uint8_t>({0, 0, 0x73, 0, 0, 0, 0, 0}) && Mouse.events.size() == mouseEvents && Mouse.buttons == 1, "F24 sends keyboard usage 0x73 without changing the held mouse button");
 advance(4999); check(HID().f24Down(), "F24 holds for its requested duration");
 advance(1); check(!HID().f24Down() && HID().reports.back().data == std::vector<uint8_t>(8, 0), "F24 releases with an empty keyboard report at its deadline");
 send('F', 5); check(!HID().f24Down(), "Repeated F24 taps preserve the release gap");
 advance(1000); check(HID().f24Down(), "Queued F24 begins after the release gap");
 send('F', 5); send('X'); keys = HID().reports.size(); advance(10000);
 check(!HID().f24Down() && count == 0 && HID().reports.size() == keys && Mouse.buttons == 0, "Emergency releases F24 and mouse buttons and clears queued keys");
 send('F', 1000); advance(1001000);
 check(!HID().f24Down() && !armed, "Lease timeout leaves F24 released and firmware disarmed");
 keys = HID().reports.size(); send('F', 5);
 check(HID().reports.size() == keys, "Expired lease rejects F24 until explicit rearm");
 send('X'); advance(1000); send('F', 1000); Serial.open = false; loop();
 check(!HID().f24Down() && !armed, "CDC disconnect releases F24"); Serial.open = true;
 send('X'); advance(1000); send('F', 1000); USBDevice.online = false; loop();
 check(!HID().f24Down() && !armed, "USB deconfiguration releases F24"); USBDevice.online = true;
 send('X'); advance(1000); send('F', 5); advance(5000); advance(1000); keys = HID().reports.size(); advance(20000);
 check(!HID().f24Down() && HID().reports.size() == keys, "F24 never repeats autonomously");
 for (int i = 0; i < 20; ++i) send('F', 5);
 check(count == 16 && HID().f24Down(), "F24 uses the bounded click queue");
 send('X');

 advance(1000); send('C', 5); advance(5000); advance(1000);
 for (int i = 0; i < 9000; ++i) { advance(250000); send('K'); }
 send('C', 5);
 check(armed && Mouse.buttons == 1 && count == 0, "First click works after over 36 minutes with heartbeat only");
 advance(5000);
 fakeUs = UINT32_MAX - 3000ULL;
 send('X');
 send('C', 2); advance(2500); send('F', 5);
 check(Mouse.buttons == 0 && !HID().f24Down() && count == 1, "Queued output waits for the full gap near micros rollover");
 advance(1000);
 check(HID().f24Down() && count == 0, "The report gap expires across micros rollover");
 send('X');

 using Hwac::LedDrive;
 constexpr uint16_t silent = Hwac::BoardLeds::Default | 1;
 constexpr uint16_t custom = (80u << 8) | (4u << 2) | (2u << 5) | 2u;
 send('L', silent);
 auto quiet = leds.update(millis(), true, true);
 check(quiet.rx == LedDrive::Off && quiet.tx == LedDrive::Off, "Silent mode disables both programmable indicators");
 setup();
 send('Y');
 check(leds.value() == silent && boardId == 0x12345678 && Serial.output.find("LED|" + std::to_string(silent)) != std::string::npos,
  "LED configuration persists across reset without changing the pairing ID");
 send('L', 0xFFFF);
 check(leds.value() == silent, "Invalid LED settings leave the saved mode intact");
 send('L', custom);
 send('X');
 advance(1000);
 send('C', 5);
 auto pulse = leds.update(millis(), true, armed);
 advance(82000);
 auto expired = leds.update(millis(), true, armed);
 check(pulse.rx == LedDrive::On && pulse.tx == LedDrive::On && expired.rx == LedDrive::Off && expired.tx == LedDrive::On,
  "Custom RX output pulse expires independently of the TX connection indicator");
 Serial.open = false; loop();
 auto disconnected = leds.update(millis(), false, false);
 check(disconnected.tx == LedDrive::Off, "Connected indicator turns off when the serial link closes");
 Serial.open = true;
 send('L', Hwac::BoardLeds::Default);
 auto basic = leds.update(millis(), true, false);
 check(basic.rx == LedDrive::UsbActivity && basic.tx == LedDrive::UsbActivity, "Basic mode returns both indicators to USB activity");

 send('X'); advance(1000);
 reports = Mouse.movements.size();
 send('C', Hwac::ClickWiggleFlag | 5, true);
 send('C', Hwac::ClickWiggleFlag | 1001);
 send('F', Hwac::ClickWiggleFlag | 5);
 check(Mouse.movements.size() == reports && Mouse.buttons == 0 && !HID().f24Down(), "Invalid wiggle frames produce no output");
 send('C', 5);
 check(Mouse.movements.size() == reports && Mouse.buttons == 1, "Unflagged clicks preserve stationary output");
 advance(6000); advance(1000);
 send('R', Hwac::ClickWiggleFlag | 5);
 check(Mouse.movements.size() == reports + 2 && Mouse.movements[reports].x == 1 &&
  Mouse.movements[reports + 1].x == -1 && Mouse.movements[reports].y == 0 && Mouse.movements[reports + 1].y == 0 &&
  Mouse.movements[reports].buttons == 0 && Mouse.movements[reports + 1].buttons == 0 && Mouse.buttons == 2,
  "Flagged click sends one horizontal count each way before pressing");
 advance(4999); check(Mouse.buttons == 2, "Wiggle preserves the requested button hold time");
 advance(1); check(Mouse.buttons == 0, "Wiggle releases at the normal deadline");
 advance(1000); send('D', 1); send('M', Hwac::ClickWiggleFlag | 5);
 check(Mouse.buttons == 5 && Mouse.movements.size() == reports + 2, "Wiggle leaves a board-held button stationary");
 send('X');

 USBSetup productRequest = {0x80, GET_DESCRIPTOR, IPRODUCT, USB_STRING_DESCRIPTOR_TYPE};
 check(usbProductName.descriptor(productRequest) == 0, "Default USB product name comes from the board package");
 send('N', 1, true);
 send('N', 3);
 check(usbProductName.savedMode() == Hwac::UsbMode::Board, "Bad USB mode commands leave EEPROM unchanged");
 send('N', 1);
 check(usbProductName.savedMode() == Hwac::UsbMode::Input && usbProductName.descriptor(productRequest) == 0 &&
  Serial.output.find("USBNAME|1|0\r\n") != std::string::npos, "USB name push saves the preference for next USB power-up");
 Hwac::UsbProductName nextBoot;
 check(nextBoot.descriptor(productRequest) > 0 && usbControlResponse ==
  std::vector<uint8_t>({30, 3, 'H', 0, 'W', 0, 'A', 0, 'C', 0, ' ', 0, 'U', 0,
   'S', 0, 'B', 0, ' ', 0, 'I', 0, 'n', 0, 'p', 0, 'u', 0, 't', 0}),
  "Next USB power-up returns the exact UTF-16LE product string");
 USBSetup serialRequest = {0x80, GET_DESCRIPTOR, 3, USB_STRING_DESCRIPTOR_TYPE};
 USBSetup deviceRequest = {0x80, GET_DESCRIPTOR, 0, 1};
 char serialName[] = "HID";
 check(nextBoot.descriptor(serialRequest) == 0 && nextBoot.descriptor(deviceRequest) == 0 &&
  nextBoot.serialSuffix(serialName) == 0 && std::string(serialName) == "HID",
  "Changing the product string preserves the default device descriptor and serial");
 Serial.output.clear();
 send('Z');
 check(Serial.output == "USBNAME|1|0\r\n", "USB name query reports saved and active modes");
 Serial.output.clear();
 send('N', 2);
 check(Serial.output == "USBNAME|2|0\r\n" && usbProductName.activeMode() == Hwac::UsbMode::Board,
  "Dedicated mouse mode waits for USB power-up");
 Hwac::UsbProductName mouseBoot;
 usbControlResponse.clear();
 check(mouseBoot.activeMode() == Hwac::UsbMode::Mouse && mouseBoot.descriptor(productRequest) > 0 &&
  usbControlResponse == std::vector<uint8_t>({30, 3, 'H', 0, 'W', 0, 'A', 0, 'C', 0, ' ', 0, 'U', 0,
   'S', 0, 'B', 0, ' ', 0, 'M', 0, 'o', 0, 'u', 0, 's', 0, 'e', 0}),
  "Mouse mode exposes the HWAC USB Mouse product string");
 Hwac::MouseOutput dedicatedMouse(mouseBoot.activeMode() == Hwac::UsbMode::Mouse);
 uint8_t interfaceCount = 2;
 usbControlResponse.clear();
 check(dedicatedMouse.interfaceDescriptor(&interfaceCount) == 25 && interfaceCount == 3 &&
  usbControlResponse[5] == 3 && usbControlResponse[6] == 1 && usbControlResponse[7] == 2 &&
  usbControlResponse[20] == 0x84 && usbControlResponse[24] == 1,
  "The dedicated interface advertises a HID Boot Mouse and a 1 ms interrupt IN endpoint");
 USBSetup reportRequest{0x81, GET_DESCRIPTOR, 0, HID_REPORT_DESCRIPTOR_TYPE, 2, 50};
 usbControlResponse.clear();
 check(dedicatedMouse.descriptor(reportRequest) == 50 &&
  std::find(usbControlResponse.begin(), usbControlResponse.end(), 0x85) == usbControlResponse.end(),
  "The dedicated mouse report descriptor uses no report ID");
 USBSetup getProtocol{0xA1, HID_GET_PROTOCOL, 0, 0, 2, 1};
 USBSetup bootProtocol{0x21, HID_SET_PROTOCOL, 0, 0, 2};
 usbControlResponse.clear();
 check(dedicatedMouse.control(getProtocol) && usbControlResponse == std::vector<uint8_t>{1} &&
  dedicatedMouse.control(bootProtocol), "The mouse starts in report protocol and accepts boot protocol");
 usbControlResponse.clear();
 check(dedicatedMouse.control(getProtocol) && usbControlResponse == std::vector<uint8_t>{0},
  "GET_PROTOCOL returns the active boot protocol");
 dedicatedMouse.press(Hwac::MouseLeft);
 dedicatedMouse.move(-2, 5);
 check(usbReports.size() == 2 && usbReports[0].endpoint == (4 | TRANSFER_RELEASE) &&
  usbReports[0].data == std::vector<uint8_t>({1, 0, 0}) && usbReports[1].data == std::vector<uint8_t>({1, 254, 5}),
  "Dedicated mouse sends unnumbered button and movement packets while preserving hold state");
 USBSetup getReport{0xA1, HID_GET_REPORT, 0, HID_REPORT_TYPE_INPUT, 2, 3};
 usbControlResponse.clear();
 check(dedicatedMouse.control(getReport) && usbControlResponse == std::vector<uint8_t>({1, 0, 0}),
  "A control read returns the current buttons without replaying relative movement");
 keys = HID().reports.size();
 keyboard.setPressed(true);
 keyboard.setPressed(false);
 check(HID().reports.size() == keys + 2 && !HID().f24Down() && usbReports.size() == 2,
  "F24 press and release never send packets on the dedicated mouse endpoint");
 bootProtocol.wValueL = 1;
 dedicatedMouse.release(Hwac::MouseLeft);
 check(dedicatedMouse.control(bootProtocol) && usbReports.back().data == std::vector<uint8_t>({0, 0, 0}),
  "The mouse sends a separate release packet and accepts report protocol again");
 USBSetup idleRequest{0x21, HID_SET_IDLE, 0, 2, 2};
 check(dedicatedMouse.control(idleRequest), "The mouse accepts the host's HID idle rate");
 size_t mousePackets = usbReports.size();
 fakeUs += 7000; dedicatedMouse.serviceIdle();
 check(usbReports.size() == mousePackets, "An idle report waits for the configured period");
 fakeUs += 1000; dedicatedMouse.serviceIdle();
 check(usbReports.size() == mousePackets + 1 && usbReports.back().data == std::vector<uint8_t>({0, 0, 0}),
  "Idle sends current button state without movement");
 send('N', 0);
 Hwac::UsbProductName restored;
 check(restored.descriptor(productRequest) == 0, "Restore uses the original USB product name after power-up");

 Hwac::Parser p; uint8_t op = 0; uint16_t value = 0;
 uint8_t f[] = {0xA5, 'C', 5, 0, 0xCB};
 p.push(f[0], 0, op, value); p.push(f[1], 100, op, value);
 bool accepted = false; for (auto b : f) accepted = p.push(b, 101, op, value) || accepted;
 check(accepted && op == 'C' && value == 5 && p.errors == 1, "Parser timeout and shared golden CRC vector");
 const uint8_t standard[] = {'1','2','3','4','5','6','7','8','9'};
 check(Hwac::crc8(standard, 9) == 0xF4, "Standard CRC vector");
 std::cout << passed << " firmware simulation checks passed (no USB hardware).\n";
}
