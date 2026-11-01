using System.ComponentModel;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace HWAutoClick.Windows;

internal sealed class PrecisionTimer : WaitHandle
{
    public bool HighResolution { get; }
    private PrecisionTimer(SafeWaitHandle handle, bool highResolution) { SafeWaitHandle = handle; HighResolution = highResolution; }
    public static PrecisionTimer Create()
    {
        bool highResolution = true;
        SafeWaitHandle handle = CreateWaitableTimerEx(IntPtr.Zero, null, 2, 0x1F0003);
        if (handle.IsInvalid)
        {
            int error = Marshal.GetLastWin32Error(); handle.Dispose();
            if (error != 87) throw new Win32Exception(error);
            highResolution = false; handle = CreateWaitableTimerEx(IntPtr.Zero, null, 0, 0x1F0003);
        }
        if (handle.IsInvalid) { int error = Marshal.GetLastWin32Error(); handle.Dispose(); throw new Win32Exception(error); }
        return new PrecisionTimer(handle, highResolution);
    }
    public void Arm(TimeSpan dueTime, int periodMs = 0)
    {
        long due = -Math.Max(1, dueTime.Ticks);
        if (!SetWaitableTimerEx(SafeWaitHandle, ref due, periodMs, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0))
            throw new Win32Exception(Marshal.GetLastWin32Error());
    }
    [DllImport("kernel32.dll", EntryPoint = "CreateWaitableTimerExW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeWaitHandle CreateWaitableTimerEx(IntPtr attributes, string? name, uint flags, uint access);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetWaitableTimerEx(SafeWaitHandle timer, ref long dueTime, int period, IntPtr callback, IntPtr state, IntPtr wakeContext, uint tolerableDelay);
}
