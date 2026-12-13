using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using HWAutoClick.Core;
namespace HWAutoClick.Windows;

/// <summary>Dedicated hook-thread Raw Input receiver. No blocking, filtering, or cursor-position polling.</summary>
internal sealed class RawMouseInput : IDisposable
{
    internal const uint InputMessage = 0x00FF, DeviceChangeMessage = 0x00FE, PulseMessage = 0x804D;
    [StructLayout(LayoutKind.Sequential)] private struct Registration { public ushort Page, Usage; public uint Flags; public IntPtr Window; }
    [StructLayout(LayoutKind.Explicit, Size = 48)] private struct RawPacket
    {
        [FieldOffset(0)] public uint Type;
        [FieldOffset(8)] public IntPtr Device;
        [FieldOffset(28)] public ushort Buttons;
        [FieldOffset(30)] public short ButtonData;
    }
    private sealed class State(string path) { public readonly string Path = path; public byte Buttons; }
    private readonly Dictionary<IntPtr, State> mice = new();
    private readonly PullDownEngine engine;
    private readonly Func<string, bool> isBoard;
    private readonly Diagnostics log;
    private readonly MouseButtonTriggers triggers;
    private readonly InputMonitor monitor;
    private readonly LogitechHidCapture hidCapture;
    private readonly Func<bool> needsHidTrigger;
    private int captureVersion = -1;
    private readonly IntPtr window;
    private readonly Timer pulse;
    public RawMouseInput(PullDownEngine engine, Func<string, bool> isBoard, Diagnostics log, uint threadId,
        Action<int, bool> trigger, Action<int, bool> hidTrigger, InputMonitor monitor, Func<bool> needsHidTrigger)
    {
        this.engine = engine; this.isBoard = isBoard; this.log = log;
        triggers = new(trigger); this.monitor = monitor;
        this.needsHidTrigger = needsHidTrigger;
        window = CreateWindowEx(0, "STATIC", "HWAutoClick Raw Input", 0, 0, 0, 0, 0, (IntPtr)(-3), IntPtr.Zero, IntPtr.Zero, IntPtr.Zero);
        if (window == IntPtr.Zero) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        var registration = new Registration { Page = 1, Usage = 2, Flags = 0x2100, Window = window }; // INPUTSINK + DEVNOTIFY; never NOLEGACY.
        if (!RegisterRawInputDevices([registration], 1, (uint)Marshal.SizeOf<Registration>()))
        {
            DestroyWindow(window); throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
        hidCapture = new(window, monitor, hidTrigger);
        engine.PumpAlive(Stopwatch.GetTimestamp());
        pulse = new Timer(_ => PostThreadMessage(threadId, PulseMessage, UIntPtr.Zero, IntPtr.Zero), null, 100, 100);
    }
    public bool Process(uint message, IntPtr hwnd, UIntPtr wparam, IntPtr lparam, int eventTime)
    {
        if (message == PulseMessage)
        {
            engine.PumpAlive(Stopwatch.GetTimestamp());
            if (!monitor.IsCapturing && !needsHidTrigger()) { hidCapture.Stop(); captureVersion = -1; }
            else if (captureVersion != monitor.Version)
            {
                captureVersion = monitor.Version;
                try { hidCapture.Refresh(); } catch (Exception e) { monitor.Info("Logitech HID discovery failed: " + e.Message); }
            }
            return true;
        }
        // Registering a collection can announce existing devices: do not rediscover those in a loop.
        if (message == DeviceChangeMessage && (wparam.ToUInt64() == 2 || !hidCapture.HasDevice(lparam))) captureVersion = -1;
        if (message == DeviceChangeMessage && wparam.ToUInt64() == 2)
        { mice.Remove(lparam); hidCapture.RemoveDevice(lparam); triggers.Remove(lparam.ToInt64()); engine.Remove(lparam.ToInt64()); return true; }
        if (message != InputMessage) return false;
        try
        {
            uint size = 48;
            uint read = GetRawInputData(lparam, 0x10000003, out var packet, ref size, 24);
            if (read == uint.MaxValue || packet.Type == 2) { hidCapture.Read(lparam); return true; }
            if (packet.Type != 0 || packet.Device == IntPtr.Zero) return true;
            if (!mice.TryGetValue(packet.Device, out var state))
            {
                uint length = 0;
                if (GetRawInputDeviceInfo(packet.Device, 0x20000007, null, ref length) == uint.MaxValue || length == 0) return true;
                var name = new StringBuilder((int)length + 1);
                if (GetRawInputDeviceInfo(packet.Device, 0x20000007, name, ref length) == uint.MaxValue) return true;
                state = new(name.ToString()); mice[packet.Device] = state;
            }
            // Raw Input omits SendInput events, but real HID output from the Pro Micro must be excluded by USB identity.
            bool board = isBoard(state.Path) || state.Path.Contains("VID_1B4F&PID_9206", StringComparison.OrdinalIgnoreCase) ||
                state.Path.Contains("VID_2341&PID_8036", StringComparison.OrdinalIgnoreCase) || state.Path.Contains("VID_2A03&PID_8036", StringComparison.OrdinalIgnoreCase);
            ushort flags = packet.Buttons;
            monitor.Mouse(state.Path, flags, board, packet.ButtonData, eventTime);
            if (board) { triggers.Remove(packet.Device.ToInt64()); engine.Remove(packet.Device.ToInt64()); return true; }
            triggers.Process(packet.Device.ToInt64(), flags, packet.ButtonData);
            if ((flags & 0x0F) == 0) return true; // Movement alone must not rearm a chord after toggle/Apply/stop.
            if ((flags & 1) != 0) state.Buttons |= 1;
            if ((flags & 2) != 0) state.Buttons &= 0xFE;
            if ((flags & 4) != 0) state.Buttons |= 2;
            if ((flags & 8) != 0) state.Buttons &= 0xFD;
            engine.Buttons(packet.Device.ToInt64(), state.Buttons, Stopwatch.GetTimestamp());
        }
        catch (Exception e) { engine.Stop(); log.Write($"Physical mouse input failed; pull-down stopped: {e.Message}"); }
        finally { DefWindowProc(hwnd, message, wparam, lparam); }
        return true;
    }
    public void Dispose()
    {
        pulse.Dispose(); engine.Stop(); hidCapture.Dispose();
        foreach (var device in mice.Keys) triggers.Remove(device.ToInt64());
        RegisterRawInputDevices([new Registration { Page = 1, Usage = 2, Flags = 1 }], 1, (uint)Marshal.SizeOf<Registration>());
        DestroyWindow(window);
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern IntPtr CreateWindowEx(uint exStyle, string name, string title, uint style, int x, int y, int width, int height, IntPtr parent, IntPtr menu, IntPtr instance, IntPtr param);
    [DllImport("user32.dll")] private static extern bool DestroyWindow(IntPtr window);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool RegisterRawInputDevices(Registration[] devices, uint count, uint size);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint GetRawInputData(IntPtr input, uint command, out RawPacket data, ref uint size, uint headerSize);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "GetRawInputDeviceInfoW")] private static extern uint GetRawInputDeviceInfo(IntPtr device, uint command, StringBuilder? data, ref uint size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr DefWindowProc(IntPtr hwnd, uint message, UIntPtr wparam, IntPtr lparam);
    [DllImport("user32.dll")] private static extern bool PostThreadMessage(uint thread, uint message, UIntPtr wparam, IntPtr lparam);
}
