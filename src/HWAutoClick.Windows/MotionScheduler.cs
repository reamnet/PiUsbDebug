using System.Diagnostics;
using HWAutoClick.Core;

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
            using var timer = PrecisionTimer.Create();
            if (!timer.HighResolution) log.Write("High-resolution motion timer unavailable; using a standard waitable timer.");
            timer.Arm(TimeSpan.FromMilliseconds(MotionPattern.ReportIntervalMilliseconds), MotionPattern.ReportIntervalMilliseconds);
            log.Write($"Motion scheduler started: target {MotionPattern.ReportIntervalMilliseconds} ms reports, no timer coalescing.");
            WaitHandle[] handles = [stop, timer];
            while (WaitHandle.WaitAny(handles) == 1) engine.Tick(Stopwatch.GetTimestamp());
        }
        catch (Exception e) { engine.Stop(); log.Write($"Motion scheduler stopped: {e.Message}"); }
    }
    public void Dispose() { stop.Set(); thread.Join(); stop.Dispose(); }
}
