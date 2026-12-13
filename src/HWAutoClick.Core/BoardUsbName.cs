namespace HWAutoClick.Core;

public sealed record BoardUsbName(bool Saved, bool Active)
{
    public const string HwacName = "HWAC USB Input";
    public static readonly Command Read = new((byte)'Z');
    public static Command Set(bool useHwacName) => new((byte)'N', (ushort)(useHwacName ? 1 : 0));
    public static string Label(bool useHwacName) => useHwacName ? HwacName : "Original board name";

    public static BoardUsbName? Parse(string line) => line.Trim() switch
    {
        "USBNAME|0|0" => new(false, false),
        "USBNAME|0|1" => new(false, true),
        "USBNAME|1|0" => new(true, false),
        "USBNAME|1|1" => new(true, true),
        _ => null
    };
}
