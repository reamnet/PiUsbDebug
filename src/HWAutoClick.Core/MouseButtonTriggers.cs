namespace HWAutoClick.Core;

/// <summary>Standard Windows Raw Input X1/X2 edges. Logitech G-names are not Windows button IDs.</summary>
public sealed class MouseButtonTriggers(Action<int, bool> send)
{
    private readonly Dictionary<long, byte> held = new();
    public static bool IsMouseTrigger(int key) => key is 5 or 6;
    public void Process(long device, ushort flags)
    {
        for (int bit = 0; bit < 2; bit++)
        {
            int down = 0x40 << (bit * 2), up = down << 1;
            if ((flags & down) != 0)
            { held.TryGetValue(device, out byte state); Set(device, state, (byte)(state | 1 << bit)); }
            if ((flags & up) != 0)
            { held.TryGetValue(device, out byte state); Set(device, state, (byte)(state & ~(1 << bit))); }
        }
    }
    public void Remove(long device)
    {
        if (held.TryGetValue(device, out byte previous)) Set(device, previous, 0);
    }
    private void Set(long device, byte previous, byte state)
    {
        if (state == previous) return;
        byte before = (byte)held.Values.Aggregate(0, (a, b) => a | b);
        if (state == 0) held.Remove(device); else held[device] = state;
        byte after = (byte)held.Values.Aggregate(0, (a, b) => a | b);
        for (int bit = 0; bit < 2; bit++)
            if ((before & 1 << bit) != (after & 1 << bit)) send(5 + bit, (after & 1 << bit) != 0);
    }
}
