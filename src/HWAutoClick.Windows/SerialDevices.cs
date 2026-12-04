using System.IO.Ports;
using Microsoft.Win32;
using System.Runtime.InteropServices;
namespace HWAutoClick.Windows;
internal sealed record SerialDevice(string Port, string Name, bool LikelyBoard, string? UsbIdentity = null)
{
    public string Display => $"{Port} · {Name}";
}
internal static class SerialDevices
{
    public static SerialDevice[] Enumerate()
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
                if (CM_Locate_DevNodeW(out _, $@"USB\{deviceName}\{instanceName}", 0) != 0) continue;
                string name = instance?.GetValue("FriendlyName") as string ?? "USB serial board";
                bool likely = new[] { "VID_1B4F", "VID_2341", "VID_2A03" }.Any(v => deviceName.StartsWith(v, StringComparison.OrdinalIgnoreCase)) ||
                    name.Contains("Pro Micro", StringComparison.OrdinalIgnoreCase) || name.Contains("Arduino", StringComparison.OrdinalIgnoreCase);
                string? product = deviceName.Length >= 17 && deviceName.StartsWith("VID_", StringComparison.OrdinalIgnoreCase) && deviceName[8..].StartsWith("&PID_", StringComparison.OrdinalIgnoreCase)
                    ? deviceName[..17] : null;
                ports[port] = new(port, name, likely, product);
            }
        }
        return ports.Values.OrderBy(p => p.Port).ToArray();
    }

    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint CM_Locate_DevNodeW(out uint devNode, string deviceId, uint flags);
}
