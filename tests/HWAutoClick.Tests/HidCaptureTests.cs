using System.Buffers.Binary;
using System.Reflection;
using System.Runtime.InteropServices;
using HWAutoClick.Core;
using HWAutoClick.Windows;

static class HidCaptureTests
{
    public static void Run(Action<bool, string> check)
    {
        byte[] Packet(int size, int count)
        {
            var packet = new byte[32 + size * count];
            BinaryPrimitives.WriteUInt32LittleEndian(packet, 2);
            BinaryPrimitives.WriteUInt32LittleEndian(packet.AsSpan(4), (uint)packet.Length);
            BinaryPrimitives.WriteUInt32LittleEndian(packet.AsSpan(24), (uint)size);
            BinaryPrimitives.WriteUInt32LittleEndian(packet.AsSpan(28), (uint)count);
            return packet;
        }
        void Reject(byte[] packet, string name)
        {
            bool rejected = false; try { HidReports.Describe(packet); } catch (InvalidDataException) { rejected = true; }
            check(rejected, name);
        }
        var normal = Packet(4, 2); normal[32] = 0x11; normal[33] = 0xFF; normal[36] = 0x10;
        var result = HidReports.Describe(normal);
        check(result.Length == 2 && result[0] == "11FF0000 (4 bytes)" && result[1] == "10000000 (4 bytes)", "Raw HID capture preserves report bytes and separates reports in a packet");
        Reject(new byte[24], "Truncated HID headers rejected");
        var wrongType = Packet(4, 1); wrongType[0] = 0;
        Reject(wrongType, "Mouse packets are not misinterpreted as vendor HID data");
        Reject(Packet(0, 1), "Zero-length HID reports rejected");
        var overflow = Packet(4, 1); BinaryPrimitives.WriteUInt32LittleEndian(overflow.AsSpan(24), uint.MaxValue); BinaryPrimitives.WriteUInt32LittleEndian(overflow.AsSpan(28), uint.MaxValue);
        Reject(overflow, "Overflowing HID report counts cannot bypass packet bounds");
        Reject(Packet(4, 2)[..^1], "HID report lengths must fit the received buffer");
        var large = HidReports.Describe(Packet(128, 20));
        check(large.Length == 9 && large.Take(8).All(line => line.Contains("first 64 shown")) && large[8].Contains("12 additional"), "HID capture bounds report size and per-packet logging");
        var monitor = new InputMonitor(); monitor.Hid("receiver", normal);
        check(monitor.Snapshot().Length == 0, "Vendor reports are not captured while monitoring is off");
        monitor.Start(); int generation = monitor.Version; monitor.Hid("receiver", normal);
        check(monitor.Snapshot().Contains("Logitech HID: 11FF0000") && monitor.Snapshot().Contains("receiver"), "Input monitor labels driver-delivered Logitech HID bytes");
        monitor.Start(); check(monitor.Version != generation && monitor.Snapshot().Length == 0, "Restarting capture requests fresh HID discovery and clears old events");
        monitor.Mouse("first", 1, false, eventTime: 100);
        monitor.Mouse("second", 0, false, eventTime: 125);
        monitor.Mouse("first", 2, false, eventTime: 150);
        check(monitor.ClickSource(101, 152, false) == "first", "Click source uses both edges, ignoring movement from other mice");
        check(monitor.ClickSource(200, 250, false) == null && monitor.ClickSource(100, 150, true) == null,
            "Stale edges and the wrong primary button cannot select a mouse");
        monitor.Mouse("second", 1, false, eventTime: 103);
        check(monitor.ClickSource(100, 150, false) == null, "Ambiguous simultaneous clicks select no device");
        monitor.Mouse("first", 1, false, eventTime: 200);
        monitor.Mouse("second", 2, false, eventTime: 250);
        check(monitor.ClickSource(200, 250, false) == null, "A split-device press and release are rejected");
        monitor.Mouse("board", 1, true, eventTime: 300);
        monitor.Mouse("board", 2, true, eventTime: 350);
        check(monitor.ClickSource(300, 350, false) == null, "Board output cannot select a mouse");
        monitor.Mouse("right", 4, false, eventTime: int.MaxValue);
        monitor.Mouse("right", 8, false, eventTime: int.MinValue + 100);
        check(monitor.ClickSource(int.MinValue, int.MinValue + 100, true) == "right", "Swapped primary button supports clock rollover");
        monitor.Pause();
        check(monitor.ClickSource(int.MinValue, int.MinValue + 100, true) == null, "Paused capture cannot select a mouse");
        monitor.Start();
        check(monitor.ClickSource(int.MinValue, int.MinValue + 100, true) == null, "Restart discards previous mouse edges");

        MouseHidInfo.ButtonCaps[] buttons = [
            new() { Page = 9, IsRange = 1, Usage = 1, UsageMax = 5, ReportId = 4 },
            new() { Page = 9, Usage = 1, ReportId = 4 }, new() { Page = 9, Usage = 2, ReportId = 0 },
            new() { Page = 0xFF00, Usage = 1, ReportId = 0x11 }];
        check(MouseHidInfo.ButtonReports(buttons, false) == "04" && MouseHidInfo.ButtonReports(buttons, true) == "00 (unnumbered), 04"
            && MouseHidInfo.ButtonReports([], false) == "unavailable", "Button report IDs match usage ranges and exclude unrelated vendor reports");
        var mouse = new MouseHidInfo("device path", 0x123, 0xABC, 0x100, new() { Usage = 2, UsagePage = 1, InputBytes = 7 }, "04");
        check(mouse.Details.Contains("VID 0123 PID 0ABC · usage 0001:0002") && mouse.Details.Contains("device path") &&
            mouse.Details.Contains("input=7") && mouse.Details.Contains("IDs: 04"), "Clipboard includes the selected collection's IDs, path and report sizes");
        check(Marshal.SizeOf<MouseHidInfo.Attributes>() == 12 && Marshal.SizeOf<MouseHidInfo.ButtonCaps>() == 72 &&
            Marshal.OffsetOf<MouseHidInfo.ButtonCaps>("Usage").ToInt32() == 56 && Marshal.OffsetOf<HidCapabilities>("InputButtonCaps").ToInt32() == 46,
            "Mouse metadata structures match Windows HID parser layouts");
        var type = typeof(LogitechHidCapture);
        Type Native(string name) => type.GetNestedType(name, BindingFlags.NonPublic)!;
        check(Marshal.SizeOf(Native("Device")) == 16 && Marshal.SizeOf(Native("DeviceInfo")) == 32 && Marshal.OffsetOf(Native("DeviceInfo"), "UsagePage").ToInt32() == 20,
            "HID discovery structures match Windows x64 Raw Input layouts");
        check(Marshal.SizeOf<HidCapabilities>() == 64 && Marshal.OffsetOf<HidCapabilities>("InputBytes").ToInt32() == 4 && Marshal.SizeOf(Native("Header")) == 24 && Marshal.SizeOf(Native("Registration")) == 16,
            "HID report-capability/header/registration layouts match the native API");
    }
}
