using System.IO.Ports;
using HWAutoClick.Core;
using System.Text;
using Microsoft.Win32;
using System.Runtime.InteropServices;
namespace HWAutoClick.Windows;
internal sealed record SerialDevice(string Port, string Name, bool LikelyBoard, string? UsbIdentity = null, string? UsbLocation = null)
{
    public string Display => $"{Port} · {Name}";
}
internal static class SerialDevices
{
    public static SerialDevice[] Enumerate(bool includeUsbLocation = false)
    {
        var ports = SerialPort.GetPortNames().Distinct(StringComparer.OrdinalIgnoreCase).ToDictionary(p => p, p => new SerialDevice(p, "Serial device (select explicitly to probe)", false), StringComparer.OrdinalIgnoreCase);
        using var usb = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Enum\USB");
        if (usb is not null)
        foreach (var deviceName in usb.GetSubKeyNames())
        {
            using var device = usb.OpenSubKey(deviceName);
            if (device is null) continue;
            foreach (var instanceName in device.GetSubKeyNames())
            {
                using var instance = device.OpenSubKey(instanceName);
                using var parameters = instance?.OpenSubKey("Device Parameters");
                var port = parameters?.GetValue("PortName") as string;
                if (port is null || !ports.ContainsKey(port)) continue;
                // Old USB instances remain in the registry after a COM number has been reused.
                if (CM_Locate_DevNodeW(out uint node, $@"USB\{deviceName}\{instanceName}", 0) != 0) continue;
                string name = instance?.GetValue("FriendlyName") as string ?? "USB serial board";
                bool likely = new[] { "VID_1B4F", "VID_2341", "VID_2A03" }.Any(v => deviceName.StartsWith(v, StringComparison.OrdinalIgnoreCase)) ||
                    name.Contains("Pro Micro", StringComparison.OrdinalIgnoreCase) || name.Contains("Arduino", StringComparison.OrdinalIgnoreCase);
                string? product = deviceName.Length >= 17 && deviceName.StartsWith("VID_", StringComparison.OrdinalIgnoreCase) && deviceName[8..].StartsWith("&PID_", StringComparison.OrdinalIgnoreCase)
                    ? deviceName[..17] : null;
                string? location = null;
                if (includeUsbLocation)
                {
                    location = ReadLocation(node);
                    if (location is null && deviceName.Contains("&MI_", StringComparison.OrdinalIgnoreCase) &&
                        CM_Get_Parent(out uint parent, node, 0) == 0) location = ReadLocation(parent);
                }
                ports[port] = new(port, name, likely, product, location);
            }
        }
        return ports.Values.OrderBy(p => p.Port).ToArray();
    }

    private static string? ReadLocation(uint node)
    {
        const uint locationPaths = 0x24; // CM_DRP_LOCATION_PATHS, REG_MULTI_SZ
        byte[] buffer = new byte[4096];
        uint length = (uint)buffer.Length;
        if (CM_Get_DevNode_Registry_PropertyW(node, locationPaths, out uint type, buffer, ref length, 0) != 0 || type != 7)
            return null;
        return BoardProgramming.PhysicalUsbLocation(Encoding.Unicode.GetString(buffer, 0, (int)length));
    }

    [DllImport("cfgmgr32.dll", ExactSpelling = true)]
    private static extern uint CM_Get_Parent(out uint parent, uint node, uint flags);

    [DllImport("cfgmgr32.dll", ExactSpelling = true)]
    private static extern uint CM_Get_DevNode_Registry_PropertyW(uint node, uint property, out uint type,
        [Out] byte[] buffer, ref uint length, uint flags);

    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint CM_Locate_DevNodeW(out uint devNode, string deviceId, uint flags);
}
