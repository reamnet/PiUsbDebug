namespace HWAutoClick.Core;

/// <summary>A narrowly scoped profile for the user's C547 G6 press/release capture; not a general HID++ decoder.</summary>
public sealed class LogitechG6Trigger(Action<int, bool> send)
{
    public const int KeyCode = 0x1006;
    public const string Name = "Logitech G6 (C547 captured HID)";
    private static readonly byte[] Press = Convert.FromHexString("11010C0002000000000000000000000000000000");
    private readonly HashSet<long> held = new();
    public void Process(long device, uint vendor, uint product, ushort page, ushort usage, ReadOnlySpan<byte> report)
    {
        if (vendor != 0x046D || product != 0xC547 || page != 0xFF00 || usage != 2 || report.Length < 4 || !report[..4].SequenceEqual(Press.AsSpan(0, 4))) return;
        // Only the exact observed pressed state is accepted. An unknown state in this
        // same notification stream releases the trigger instead of guessing at bits/CIDs.
        bool down = report.SequenceEqual(Press);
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
