using System.Text.Json;
using System.Threading.Channels;
using HWAutoClick.Core;
using HWAutoClick.Windows;

static class MacroTests
{
    public static async Task Run(Action<bool, string> check)
    {
        const int trigger = LogitechG6Trigger.KeyCode;
        var binding = new KeyBinding
        {
            Trigger = trigger,
            Action = MouseAction.KeyboardMacro,
            Macro = new() { Steps = [new() { Key = 0x41, DelayAfterMs = 45 }, new() { Key = KeyboardMacro.NumpadEnter, DelayAfterMs = 75 }] }
        };
        var settings = new Settings { Enabled = true, Profiles = [new() { Bindings = [binding] }] };
        var restored = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(settings, ConfigStore.Options), ConfigStore.Options)!;
        restored.Validate();
        check(restored.Current.Bindings[0].Trigger == trigger &&
              restored.Current.Bindings[0].Macro!.Steps.SequenceEqual(binding.Macro.Steps),
            "Profiles save and restore a HID-triggered macro and its ordered steps");

        var keyboard = new CapturingKeyboard();
        var delay = new StepDelay();
        using var engine = new BindingEngine(new FakeSink(), keyboard, delay);
        engine.Configure(settings);
        binding.Macro.Steps[1].Key = 0x42;
        engine.Key(trigger, true);
        int first = await keyboard.Next();
        var gap = await delay.Next();
        engine.Key(trigger, true);
        engine.Key(trigger, false);
        gap.Ready.TrySetResult();
        int second = await keyboard.Next();
        check(first == 0x41 && second == KeyboardMacro.NumpadEnter && gap.Duration.TotalMilliseconds == 45,
            "One-shot macro honors the delay, survives trigger release, and runs a snapshot of the editor");
        await Idle(engine);
        check(engine.MacroStatus.Started == 1 && engine.MacroStatus.StepsSent == 2 && !keyboard.Pending,
            "Windows trigger auto-repeat cannot duplicate a one-shot macro");

        binding.Macro.Playback = MacroPlayback.RepeatWhileHeld;
        engine.Configure(settings);
        engine.Key(trigger, true);
        int loopFirst = await keyboard.Next();
        (await delay.Next()).Ready.TrySetResult();
        int loopSecond = await keyboard.Next();
        var loopGap = await delay.Next();
        loopGap.Ready.TrySetResult();
        int repeated = await keyboard.Next();
        var releaseGap = await delay.Next();
        engine.Key(trigger, false);
        check(loopFirst == 0x41 && loopSecond == 0x42 && repeated == 0x41 && loopGap.Duration.TotalMilliseconds == 75 &&
              releaseGap.Cancellation.IsCancellationRequested,
            "Held macros repeat in order with their final gap and cancel on trigger release");

        binding.Macro.Playback = MacroPlayback.OncePerPress;
        engine.Configure(settings);
        engine.Key(trigger, true);
        await keyboard.Next();
        var stopGap = await delay.Next();
        engine.Stop();
        check(stopGap.Cancellation.IsCancellationRequested && !keyboard.Pending,
            "Stopping mappings cancels a one-shot sequence in the middle of a delay");
        engine.Key(trigger, false);
        keyboard.Accept = false;
        engine.Configure(settings);
        engine.Key(trigger, true);
        await keyboard.Next();
        await Idle(engine);
        check(engine.MacroStatus.Failed == 1 && !keyboard.Pending, "A failed Windows key tap stops the sequence and increments diagnostics");

        binding.Macro.Playback = MacroPlayback.RepeatWhileHeld;
        bool rejected = false;
        try { binding.Macro.Validate(MouseButtonTriggers.WheelUp); } catch (InvalidDataException) { rejected = true; }
        check(rejected, "Wheel ticks cannot start indefinitely repeating macros");

        keyboard.Accept = true;
        using var previewCancellation = new CancellationTokenSource();
        var preview = engine.PreviewMacroAsync(binding.Macro, previewCancellation.Token);
        int previewFirst = await keyboard.Next();
        (await delay.Next()).Ready.TrySetResult();
        int previewSecond = await keyboard.Next();
        check(previewFirst == 0x41 && previewSecond == 0x42 && await preview && !keyboard.Pending,
            "An explicit preview plays a held macro once without a trigger press");
        using var canceledPreview = new CancellationTokenSource();
        var canceledPlayback = engine.PreviewMacroAsync(binding.Macro, canceledPreview.Token);
        await keyboard.Next();
        var previewDelay = await delay.Next();
        canceledPreview.Cancel();
        check(!await canceledPlayback && previewDelay.Cancellation.IsCancellationRequested && !keyboard.Pending,
            "Cancel preview stops pending taps before the next step");

        var calls = new List<SoftwareKeyboard.Input[]>();
        var native = new SoftwareKeyboard(new Diagnostics(), (count, inputs, _) => { calls.Add(inputs); return count; });
        check(native.TapKey(KeyboardMacro.NumpadEnter) && calls.Single().Select(input => input.Data.Keyboard.Flags).SequenceEqual(new uint[] { 1, 3 }) &&
              calls.Single().All(input => input.Data.Keyboard.Vk == 0x0D && input.Data.Keyboard.Extra == SoftwareKeyboard.InputTag),
            "Numpad Enter uses extended tagged Windows key down and up events");

        var cps = new CpsMeasurement(TimeSpan.FromSeconds(5));
        cps.Click(TimeSpan.Zero);
        cps.Click(TimeSpan.FromMilliseconds(100));
        cps.Click(TimeSpan.FromMilliseconds(250));
        check(cps.Peak == 3 && cps.Recent(TimeSpan.FromMilliseconds(1050)) == 2 && cps.Recent(TimeSpan.FromSeconds(2)) == 0,
            "CPS tracks peak clicks in a sliding one-second window");
        check(!cps.Click(TimeSpan.FromSeconds(5)) && cps.Clicks == 3 && Math.Abs(cps.Average(TimeSpan.FromSeconds(6)) - 0.6) < 0.00001,
            "CPS excludes clicks at the deadline and uses the configured duration for the final average");
    }

    private static async Task Idle(BindingEngine engine)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
        while (engine.MacroStatus.Active != 0) await Task.Delay(5, timeout.Token);
    }

    private sealed class CapturingKeyboard : IKeyboardSink
    {
        private readonly Channel<int> keys = Channel.CreateUnbounded<int>();
        public bool Accept { get; set; } = true;
        public bool Pending => keys.Reader.TryPeek(out _);
        public bool TapF24() => TapKey(0x87);
        public bool TapKey(int key) { keys.Writer.TryWrite(key); return Accept; }
        public async Task<int> Next() => await keys.Reader.ReadAsync().AsTask().WaitAsync(TimeSpan.FromSeconds(2));
    }

    private sealed class StepDelay : IRepeatDelay
    {
        public sealed record Request(TimeSpan Duration, CancellationToken Cancellation, TaskCompletionSource Ready);
        private readonly Channel<Request> requests = Channel.CreateUnbounded<Request>();
        public Task Wait(TimeSpan duration, CancellationToken cancellation)
        {
            var request = new Request(duration, cancellation, new(TaskCreationOptions.RunContinuationsAsynchronously));
            requests.Writer.TryWrite(request);
            return request.Ready.Task.WaitAsync(cancellation);
        }
        public async Task<Request> Next() => await requests.Reader.ReadAsync().AsTask().WaitAsync(TimeSpan.FromSeconds(2));
    }
}
