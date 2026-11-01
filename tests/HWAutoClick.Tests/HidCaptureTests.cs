using System.Buffers.Binary;
using System.Reflection;
using System.Runtime.InteropServices;
using HWAutoClick.Core;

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
        var type = typeof(HWAutoClick.Windows.LogitechHidCapture);
        Type Native(string name) => type.GetNestedType(name, BindingFlags.NonPublic)!;
        check(Marshal.SizeOf(Native("Device")) == 16 && Marshal.SizeOf(Native("DeviceInfo")) == 32 && Marshal.OffsetOf(Native("DeviceInfo"), "UsagePage").ToInt32() == 20,
            "HID discovery structures match Windows x64 Raw Input layouts");
        check(Marshal.SizeOf(Native("Caps")) == 64 && Marshal.OffsetOf(Native("Caps"), "InputBytes").ToInt32() == 4 && Marshal.SizeOf(Native("Header")) == 24 && Marshal.SizeOf(Native("Registration")) == 16,
            "HID report-capability/header/registration layouts match the native API");
    }
}
