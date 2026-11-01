using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

/// <summary>Read-only Windows Raw Input/HID capture. No HID++ commands, feature writes, or exclusive device opens.</summary>
internal sealed class LogitechHidCapture(IntPtr window, InputMonitor monitor, Action<int, bool>? trigger = null) : IDisposable
{
    [StructLayout(LayoutKind.Sequential)] private struct Device { public IntPtr Handle; public uint Type; }
    [StructLayout(LayoutKind.Explicit, Size = 32)] private struct DeviceInfo
    {
        [FieldOffset(0)] public uint Size;
        [FieldOffset(4)] public uint Type;
        [FieldOffset(8)] public uint Vendor;
        [FieldOffset(12)] public uint Product;
        [FieldOffset(20)] public ushort UsagePage;
        [FieldOffset(22)] public ushort Usage;
    }
    [StructLayout(LayoutKind.Explicit, Size = 64)] private struct Caps
    {
        [FieldOffset(4)] public ushort InputBytes;
        [FieldOffset(6)] public ushort OutputBytes;
        [FieldOffset(8)] public ushort FeatureBytes;
    }
    [StructLayout(LayoutKind.Sequential)] private struct Registration { public ushort Page, Usage; public uint Flags; public IntPtr Window; }
    [StructLayout(LayoutKind.Explicit, Size = 24)] private struct Header
    {
        [FieldOffset(0)] public uint Type;
        [FieldOffset(8)] public IntPtr Device;
    }
    private Registration[] registered = [];
    private sealed record Collection(uint Product, ushort Page, ushort Usage, string Description);
    private readonly Dictionary<IntPtr, Collection> devices = new();
    private readonly LogitechG6Trigger g6 = new((key, down) =>
    {
        monitor.Info($"Captured G6 profile: {(down ? "down" : "up")}"); trigger?.Invoke(key, down);
    });
    private readonly HashSet<IntPtr> knownDevices = new();
    public bool HasDevice(IntPtr device) => knownDevices.Contains(device);
    public void RemoveDevice(IntPtr device) { g6.Remove(device.ToInt64()); devices.Remove(device); knownDevices.Remove(device); }
    public void Refresh()
    {
        Stop();
        uint count = 0;
        if (GetRawInputDeviceList(null, ref count, (uint)Marshal.SizeOf<Device>()) == uint.MaxValue) throw new Win32Exception();
        if (count > 512) throw new IOException("Too many Raw Input devices to inspect safely.");
        var all = new Device[count];
        uint found = count == 0 ? 0 : GetRawInputDeviceList(all, ref count, (uint)Marshal.SizeOf<Device>());
        if (found == uint.MaxValue) throw new Win32Exception();
        foreach (var device in all.Take((int)found)) knownDevices.Add(device.Handle);
        var usages = new HashSet<(ushort Page, ushort Usage)>();
        foreach (var device in all.Take((int)found).Where(d => d.Type == 2))
        {
            uint size = 32; var info = new DeviceInfo { Size = size };
            if (GetInfo(device.Handle, 0x2000000B, ref info, ref size) == uint.MaxValue || info.Vendor != 0x046D || info.UsagePage < 0xFF00) continue;
            uint length = 0; string path = $"HID handle {device.Handle}";
            if (GetName(device.Handle, 0x20000007, null, ref length) != uint.MaxValue && length is > 0 and < 4096)
            {
                var name = new StringBuilder((int)length + 1);
                if (GetName(device.Handle, 0x20000007, name, ref length) != uint.MaxValue) path = name.ToString();
            }
            string description = $"VID 046D PID {info.Product:X4} · usage {info.UsagePage:X4}:{info.Usage:X4} · {path}";
            devices[device.Handle] = new(info.Product, info.UsagePage, info.Usage, description); usages.Add((info.UsagePage, info.Usage));
            monitor.Info("Logitech HID collection: " + description + " · " + DescribeCaps(device.Handle));
        }
        if (usages.Count == 0)
        { monitor.Info("No Logitech vendor HID collections exposed. Standard button/key capture remains available; internal firmware actions may not send a Windows input report."); return; }
        var registrations = usages.Select(u => new Registration { Page = u.Page, Usage = u.Usage, Flags = 0x2100, Window = window }).ToArray();
        if (!RegisterRawInputDevices(registrations, (uint)registrations.Length, (uint)Marshal.SizeOf<Registration>())) throw new Win32Exception();
        registered = registrations;
        monitor.Info("Read-only Logitech HID input active. The captured C547 G6 profile is recognized; other proprietary reports remain undecoded.");
    }
    public void Read(IntPtr input)
    {
        if (devices.Count == 0) return;
        IntPtr currentDevice = IntPtr.Zero;
        try
        {
            uint headerSize = 24;
            if (GetHeader(input, 0x10000005, out var header, ref headerSize, 24) == uint.MaxValue || header.Type != 2 || !devices.TryGetValue(header.Device, out var device)) return;
            currentDevice = header.Device;
            uint size = 0;
            if (GetData(input, 0x10000003, IntPtr.Zero, ref size, 24) == uint.MaxValue || size is < 32 or > 65536)
            { g6.Remove(header.Device.ToInt64()); return; }
            var packet = new byte[size];
            uint read = GetBytes(input, 0x10000003, packet, ref size, 24);
            if (read != uint.MaxValue)
            {
                var data = packet.AsSpan(0, checked((int)read));
                monitor.Hid(device.Description, data);
                HidReports.Visit(data, report => g6.Process(header.Device.ToInt64(), 0x046D, device.Product, device.Page, device.Usage, report));
            }
            else g6.Remove(header.Device.ToInt64());
        }
        catch (Exception e) { if (currentDevice != IntPtr.Zero) g6.Remove(currentDevice.ToInt64()); monitor.Info("HID packet skipped: " + e.Message); }
    }
    private static string DescribeCaps(IntPtr device)
    {
        uint size = 0;
        if (GetPreparsed(device, 0x20000005, IntPtr.Zero, ref size) == uint.MaxValue || size is 0 or > 65536) return "report lengths unavailable";
        IntPtr data = Marshal.AllocHGlobal((int)size);
        try
        {
            if (GetPreparsed(device, 0x20000005, data, ref size) == uint.MaxValue || HidP_GetCaps(data, out var caps) != 0x110000) return "report lengths unavailable";
            return $"report bytes: input={caps.InputBytes}, output={caps.OutputBytes}, feature={caps.FeatureBytes}";
        }
        finally { Marshal.FreeHGlobal(data); }
    }
    public void Stop()
    {
        g6.Clear();
        if (registered.Length > 0)
        {
            var remove = registered.Select(r => new Registration { Page = r.Page, Usage = r.Usage, Flags = 1 }).ToArray();
            if (!RegisterRawInputDevices(remove, (uint)remove.Length, (uint)Marshal.SizeOf<Registration>())) monitor.Info("HID capture registration cleanup failed: " + Marshal.GetLastWin32Error());
        }
        registered = []; devices.Clear(); knownDevices.Clear();
    }
    public void Dispose() => Stop();
    [DllImport("user32.dll", SetLastError = true)] private static extern uint GetRawInputDeviceList([Out] Device[]? devices, ref uint count, uint size);
    [DllImport("user32.dll", EntryPoint = "GetRawInputDeviceInfoW", SetLastError = true)] private static extern uint GetInfo(IntPtr device, uint command, ref DeviceInfo info, ref uint size);
    [DllImport("user32.dll", EntryPoint = "GetRawInputDeviceInfoW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern uint GetName(IntPtr device, uint command, StringBuilder? name, ref uint size);
    [DllImport("user32.dll", EntryPoint = "GetRawInputDeviceInfoW", SetLastError = true)] private static extern uint GetPreparsed(IntPtr device, uint command, IntPtr data, ref uint size);
    [DllImport("user32.dll", SetLastError = true)] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool RegisterRawInputDevices(Registration[] registrations, uint count, uint size);
    [DllImport("user32.dll", EntryPoint = "GetRawInputData", SetLastError = true)] private static extern uint GetHeader(IntPtr input, uint command, out Header data, ref uint size, uint headerSize);
    [DllImport("user32.dll", EntryPoint = "GetRawInputData", SetLastError = true)] private static extern uint GetData(IntPtr input, uint command, IntPtr data, ref uint size, uint headerSize);
    [DllImport("user32.dll", EntryPoint = "GetRawInputData", SetLastError = true)] private static extern uint GetBytes(IntPtr input, uint command, [Out] byte[] data, ref uint size, uint headerSize);
    [DllImport("hid.dll")] private static extern int HidP_GetCaps(IntPtr preparsed, out Caps caps);
}
