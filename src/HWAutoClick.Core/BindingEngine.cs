using System.Diagnostics;
namespace HWAutoClick.Core;

/// <summary>The hook only updates small state and enqueues value-type commands; serial I/O has its own worker.</summary>
public sealed class BindingEngine(ICommandSink sink, IKeyboardSink? keyboard = null) : IDisposable
{
    private readonly object gate = new();
    private readonly HashSet<int> downKeys = new();
    private readonly Dictionary<int, CancellationTokenSource> repeats = new();
    private readonly Dictionary<byte, int> holdOwners = new();
    private readonly Dictionary<int, byte> heldKeys = new();
    private KeyBinding[] bindings = [];
    private bool enabled;
    private ushort duration = 5;
    public void Configure(Settings settings)
    {
        settings.Validate();
        lock (gate)
        {
            StopLocked();
            bindings = settings.Current.Bindings.Where(b => b.Enabled).Select(b => b.Copy()).ToArray();
            duration = (ushort)settings.ClickDurationMs;
            enabled = settings.Enabled;
        }
    }
    public void Key(int key, bool down, long timestamp = 0)
    {
        lock (gate)
        {
            if (!down)
            {
                if (!downKeys.Remove(key)) return;
                if (repeats.Remove(key, out var cancel)) cancel.Cancel();
                if (heldKeys.Remove(key, out byte mask) && holdOwners.TryGetValue(mask, out var count))
                {
                    if (count > 1) holdOwners[mask] = count - 1;
                    else { holdOwners.Remove(mask); sink.TrySend(new((byte)'U', mask, timestamp)); }
                }
                return;
            }
            if (!downKeys.Add(key) || !enabled) return;
            var b = Array.Find(bindings, b => b.Trigger == key);
            if (b is null) return;
            if (timestamp == 0) timestamp = Stopwatch.GetTimestamp();
            if (b.Action == MouseAction.SoftwareF24) { keyboard?.TapF24(); return; }
            if (b.Action == MouseAction.ReleaseAll) { StopLocked(); enabled = true; return; }
            if (HoldMask(b.Action) is byte held)
            {
                holdOwners.TryGetValue(held, out int owners);
                if (owners > 0 || sink.TrySend(new((byte)'D', held, timestamp))) { holdOwners[held] = owners + 1; heldKeys[key] = held; }
                return;
            }
            byte op = b.Action switch { MouseAction.RightClick or MouseAction.RepeatRight => (byte)'R', MouseAction.MiddleClick => (byte)'M', MouseAction.BoardF24 => (byte)'F', _ => (byte)'C' };
            if (!sink.TrySend(new(op, duration, timestamp))) return;
            if (b.Action is MouseAction.RepeatLeft or MouseAction.RepeatRight)
            {
                var cancel = new CancellationTokenSource();
                repeats[key] = cancel;
                _ = RepeatAsync(key, op, b.Cps, cancel);
            }
        }
    }
    private async Task RepeatAsync(int key, byte op, int cps, CancellationTokenSource cancel)
    {
        var token = cancel.Token;
        try
        {
            using var timer = new PeriodicTimer(TimeSpan.FromSeconds(1.0 / cps));
            while (await timer.WaitForNextTickAsync(token).ConfigureAwait(false))
            {
                lock (gate)
                {
                    if (!enabled || token.IsCancellationRequested || !downKeys.Contains(key) || !sink.TrySend(new(op, duration))) break;
                }
            }
        }
        catch (OperationCanceledException) { }
        finally
        {
            lock (gate) if (repeats.TryGetValue(key, out var current) && ReferenceEquals(cancel, current)) repeats.Remove(key);
            cancel.Dispose();
        }
    }
    private static byte? HoldMask(MouseAction action) => action switch
    { MouseAction.HoldLeft => 1, MouseAction.HoldRight => 2, MouseAction.HoldMiddle => 4, _ => null };
    public void Stop() { lock (gate) StopLocked(); }
    private void StopLocked()
    {
        enabled = false;
        foreach (var c in repeats.Values) c.Cancel();
        repeats.Clear(); holdOwners.Clear(); heldKeys.Clear();
        sink.EmergencyStop();
        // Keep key state until key-up so enabling while held cannot emit a new click.
    }
    public void Dispose() => Stop();
}
