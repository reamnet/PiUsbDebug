using System.Diagnostics;
namespace HWAutoClick.Core;

/// <summary>The hook only updates small state and enqueues value-type commands; serial I/O has its own worker.</summary>
public sealed class BindingEngine(ICommandSink sink, IKeyboardSink? keyboard = null, IRepeatDelay? repeatDelay = null) : IDisposable
{
    private readonly IRepeatDelay delay = repeatDelay ?? new SystemRepeatDelay();
    private readonly object gate = new();
    private readonly HashSet<int> downKeys = new();
    private readonly Dictionary<int, CancellationTokenSource> repeats = new();
    private sealed record MacroRun(KeyboardMacro Macro, CancellationTokenSource Stop);
    private readonly Dictionary<int, MacroRun> macros = new();
    private const int PreviewTrigger = -1;
    private long macroStarts, macroSteps, macroFailures;

    public (int Active, long Started, long StepsSent, long Failed) MacroStatus
    {
        get { lock (gate) return (macros.Count, macroStarts, macroSteps, macroFailures); }
    }
    private readonly Dictionary<byte, int> holdOwners = new();
    private readonly Dictionary<int, byte> heldKeys = new();
    private KeyBinding[] bindings = [];
    private bool enabled;
    private bool cursorWiggle;
    private ushort duration = 5;
    private int durationVariation;
    public void Configure(Settings settings)
    {
        settings.Validate();
        lock (gate)
        {
            StopLocked();
            bindings = settings.Current.Bindings.Where(b => b.Enabled).Select(b => b.Copy()).ToArray();
            duration = (ushort)settings.ClickDurationMs;
            durationVariation = settings.ClickDurationVariationMs;
            cursorWiggle = settings.CursorWiggle;
            enabled = settings.Enabled;
        }
    }
    public void Key(int key, bool down, long timestamp = 0, bool trackOnly = false)
    {
        lock (gate)
        {
            if (!down)
            {
                if (!downKeys.Remove(key)) return;
                if (repeats.Remove(key, out var cancel)) cancel.Cancel();
                if (macros.TryGetValue(key, out var macro) && macro.Macro.Playback == MacroPlayback.RepeatWhileHeld)
                {
                    macros.Remove(key);
                    macro.Stop.Cancel();
                }
                if (heldKeys.Remove(key, out byte mask) && holdOwners.TryGetValue(mask, out var count))
                {
                    if (count > 1) holdOwners[mask] = count - 1;
                    else { holdOwners.Remove(mask); sink.TrySend(new((byte)'U', mask, timestamp)); }
                }
                return;
            }
            if (!downKeys.Add(key) || !enabled || trackOnly) return;
            var b = Array.Find(bindings, b => b.Trigger == key);
            if (b is null) return;
            if (timestamp == 0) timestamp = Stopwatch.GetTimestamp();
            if (b.Action == MouseAction.SoftwareF24) { keyboard?.TapF24(); return; }
            if (b.Action == MouseAction.KeyboardMacro)
            {
                if (keyboard is null || macros.ContainsKey(key)) return;
                var run = new MacroRun(b.Macro!, new CancellationTokenSource());
                macros.Add(key, run);
                macroStarts++;
                _ = Task.Run(() => RunMacroAsync(key, run, keyboard));
                return;
            }
            if (b.Action == MouseAction.ReleaseAll) { StopLocked(); enabled = true; return; }
            if (HoldMask(b.Action) is byte held)
            {
                holdOwners.TryGetValue(held, out int owners);
                if (owners > 0 || sink.TrySend(new((byte)'D', held, timestamp))) { holdOwners[held] = owners + 1; heldKeys[key] = held; }
                return;
            }
            byte op = b.Action switch { MouseAction.RightClick or MouseAction.RepeatRight => (byte)'R', MouseAction.MiddleClick => (byte)'M', MouseAction.BoardF24 => (byte)'F', _ => (byte)'C' };
            if (b.Action is MouseAction.RepeatLeft or MouseAction.RepeatRight)
            {
                var cancel = new CancellationTokenSource();
                var pending = CancellationTokenSource.CreateLinkedTokenSource(cancel.Token);
                repeats[key] = cancel;
                if (!sink.TrySend(new(op, SampleClickHold(), timestamp, pending.Token, CursorWiggle: cursorWiggle)))
                { repeats.Remove(key); pending.Cancel(); pending.Dispose(); cancel.Dispose(); return; }
                _ = RepeatAsync(key, op, b.MinIntervalMs, b.MaxIntervalMs, cancel, pending);
            }
            else sink.TrySend(new(op, op == 'F' ? duration : SampleClickHold(), timestamp, CursorWiggle: cursorWiggle && op != 'F'));
        }
    }

    public Task<bool> PreviewMacroAsync(KeyboardMacro macro, CancellationToken cancellation)
    {
        macro.Validate(0);
        KeyboardMacro preview = macro.Copy();
        preview.Playback = MacroPlayback.OncePerPress;
        lock (gate)
        {
            if (keyboard is null || cancellation.IsCancellationRequested || macros.ContainsKey(PreviewTrigger))
                return Task.FromResult(false);
            var run = new MacroRun(preview, CancellationTokenSource.CreateLinkedTokenSource(cancellation));
            macros.Add(PreviewTrigger, run);
            macroStarts++;
            return Task.Run(() => RunMacroAsync(PreviewTrigger, run, keyboard));
        }
    }

    private async Task<bool> RunMacroAsync(int trigger, MacroRun run, IKeyboardSink target)
    {
        var token = run.Stop.Token;
        bool repeat = run.Macro.Playback == MacroPlayback.RepeatWhileHeld;
        try
        {
            do
            {
                for (int index = 0; index < run.Macro.Steps.Count; index++)
                {
                    token.ThrowIfCancellationRequested();
                    var step = run.Macro.Steps[index];
                    if (!target.TapKey(step.Key))
                    {
                        lock (gate) macroFailures++;
                        return false;
                    }
                    lock (gate) macroSteps++;
                    if (step.DelayAfterMs > 0 && (repeat || index + 1 < run.Macro.Steps.Count))
                        await delay.Wait(TimeSpan.FromMilliseconds(step.DelayAfterMs), token).ConfigureAwait(false);
                }
            } while (repeat);
            return true;
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested) { return false; }
        catch (Exception) { lock (gate) macroFailures++; return false; }
        finally
        {
            lock (gate)
            {
                if (macros.TryGetValue(trigger, out var current) && ReferenceEquals(run, current)) macros.Remove(trigger);
            }
            run.Stop.Dispose();
        }
    }
    private async Task RepeatAsync(int key, byte op, double minimumMs, double maximumMs, CancellationTokenSource cancel, CancellationTokenSource pending)
    {
        var token = cancel.Token;
        try
        {
            while (true)
            {
                await delay.Wait(RepeatTiming.Between(minimumMs, maximumMs, minimumMs == maximumMs ? 0.5 : Random.Shared.NextDouble()), token).ConfigureAwait(false);
                lock (gate)
                {
                    if (!enabled || token.IsCancellationRequested || !downKeys.Contains(key)) break;
                    // Only the latest unsent repeat is valid: a slow writer must not replay a burst.
                    pending.Cancel(); pending.Dispose(); pending = CancellationTokenSource.CreateLinkedTokenSource(token);
                    if (!sink.TrySend(new(op, SampleClickHold(), Stopwatch.GetTimestamp(), pending.Token, CursorWiggle: cursorWiggle))) break;
                }
            }
        }
        catch (OperationCanceledException) { }
        finally
        {
            pending.Cancel(); pending.Dispose();
            lock (gate) if (repeats.TryGetValue(key, out var current) && ReferenceEquals(cancel, current)) repeats.Remove(key);
            cancel.Dispose();
        }
    }
    private ushort SampleClickHold() => RepeatTiming.SampleClickHold(duration, durationVariation);

    private static byte? HoldMask(MouseAction action) => action switch
    { MouseAction.HoldLeft => 1, MouseAction.HoldRight => 2, MouseAction.HoldMiddle => 4, _ => null };
    public void Stop() { lock (gate) StopLocked(); }

    // A transport interruption invalidates board output while preserving the applied mappings.
    public void CancelBoardOutput()
    {
        lock (gate) ClearBoardOutput();
    }

    private void StopLocked()
    {
        enabled = false;
        foreach (var macro in macros.Values) macro.Stop.Cancel();
        macros.Clear();
        ClearBoardOutput();
        sink.EmergencyStop();
    }

    private void ClearBoardOutput()
    {
        foreach (var c in repeats.Values) c.Cancel();
        repeats.Clear();
        holdOwners.Clear();
        heldKeys.Clear();
        // Keep key state until key-up so a held trigger cannot restart after recovery.
    }
    public void Dispose() => Stop();
}
