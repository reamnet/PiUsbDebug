using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace HWAutoClick.Windows;

[StructLayout(LayoutKind.Explicit, Size = 64)]
internal struct HidCapabilities
{
    [FieldOffset(0)] public ushort Usage;
    [FieldOffset(2)] public ushort UsagePage;
    [FieldOffset(4)] public ushort InputBytes;
    [FieldOffset(6)] public ushort OutputBytes;
    [FieldOffset(8)] public ushort FeatureBytes;
    [FieldOffset(46)] public ushort InputButtonCaps;

    public readonly string ReportLengths => $"report bytes: input={InputBytes}, output={OutputBytes}, feature={FeatureBytes}";
    internal const int Success = 0x110000;
    public static bool TryRead(IntPtr data, out HidCapabilities caps) => HidP_GetCaps(data, out caps) == Success;
    [DllImport("hid.dll")] private static extern int HidP_GetCaps(IntPtr preparsed, out HidCapabilities caps);
}

internal record MouseHidInfo(string Path, ushort Vendor, ushort Product, ushort Version, HidCapabilities Caps, string ReportIds)
{
    public string Summary => $"VID {Vendor:X4} PID {Product:X4} · usage {Caps.UsagePage:X4}:{Caps.Usage:X4}";
    public string Details => string.Join(Environment.NewLine, Summary, $"HID path: {Path}", $"Device version: {Version:X4}",
        $"Declared primary button report IDs: {ReportIds}", Caps.ReportLengths);

    [StructLayout(LayoutKind.Sequential)]
    internal struct Attributes { public uint Size; public ushort Vendor, Product, Version; }

    [StructLayout(LayoutKind.Explicit, Size = 72)]
    internal struct ButtonCaps
    {
        [FieldOffset(0)] public ushort Page;
        [FieldOffset(2)] public byte ReportId;
        [FieldOffset(12)] public byte IsRange;
        [FieldOffset(56)] public ushort Usage;
        [FieldOffset(58)] public ushort UsageMax;
    }

    // RAWMOUSE gives decoded edges. Only the collection's declared report IDs are available.
    internal static string ButtonReports(IEnumerable<ButtonCaps> buttons, bool swapped)
    {
        int usage = swapped ? 2 : 1;
        var ids = buttons.Where(b => b.Page == 9 && (b.IsRange == 0 ? b.Usage == usage : b.Usage <= usage && usage <= b.UsageMax))
            .Select(b => b.ReportId).Distinct().Order().Select(id => id == 0 ? "00 (unnumbered)" : $"{id:X2}");
        string result = string.Join(", ", ids);
        return result.Length == 0 ? "unavailable" : result;
    }

    public static MouseHidInfo? Read(string path, bool swapped)
    {
        if (!path.StartsWith(@"\\?\HID#", StringComparison.OrdinalIgnoreCase)) return null;
        // Zero desired access queries metadata even for system-owned mouse collections.
        using var file = CreateFileW(path, 0, FileShare.ReadWrite, IntPtr.Zero, FileMode.Open, 0, IntPtr.Zero);
        var attrs = new Attributes { Size = (uint)Marshal.SizeOf<Attributes>() };
        if (file.IsInvalid || !HidD_GetAttributes(file, ref attrs) || !HidD_GetPreparsedData(file, out var data)) return null;
        try
        {
            if (!HidCapabilities.TryRead(data, out var caps)) return null;
            string reports = "unavailable";
            ushort count = caps.InputButtonCaps;
            if (count is > 0 and <= 1024)
            {
                var buttons = new ButtonCaps[count];
                if (HidP_GetButtonCaps(0, buttons, ref count, data) == HidCapabilities.Success)
                    reports = ButtonReports(buttons.Take(count), swapped);
            }
            return new(path, attrs.Vendor, attrs.Product, attrs.Version, caps, reports);
        }
        finally { HidD_FreePreparsedData(data); }
    }

    [DllImport("kernel32.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    private static extern SafeFileHandle CreateFileW(string name, uint access, FileShare share, IntPtr security, FileMode mode, uint flags, IntPtr template);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)] private static extern bool HidD_GetAttributes(SafeFileHandle file, ref Attributes attributes);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)] private static extern bool HidD_GetPreparsedData(SafeFileHandle file, out IntPtr data);
    [DllImport("hid.dll")] [return: MarshalAs(UnmanagedType.U1)] private static extern bool HidD_FreePreparsedData(IntPtr data);
    [DllImport("hid.dll")] private static extern int HidP_GetButtonCaps(int type, [Out] ButtonCaps[] buttons, ref ushort count, IntPtr data);
}
