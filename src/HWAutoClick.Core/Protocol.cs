namespace HWAutoClick.Core;

public readonly record struct Command(byte Op, ushort Value = 0, long KeyTimestamp = 0,
    CancellationToken Cancellation = default, bool CursorWiggle = false)
{
    public static readonly Command ReleaseAll = new((byte)'X');
    public static readonly Command Identify = new((byte)'?');
    public static readonly Command Heartbeat = new((byte)'K');
    public static readonly Command ReadLeds = new((byte)'Y');
}

public static class Protocol
{
    public const int FrameSize = 5;
    public const byte Sync = 0xA5;
    private const ushort ClickWiggleFlag = 0x8000;
    public static byte Crc(ReadOnlySpan<byte> bytes)
    {
        byte crc = 0;
        foreach (byte b in bytes)
        {
            crc ^= b;
            for (int bit = 0; bit < 8; bit++) crc = (byte)((crc & 0x80) != 0 ? (crc << 1) ^ 7 : crc << 1);
        }
        return crc;
    }
    public static void Encode(Command command, Span<byte> frame)
    {
        ushort value = command.Value;
        if (command.CursorWiggle && (command.Op is (byte)'C' or (byte)'R' or (byte)'M')) value |= ClickWiggleFlag;
        frame[0] = Sync; frame[1] = command.Op;
        frame[2] = (byte)value; frame[3] = (byte)(value >> 8);
        frame[4] = Crc(frame[..4]);
    }
    public static Command Move(sbyte x, sbyte y) => new((byte)'V', (ushort)((byte)x | ((byte)y << 8)));
    public static bool TryIdentity(string line, out DeviceIdentity? identity)
    {
        identity = null;
        var p = line.Trim().Split('|');
        if (p.Length != 7 || p[0] != "HWAC/1" || string.IsNullOrWhiteSpace(p[1]) || p[2].Length != 8 ||
            !uint.TryParse(p[2], System.Globalization.NumberStyles.HexNumber, null, out uint id) ||
            !uint.TryParse(p[3], out uint clicks) || !uint.TryParse(p[4], out uint errors) || !uint.TryParse(p[5], out uint overflow) || (p[6] != "0" && p[6] != "1")) return false;
        identity = new(p[1], id, clicks, errors, overflow, p[6] == "1");
        return true;
    }
}
public sealed record DeviceIdentity(string Firmware, uint Id, uint Clicks, uint Errors, uint Overflow, bool Armed)
{
    public bool Paired => Id != 0 && Id != uint.MaxValue;
    public string IdText => Id.ToString("X8");
    public bool SupportsMotion => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 1, 0);
    public bool SupportsF24 => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 2, 0);
    public bool SupportsLeds => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 3, 0);
    public bool SupportsCursorWiggle => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 4, 0);
    public bool SupportsUsbName => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 5, 0);
    public bool SupportsUsbMouse => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 6, 0);
    public bool SupportsBootMouse => System.Version.TryParse(Firmware, out var version) && version >= new System.Version(1, 6, 1);
}
public interface IKeyboardSink
{
    bool TapF24();
    bool TapKey(int key);
}
public interface IMotionSink
{
    bool TryMove(sbyte x, sbyte y);
    void StopMotion();
}

/// <summary>Latest movement only. Clear cancels any report that has not already been taken by the serial worker.</summary>
public sealed class MotionMailbox
{
    private int pending;
    public void Offer(sbyte x, sbyte y) => Interlocked.Exchange(ref pending, 0x10000 | Protocol.Move(x, y).Value);
    public void Clear() => Interlocked.Exchange(ref pending, 0);
    public bool TryTake(out Command command)
    {
        int value = Interlocked.Exchange(ref pending, 0);
        command = new((byte)'V', (ushort)value);
        return value != 0;
    }
}
public interface ICommandSink
{
    bool TrySend(Command command);
    void EmergencyStop();
}
