using System.Globalization;

namespace HWAutoClick.Core;

public enum BoardLedMode { Basic, Silent, Custom }
public enum BoardLedBehavior { Off, UsbActivity, Connected, Armed, OutputActivity, On, Blink }

public sealed record BoardLedSettings(BoardLedMode Mode, BoardLedBehavior Rx, BoardLedBehavior Tx, int PulseMs)
{
    public const int MinimumPulseMs = 20;
    public const int MaximumPulseMs = 250;

    private bool IsValid => Enum.IsDefined(Mode) && Enum.IsDefined(Rx) && Enum.IsDefined(Tx) &&
        PulseMs is >= MinimumPulseMs and <= MaximumPulseMs;

    public Command ToCommand()
    {
        if (!IsValid) throw new InvalidDataException("Choose valid LED modes and an output pulse from 20–250 ms.");
        return new((byte)'L', (ushort)((PulseMs << 8) | ((int)Tx << 5) | ((int)Rx << 2) | (int)Mode));
    }

    public static bool TryParse(string line, out BoardLedSettings? settings)
    {
        settings = null;
        if (!line.StartsWith("LED|", StringComparison.Ordinal) ||
            !ushort.TryParse(line.AsSpan(4).Trim(), NumberStyles.None, CultureInfo.InvariantCulture, out ushort word)) return false;
        var decoded = new BoardLedSettings((BoardLedMode)(word & 3), (BoardLedBehavior)((word >> 2) & 7),
            (BoardLedBehavior)((word >> 5) & 7), word >> 8);
        if (!decoded.IsValid) return false;
        settings = decoded;
        return true;
    }
}
