namespace HWAutoClick.Core;

public enum BoardUsbMode : ushort { Board, Input, Mouse }

public sealed record BoardUsbName(BoardUsbMode Saved, BoardUsbMode Active)
{
    public static readonly Command Read = new((byte)'Z');
    public static Command Set(BoardUsbMode mode) => new((byte)'N', (ushort)mode);
    public static string Label(BoardUsbMode mode) => mode switch
    {
        BoardUsbMode.Board => "the original board name",
        BoardUsbMode.Input => "HWAC USB Input",
        BoardUsbMode.Mouse => "HWAC USB Mouse",
        _ => throw new ArgumentOutOfRangeException(nameof(mode))
    };

    public static BoardUsbName? Parse(string line, bool supportsMouse = false)
    {
        var response = line.AsSpan().Trim();
        char maximum = supportsMouse ? '2' : '1';
        if (response.Length != 11 || !response.StartsWith("USBNAME|") || response[9] != '|' ||
            response[8] < '0' || response[8] > maximum || response[10] < '0' || response[10] > maximum) return null;
        return new((BoardUsbMode)(response[8] - '0'), (BoardUsbMode)(response[10] - '0'));
    }
}
