using System.ComponentModel;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class RepeatDelay(Diagnostics log) : IRepeatDelay
{
    private int fallbackLogged;
    public async Task Wait(TimeSpan interval, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        try
        {
            using var timer = PrecisionTimer.Create();
            if (!timer.HighResolution) Fallback("using a standard Windows waitable timer");
            var ready = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            var wait = ThreadPool.RegisterWaitForSingleObject(timer, (_, _) => ready.TrySetResult(), null, Timeout.Infinite, true);
            using var cancel = cancellation.Register(() => ready.TrySetCanceled(cancellation));
            try { timer.Arm(interval); await ready.Task.ConfigureAwait(false); }
            finally { wait.Unregister(null); }
        }
        catch (Win32Exception e)
        {
            Fallback($"using the system delay after timer failure: {e.Message}");
            await Task.Delay(interval, cancellation).ConfigureAwait(false);
        }
    }
    private void Fallback(string reason)
    {
        if (Interlocked.Exchange(ref fallbackLogged, 1) == 0) log.Write("Repeat timing: " + reason + ". Requested intervals are not a guarantee of measured input timing.");
    }
}
