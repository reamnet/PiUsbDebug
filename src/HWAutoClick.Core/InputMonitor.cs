using System.Collections.Concurrent;

namespace HWAutoClick.Core;

public sealed class InputMonitor
{
    private readonly ConcurrentQueue<string> entries = new();
    private readonly Queue<(int Time, ushort Flags, string Path, bool Board)> edges = new();
    private int enabled;
    private int version;
    private int allKeys;
    public bool ShowAllKeys
    {
        get => Volatile.Read(ref allKeys) != 0;
        set => Volatile.Write(ref allKeys, value ? 1 : 0);
    }
    public bool IsCapturing => Volatile.Read(ref enabled) != 0;
    public int Version => Volatile.Read(ref version);
    public void Start() { Clear(); Interlocked.Increment(ref version); Volatile.Write(ref enabled, 1); }
    public void Pause() => Volatile.Write(ref enabled, 0);
    public void Clear()
    {
        lock (edges) edges.Clear();
        while (entries.TryDequeue(out _)) { }
    }

    // WPF and WM_INPUT use Windows message times on different threads. Allow one
    // timer tick of skew, including across the signed millisecond counter rollover.
    public string? ClickSource(int pressed, int released, bool swapped)
    {
        static bool Near(int time, int target) => unchecked(time - target) is >= -16 and <= 16;
        int down = swapped ? 4 : 1;
        string? path = null;
        bool sawDown = false, sawUp = false;
        lock (edges)
        {
            if (!IsCapturing) return null;
            foreach (var edge in edges)
            {
                bool press = (edge.Flags & down) != 0 && Near(edge.Time, pressed);
                bool release = (edge.Flags & (down << 1)) != 0 && Near(edge.Time, released);
                if (!press && !release) continue;
                if (edge.Board || (path != null && path != edge.Path)) return null;
                path = edge.Path;
                sawDown |= press;
                sawUp |= sawDown && release;
            }
        }
        return sawUp ? path : null;
    }
    public string Snapshot() => string.Join(Environment.NewLine, entries.ToArray());
    public void Info(string message) { if (IsCapturing) Add(message); }
    public void Hid(string device, ReadOnlySpan<byte> packet)
    {
        if (!IsCapturing) return;
        foreach (string report in HidReports.Describe(packet)) Add($"Logitech HID: {report} · {device}");
    }
    public void Mouse(string device, ushort flags, bool board, short wheelDelta = 0, int? eventTime = null)
    {
        if (Volatile.Read(ref enabled) == 0) return;
        if (eventTime is int time && (flags & 0x0F) != 0)
        {
            lock (edges)
            {
                if (edges.Count == 32) edges.Dequeue();
                edges.Enqueue((time, flags, device, board));
            }
        }
        string source = board ? "board output" : "device input";
        for (int index = 0; index < MouseButtonTriggers.Buttons.Count; index++)
        {
            string name = MouseButtonTriggers.Buttons[index].Name;
            int down = 1 << (2 * index);
            if ((flags & down) != 0) Add($"Raw mouse: {name} down · {source} · {device}");
            if ((flags & (down << 1)) != 0) Add($"Raw mouse: {name} up · {source} · {device}");
        }
        if (wheelDelta == 0) return;
        if ((flags & MouseButtonTriggers.VerticalWheel) != 0)
            Add($"Raw mouse: Wheel {(wheelDelta > 0 ? "up" : "down")} ({wheelDelta}) · {source} · {device}");
        if ((flags & MouseButtonTriggers.HorizontalWheel) != 0)
            Add($"Raw mouse: Wheel {(wheelDelta > 0 ? "right" : "left")} ({wheelDelta}) · {source} · {device}");
    }
    public void Key(int key, bool down, bool injected, bool ownOutput)
    {
        if (!IsCapturing) return;
        bool spareKey = key is >= 0x7C and <= 0x87 or >= 0x21 and <= 0x28 or 0x2D or 0x2E;
        if (!spareKey && !(ShowAllKeys && (Settings.IsKeyboardTrigger(key) || key == 0x7B))) return;
        string name = key switch
        {
            >= 0x70 and <= 0x87 => $"F{key - 0x70 + 1}",
            >= '0' and <= '9' or >= 'A' and <= 'Z' => ((char)key).ToString(),
            0x21 => "PageUp", 0x22 => "PageDown", 0x23 => "End", 0x24 => "Home", 0x25 => "Left", 0x26 => "Up", 0x27 => "Right", 0x28 => "Down", 0x2D => "Insert", 0x2E => "Delete",
            _ => $"VK 0x{key:X2}"
        };
        Add($"{(ownOutput ? "App software output" : injected ? "Injected key" : "Keyboard event")}: {name} {(down ? "down" : "up")}");
    }
    private void Add(string line)
    {
        entries.Enqueue($"{DateTimeOffset.Now:HH:mm:ss.fff} {line}");
        while (entries.Count > 200) entries.TryDequeue(out _);
    }
}
