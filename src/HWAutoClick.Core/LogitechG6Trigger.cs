namespace HWAutoClick.Core;

/// <summary>A narrowly scoped profile for the user's C547 G6 press/release capture; not a general HID++ decoder.</summary>
public sealed class LogitechG6Trigger(Action<int, bool> send)
{
    public const int KeyCode = 0x1006;
    public const string Name = "Logitech G6 (C547 captured HID)";
    private static readonly byte[] Header = [0x11, 0x01, 0x0C, 0x00];
    private readonly HashSet<long> held = new();
    public void Process(long device, uint vendor, uint product, ushort page, ushort usage, ReadOnlySpan<byte> report)
    {
        if (vendor != 0x046D || product != 0xC547 || page != 0xFF00 || usage != 2 || report.Length < 4 || !report[..4].SequenceEqual(Header)) return;
        // The combined capture shows a button bitmap: G6 = payload 02 00,
        // right-click = 00 02, both = 02 02. Test only G6's bit, not the entire state.
        // A malformed notification in this same stream releases conservatively.
        bool down = report.Length == 20 && (report[4] & 0x02) != 0;
        bool wasDown = held.Count > 0;
        if (down) held.Add(device); else held.Remove(device);
        if (wasDown != (held.Count > 0)) send(KeyCode, held.Count > 0);
    }
    public void Remove(long device)
    {
        bool wasDown = held.Count > 0;
        held.Remove(device);
        if (wasDown && held.Count == 0) send(KeyCode, false);
    }
    public void Clear()
    {
        bool wasDown = held.Count > 0; held.Clear();
        if (wasDown) send(KeyCode, false);
    }
}
