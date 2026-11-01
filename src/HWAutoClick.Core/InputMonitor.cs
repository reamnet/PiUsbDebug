using System.Collections.Concurrent;

namespace HWAutoClick.Core;

public sealed class InputMonitor
{
    private readonly ConcurrentQueue<string> entries = new();
    private int enabled;
    private int version;
    public bool IsCapturing => Volatile.Read(ref enabled) != 0;
    public int Version => Volatile.Read(ref version);
    private static readonly (ushort Flag, string Name)[] Edges =
    [ (1, "Left down"), (2, "Left up"), (4, "Right down"), (8, "Right up"),
      (0x10, "Middle down"), (0x20, "Middle up"), (0x40, "X1 / Back down"), (0x80, "X1 / Back up"),
      (0x100, "X2 / Forward down"), (0x200, "X2 / Forward up") ];
    public void Start() { Clear(); Interlocked.Increment(ref version); Volatile.Write(ref enabled, 1); }
    public void Pause() => Volatile.Write(ref enabled, 0);
    public void Clear() { while (entries.TryDequeue(out _)) { } }
    public string Snapshot() => string.Join(Environment.NewLine, entries.ToArray());
    public void Info(string message) { if (IsCapturing) Add(message); }
    public void Hid(string device, ReadOnlySpan<byte> packet)
    {
        if (!IsCapturing) return;
        foreach (string report in HidReports.Describe(packet)) Add($"Logitech HID: {report} · {device}");
    }
    public void Mouse(string device, ushort flags, bool board)
    {
        if (Volatile.Read(ref enabled) == 0) return;
        foreach (var (flag, name) in Edges)
            if ((flags & flag) != 0) Add($"Raw mouse: {name} · {(board ? "board output" : "device input")} · {device}");
    }
    public void Key(int key, bool down, bool injected, bool ownOutput)
    {
        // Only the relevant spare/function/navigation keys; never capture normal typed text.
        if (Volatile.Read(ref enabled) == 0 || !(key is >= 0x7C and <= 0x87 or >= 0x21 and <= 0x28 or 0x2D or 0x2E)) return;
        string name = key >= 0x7C ? $"F{key - 0x70 + 1}" : key switch
        { 0x21 => "PageUp", 0x22 => "PageDown", 0x23 => "End", 0x24 => "Home", 0x25 => "Left", 0x26 => "Up", 0x27 => "Right", 0x28 => "Down", 0x2D => "Insert", _ => "Delete" };
        Add($"{(ownOutput ? "App software output" : injected ? "Injected key" : "Keyboard event")}: {name} {(down ? "down" : "up")}");
    }
    private void Add(string line)
    {
        entries.Enqueue($"{DateTimeOffset.Now:HH:mm:ss.fff} {line}");
        while (entries.Count > 200) entries.TryDequeue(out _);
    }
}
