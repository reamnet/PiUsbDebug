using System.Buffers.Binary;

namespace HWAutoClick.Core;

public static class HidReports
{
    public static string[] Describe(ReadOnlySpan<byte> packet)
    {
        var (size, count) = Dimensions(packet);
        var result = new List<string>();
        for (int i = 0; i < Math.Min(count, 8); i++)
        {
            var report = packet.Slice(checked(32 + i * (int)size), (int)size);
            result.Add(Convert.ToHexString(report[..Math.Min(report.Length, 64)]) + (report.Length > 64 ? $"… ({size} bytes; first 64 shown)" : $" ({size} bytes)"));
        }
        if (count > 8) result.Add($"{count - 8} additional reports omitted from this packet.");
        return result.ToArray();
    }
    public delegate void ReportVisitor(ReadOnlySpan<byte> report);
    public static void Visit(ReadOnlySpan<byte> packet, ReportVisitor visitor)
    {
        var (size, count) = Dimensions(packet);
        // Trigger processing visits all reports, including releases past the monitor's log limit.
        for (int i = 0; i < count; i++) visitor(packet.Slice(checked(32 + i * size), size));
    }
    private static (int Size, int Count) Dimensions(ReadOnlySpan<byte> packet)
    {
        if (packet.Length < 32 || BinaryPrimitives.ReadUInt32LittleEndian(packet) != 2)
            throw new InvalidDataException("Not a Windows x64 raw HID packet.");
        uint size = BinaryPrimitives.ReadUInt32LittleEndian(packet[24..]);
        uint count = BinaryPrimitives.ReadUInt32LittleEndian(packet[28..]);
        if (size == 0 || count == 0 || (ulong)size * count > (ulong)(packet.Length - 32))
            throw new InvalidDataException("Invalid raw HID report lengths.");
        return ((int)size, (int)count);
    }
}
