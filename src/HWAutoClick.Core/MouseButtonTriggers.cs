namespace HWAutoClick.Core;

/// <summary>Standard Windows Raw Input mouse buttons and wheel steps.</summary>
public sealed class MouseButtonTriggers(Action<int, bool> send)
{
    public const int WheelUp = 0x1010, WheelDown = 0x1011, WheelLeft = 0x1012, WheelRight = 0x1013;
    public const ushort VerticalWheel = 0x0400, HorizontalWheel = 0x0800;
    private static readonly (int Key, string Name)[] buttons =
    [
        (1, "Left"), (2, "Right"), (4, "Middle"), (5, "X1 / Back"), (6, "X2 / Forward")
    ];
    public static IReadOnlyList<(int Key, string Name)> Buttons { get; } = Array.AsReadOnly(buttons);
    public static IReadOnlyList<(int Key, string Name)> Wheels { get; } = Array.AsReadOnly(
        new[] { (WheelUp, "Wheel up"), (WheelDown, "Wheel down"), (WheelLeft, "Wheel left"), (WheelRight, "Wheel right") });

    private readonly Dictionary<long, byte> held = new();
    private readonly Dictionary<long, (int Vertical, int Horizontal)> wheelRemainders = new();
    public static bool IsMouseTrigger(int key) => key is 1 or 2 or 4 or 5 or 6 || IsWheelTrigger(key);
    public static bool IsWheelTrigger(int key) => key is >= WheelUp and <= WheelRight;

    public void Process(long device, ushort flags, short wheelDelta = 0)
    {
        for (int bit = 0; bit < buttons.Length; bit++)
        {
            int down = 1 << (bit * 2), up = down << 1;
            if ((flags & down) != 0)
            { held.TryGetValue(device, out byte state); Set(device, state, (byte)(state | 1 << bit)); }
            if ((flags & up) != 0)
            { held.TryGetValue(device, out byte state); Set(device, state, (byte)(state & ~(1 << bit))); }
        }
        if ((flags & (VerticalWheel | HorizontalWheel)) == 0) return;

        wheelRemainders.TryGetValue(device, out var remainder);
        if ((flags & VerticalWheel) != 0)
            remainder.Vertical = EmitWheelSteps(remainder.Vertical + wheelDelta, WheelUp, WheelDown);
        if ((flags & HorizontalWheel) != 0)
            remainder.Horizontal = EmitWheelSteps(remainder.Horizontal + wheelDelta, WheelRight, WheelLeft);
        if (remainder == (0, 0)) wheelRemainders.Remove(device);
        else wheelRemainders[device] = remainder;
    }

    private int EmitWheelSteps(int delta, int positive, int negative)
    {
        const int wheelStep = 120;
        int key = delta > 0 ? positive : negative;
        for (int step = Math.Abs(delta / wheelStep); step > 0; step--)
        {
            send(key, true);
            send(key, false);
        }
        return delta % wheelStep;
    }

    public void Remove(long device)
    {
        if (held.TryGetValue(device, out byte previous)) Set(device, previous, 0);
        wheelRemainders.Remove(device);
    }
    private void Set(long device, byte previous, byte state)
    {
        if (state == previous) return;
        byte before = (byte)held.Values.Aggregate(0, (a, b) => a | b);
        if (state == 0) held.Remove(device); else held[device] = state;
        byte after = (byte)held.Values.Aggregate(0, (a, b) => a | b);
        for (int bit = 0; bit < buttons.Length; bit++)
            if ((before & 1 << bit) != (after & 1 << bit)) send(buttons[bit].Key, (after & 1 << bit) != 0);
    }
}
