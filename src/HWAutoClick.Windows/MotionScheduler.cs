using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using HWAutoClick.Core;
using Microsoft.Win32.SafeHandles;

namespace HWAutoClick.Windows;

/// <summary>One serialized motion worker, paced independently of the UI and ThreadPool timer resolution.</summary>
internal sealed class MotionScheduler : IDisposable
{
    private readonly ManualResetEvent stop = new(false);
    private readonly Thread thread;
    public MotionScheduler(PullDownEngine engine, Diagnostics log)
    {
        thread = new Thread(() => Run(engine, log)) { IsBackground = true, Name = "HWAutoClick motion" };
        thread.Start();
    }
    private void Run(PullDownEngine engine, Diagnostics log)
    {
        try
        {
            SafeWaitHandle handle = CreateWaitableTimerEx(IntPtr.Zero, null, 2, 0x1F0003); // HIGH_RESOLUTION (Win10 1803+).
            if (handle.IsInvalid)
            {
                int error = Marshal.GetLastWin32Error(); handle.Dispose();
                if (error != 87) throw new Win32Exception(error);
                handle = CreateWaitableTimerEx(IntPtr.Zero, null, 0, 0x1F0003);
                log.Write("High-resolution motion timer unavailable; using a standard waitable timer.");
            }
            if (handle.IsInvalid) { int error = Marshal.GetLastWin32Error(); handle.Dispose(); throw new Win32Exception(error); }
            using var timer = new TimerHandle(handle);
            long due = -TimeSpan.FromMilliseconds(MotionPattern.ReportIntervalMilliseconds).Ticks;
            if (!SetWaitableTimerEx(handle, ref due, MotionPattern.ReportIntervalMilliseconds, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0))
                throw new Win32Exception(Marshal.GetLastWin32Error());
            log.Write($"Motion scheduler started: target {MotionPattern.ReportIntervalMilliseconds} ms reports, no timer coalescing.");
            WaitHandle[] handles = [stop, timer];
            while (WaitHandle.WaitAny(handles) == 1) engine.Tick(Stopwatch.GetTimestamp());
        }
        catch (Exception e) { engine.Stop(); log.Write($"Motion scheduler stopped: {e.Message}"); }
    }
    public void Dispose() { stop.Set(); thread.Join(); stop.Dispose(); }
    private sealed class TimerHandle : WaitHandle
    {
        public TimerHandle(SafeWaitHandle handle) { SafeWaitHandle = handle; }
    }
    [DllImport("kernel32.dll", EntryPoint = "CreateWaitableTimerExW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeWaitHandle CreateWaitableTimerEx(IntPtr attributes, string? name, uint flags, uint access);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetWaitableTimerEx(SafeWaitHandle timer, ref long dueTime, int period, IntPtr callback, IntPtr state, IntPtr wakeContext, uint tolerableDelay);
}
