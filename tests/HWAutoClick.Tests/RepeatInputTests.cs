using System.Collections.Concurrent;
using System.Text.Json;
using HWAutoClick.Core;
using HWAutoClick.Windows;

static class RepeatInputTests
{
    public static async Task Run(Action<bool, string> check)
    {
        void Invalid(Settings settings, string name)
        {
            bool rejected = false; try { settings.Validate(); } catch (InvalidDataException) { rejected = true; }
            check(rejected, name);
        }
        Settings Config(params KeyBinding[] bindings) => new() { Enabled = true, Profiles = [new() { Bindings = bindings.ToList() }] };
        check(RepeatTiming.Interval(10, 3, 0).TotalMilliseconds == 97 && RepeatTiming.Interval(10, 3, 1).TotalMilliseconds == 103 && RepeatTiming.Interval(10, 3, 0.5).TotalMilliseconds == 100, "10 CPS ±3 ms requests 97–103 ms start intervals");
        check(RepeatTiming.Between(80, 120, 0).TotalMilliseconds == 80 && RepeatTiming.Between(80, 120, 1).TotalMilliseconds == 120 && RepeatTiming.Between(80, 120, 0.5).TotalMilliseconds == 100, "Explicit minimum/maximum delays define the requested 80–120 ms range");
        Invalid(Config(new KeyBinding { Action = MouseAction.RepeatLeft, MinIntervalMs = 120, MaxIntervalMs = 80 }), "Reject reversed repeat delay bounds");
        Invalid(Config(new KeyBinding { Action = MouseAction.RepeatLeft, MinIntervalMs = double.NaN }), "Reject nonfinite repeat delays");
        Invalid(Config(new KeyBinding { Action = MouseAction.RepeatLeft, MinIntervalMs = 5, MaxIntervalMs = 120 }), "Minimum delay must fit click duration and release gap");
        check(new KeyBinding { Cps = 20 }.MinIntervalMs == 50 && new KeyBinding { Cps = 20 }.MaxIntervalMs == 50, "Legacy CPS-only bindings keep their original interval");
        var fixedRepeat = new KeyBinding { Action = MouseAction.RepeatLeft, Cps = 10 };
        check(fixedRepeat.TryAddRepeatVariance(5) && fixedRepeat.MinIntervalMs == 90 && fixedRepeat.MaxIntervalMs == 110 &&
            !fixedRepeat.TryAddRepeatVariance(5), "The variation button adds a 10% range and preserves an existing range");
        var minimumRepeat = new KeyBinding { Action = MouseAction.RepeatRight, MinIntervalMs = 20, MaxIntervalMs = 20 };
        check(!minimumRepeat.TryAddRepeatVariance(20) && minimumRepeat.TryAddRepeatVariance(19) &&
            minimumRepeat.MinIntervalMs == 20 && minimumRepeat.MaxIntervalMs == 22, "The variation preset respects the release gap");
        var maximumRepeat = new KeyBinding { Action = MouseAction.RepeatLeft, MinIntervalMs = 10000, MaxIntervalMs = 10000 };
        check(maximumRepeat.TryAddRepeatVariance(5) && maximumRepeat.MinIntervalMs == 9000 && maximumRepeat.MaxIntervalMs == 10000,
            "The variation preset respects the maximum delay");
        var random = new Random(42);
        var intervals = Enumerable.Range(0, 128).Select(_ => RepeatTiming.Interval(20, 4, random.NextDouble()).TotalMilliseconds).ToArray();
        check(intervals.All(ms => ms >= 46 && ms <= 54) && intervals.Distinct().Count() > 1, "Repeat intervals vary independently within configured bounds");
        check(Enumerable.Range(0, 10).All(i => RepeatTiming.Interval(10, 0, i / 10.0).TotalMilliseconds == 100), "Zero jitter preserves fixed-rate repeat timing");
        Invalid(Config(new KeyBinding { Action = MouseAction.RepeatLeft, Cps = 100, JitterMs = 5 }), "Reject repeat jitter whose shortest interval cannot fit the board press and release gap");
        var holdTiming = Config(new KeyBinding { Action = MouseAction.RepeatLeft, MinIntervalMs = 61, MaxIntervalMs = 80 });
        holdTiming.ClickDurationMs = 50;
        holdTiming.ClickDurationVariationMs = 10;
        var repeatHold = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(holdTiming, ConfigStore.Options), ConfigStore.Options)!;
        repeatHold.Validate();
        check(repeatHold.ClickDurationVariationMs == 10 && JsonSerializer.Deserialize<Settings>("{}", ConfigStore.Options)!.ClickDurationVariationMs == 0,
            "Hold variation survives a settings round trip and defaults to zero for existing settings");
        holdTiming.ClickDurationVariationMs = 11;
        Invalid(holdTiming, "The shortest repeat interval must accommodate the longest possible hold plus a release gap");
        holdTiming.ClickDurationVariationMs = 50;
        Invalid(holdTiming, "Hold variation cannot allow a zero-length press");
        check(!RepeatTiming.IsValidClickHold(999, 2) && RepeatTiming.SampleClickHold(5, 0) == 5,
            "Hold settings reject durations over the board limit and preserve fixed timing with zero variation");
        var holds = Enumerable.Range(0, 128).Select(_ => RepeatTiming.SampleClickHold(50, 10)).ToArray();
        check(holds.All(ms => ms is >= 40 and <= 60) && holds.Distinct().Count() > 1, "Mouse hold sampling varies within the configured bounds");
        Invalid(Config(new KeyBinding { JitterMs = -1 }), "Reject negative repeat jitter");
        Invalid(Config(new KeyBinding { JitterMs = 101 }), "Bound repeat jitter to 100 ms");
        var saved = Config(new KeyBinding { Trigger = 5, Action = MouseAction.RepeatLeft, Cps = 10, JitterMs = 3 }, new KeyBinding { Trigger = 6, Action = MouseAction.RepeatRight, Cps = 12, JitterMs = 4 });
        var restored = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(saved, ConfigStore.Options), ConfigStore.Options)!; restored.Validate();
        check(restored.Current.Bindings.Select(b => b.JitterMs).SequenceEqual(new[] { 3, 4 }) && restored.Current.Bindings.Select(b => b.Trigger).SequenceEqual(new[] { 5, 6 }), "Native side-button triggers and per-binding jitter survive JSON export/import");
        check(JsonSerializer.Deserialize<KeyBinding>("{}", ConfigStore.Options)!.JitterMs == 0, "Old bindings default to zero jitter");
        Invalid(Config(new KeyBinding { Trigger = 7 }), "Unsupported trigger codes remain invalid");
        check(new[] { 0x03, 0x20, 0x41, 0xA3, 0xB3, 0xBA }.All(Settings.IsKeyboardTrigger) && !Settings.IsKeyboardTrigger(0x7B),
            "Keyboard recording allows letters, modifiers, media keys and Ctrl+Break while reserving F12");

        var events = new List<(int Key, bool Down)>();
        var raw = new MouseButtonTriggers((key, down) => events.Add((key, down)));
        raw.Process(1, 0x40); raw.Process(1, 0x40); raw.Process(1, 0x80);
        check(events.SequenceEqual(new[] { (5, true), (5, false) }), "Raw X1 delivers one down/up pair without duplicate presses");
        events.Clear(); raw.Process(1, 0x100); raw.Process(1, 0x200);
        check(events.SequenceEqual(new[] { (6, true), (6, false) }), "Raw X2 is independently routable");
        events.Clear(); raw.Process(1, 0xC0);
        check(events.SequenceEqual(new[] { (5, true), (5, false) }), "A combined X1 down/up packet retains both edges");
        events.Clear(); raw.Process(1, 0x40); raw.Process(2, 0x40); raw.Process(1, 0x80);
        check(events.SequenceEqual(new[] { (5, true) }), "Releasing one physical mouse cannot release another mouse's held trigger");
        raw.Remove(2);
        check(events.SequenceEqual(new[] { (5, true), (5, false) }), "Removing the final owner releases a held native trigger");
        events.Clear(); raw.Process(1, 0x3F);
        check(events.SequenceEqual(new[] { (1, true), (1, false), (2, true), (2, false), (4, true), (4, false) }),
            "Primary mouse buttons have distinct down/up edges");
        events.Clear(); raw.Process(1, 0x01); raw.Process(2, 0x01); raw.Process(1, 0x02); raw.Remove(2);
        check(events.SequenceEqual(new[] { (1, true), (1, false) }), "Primary buttons retain multi-mouse ownership through device removal");
        events.Clear();
        raw.Process(1, MouseButtonTriggers.VerticalWheel, 60);
        raw.Process(2, MouseButtonTriggers.VerticalWheel, 60);
        check(events.Count == 0, "Partial wheel steps accumulate separately for each mouse");
        raw.Process(1, MouseButtonTriggers.VerticalWheel, 60);
        raw.Process(1, MouseButtonTriggers.VerticalWheel, -120);
        raw.Process(1, MouseButtonTriggers.HorizontalWheel, 120);
        raw.Process(1, MouseButtonTriggers.HorizontalWheel, -120);
        check(events.SequenceEqual(new[] { (MouseButtonTriggers.WheelUp, true), (MouseButtonTriggers.WheelUp, false),
            (MouseButtonTriggers.WheelDown, true), (MouseButtonTriggers.WheelDown, false),
            (MouseButtonTriggers.WheelRight, true), (MouseButtonTriggers.WheelRight, false),
            (MouseButtonTriggers.WheelLeft, true), (MouseButtonTriggers.WheelLeft, false) }), "Wheel and tilt produce independent single-press triggers");
        Invalid(Config(new KeyBinding { Trigger = MouseButtonTriggers.WheelUp, Action = MouseAction.RepeatLeft }),
            "A wheel direction cannot use a held-repeat action");
        Invalid(Config(new KeyBinding { Trigger = MouseButtonTriggers.WheelDown, Action = MouseAction.HoldLeft }),
            "A wheel direction cannot use a hold action");

        var recorder = new TriggerRecorder();
        var captured = new List<int>();
        int eventTime = int.MaxValue;
        var captureMouse = new MouseButtonTriggers((key, down) =>
        {
            if (recorder.TryRecord(down, isHid: false, eventTime, out _)) captured.Add(key);
        });
        recorder.Start(1, hidOnly: false, armedAt: int.MaxValue);
        captureMouse.Process(1, 0x03);
        check(captured.Count == 0 && recorder.IsActive, "The click that arms recording cannot be captured from a queued Raw Input event");
        eventTime = int.MinValue;
        captureMouse.Process(1, 0x03);
        check(captured.SequenceEqual(new[] { 1 }), "A fresh raw left press is captured across the Windows timestamp rollover");

        var sink = new FakeSink(); var clock = new ControlledDelay();
        using var engine = new BindingEngine(sink, repeatDelay: clock);
        var mouseConfig = Config(new KeyBinding { Trigger = 1 }, new KeyBinding { Trigger = MouseButtonTriggers.WheelUp, Action = MouseAction.RightClick });
        engine.Configure(JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(mouseConfig, ConfigStore.Options), ConfigStore.Options)!);
        sink.Clear();
        var boundMouse = new MouseButtonTriggers((key, down) => engine.Key(key, down));
        boundMouse.Process(1, 0x03);
        boundMouse.Process(1, MouseButtonTriggers.VerticalWheel, 240);
        check(sink.Commands.Select(command => command.Op).SequenceEqual(new byte[] { (byte)'C', (byte)'R', (byte)'R' }),
            "Saved left-button and wheel bindings execute one action per press or detent");
        repeatHold.Current.Bindings[0].Trigger = 0x87;
        repeatHold.Current.Bindings[0].MinIntervalMs = 97;
        repeatHold.Current.Bindings[0].MaxIntervalMs = 103;
        engine.Configure(repeatHold);
        sink.Clear(); engine.Key(0x87, true); engine.Key(0x87, true);
        var first = await clock.Next();
        check(sink.Commands.Count == 1 && first.Interval.TotalMilliseconds is >= 97 and <= 103, "Held F24 starts one immediate click and one randomized wait, ignoring key autorepeat");
        first.Ready.TrySetResult(); var second = await clock.Next();
        check(sink.Commands.Count == 2 && second.Interval.TotalMilliseconds is >= 97 and <= 103, "Repeat click requests a fresh randomized interval after each click");
        check(sink.Commands.All(command => command.Value is >= 40 and <= 60),
            "The first and subsequent repeat commands send a sampled button hold to the board");
        check(sink.Commands[0].Cancellation.IsCancellationRequested && !sink.Commands[1].Cancellation.IsCancellationRequested, "Slow serial output retains only the latest unsent repeat request");
        engine.Key(0x87, false); int atRelease = sink.Commands.Count;
        check(second.Cancellation.IsCancellationRequested, "Release immediately cancels the outstanding repeat wait");
        check(sink.Commands.All(c => c.Cancellation.IsCancellationRequested), "Release invalidates every queued repeat request before serial transmission");
        second.Ready.TrySetResult(); await Task.Delay(15);
        check(sink.Commands.Count == atRelease, "A delayed completion after release cannot emit a stale repeat click");
        engine.Key(0x87, true); var third = await clock.Next(); engine.Stop();
        check(third.Cancellation.IsCancellationRequested, "Emergency stop cancels jittered repeat timing");
        third.Ready.TrySetResult(); await Task.Delay(15);
        int stopped = sink.Commands.Count; engine.Key(0x87, true);
        check(sink.Commands.Count == stopped, "Disabled repeat requires a release and fresh press before restarting");
        engine.Key(0x87, false);

        engine.Configure(saved); sink.Clear();
        var native = new MouseButtonTriggers((key, down) => engine.Key(key, down));
        native.Process(10, 0x40); var nativeWait = await clock.Next(); native.Remove(10);
        check(sink.Commands.Count == 1 && sink.Commands[0].Op == 'C' && nativeWait.Cancellation.IsCancellationRequested, "Native X1 starts board repeat and physical-device removal cancels it");
        nativeWait.Ready.TrySetResult();

        var monitor = new InputMonitor();
        monitor.Mouse("Logitech receiver", 0x40, false);
        check(monitor.Snapshot().Length == 0, "Input capture is off until explicitly opened");
        monitor.Start(); monitor.Mouse("Logitech receiver", 0x40, false); monitor.Key(0x87, true, true, false); monitor.Key(0x87, false, true, false);
        check(monitor.Snapshot().Contains("X1 / Back down") && monitor.Snapshot().Contains("F24 down") && monitor.Snapshot().Contains("F24 up"), "Input monitor distinguishes raw side buttons and remapped key down/up");
        monitor.Clear(); monitor.Key(0x41, true, false, false);
        check(monitor.Snapshot().Length == 0, "Input monitor does not capture normal typed letters");
        monitor.ShowAllKeys = true;
        monitor.Key(0x41, true, false, false); monitor.Key(0x41, false, false, false);
        monitor.Mouse("mouse", MouseButtonTriggers.HorizontalWheel, false, 120);
        check(monitor.Snapshot().Contains("A down") && monitor.Snapshot().Contains("A up") && monitor.Snapshot().Contains("Wheel right"),
            "The monitor can show all detected keys and wheel movement on request");
        monitor.Mouse("Pro Micro", 1, true);
        check(monitor.Snapshot().Contains("board output"), "Input monitor labels generated board mouse events separately");
        for (int i = 0; i < 250; i++) monitor.Mouse("mouse", 0x100, false);
        check(monitor.Snapshot().Split(Environment.NewLine).Length == 200, "Input monitor keeps only a bounded in-memory history");
        monitor.Pause(); string paused = monitor.Snapshot(); monitor.Mouse("mouse", 1, false);
        check(monitor.Snapshot() == paused, "Pausing input capture retains the view without recording more events");
        monitor.Clear(); check(monitor.Snapshot().Length == 0, "Clearing input capture removes all events");
    }

    private sealed class ControlledDelay : IRepeatDelay
    {
        public sealed record Request(TimeSpan Interval, CancellationToken Cancellation, TaskCompletionSource Ready);
        private readonly ConcurrentQueue<Request> requests = new();
        private readonly SemaphoreSlim available = new(0);
        public Task Wait(TimeSpan interval, CancellationToken cancellation)
        {
            var request = new Request(interval, cancellation, new(TaskCreationOptions.RunContinuationsAsynchronously));
            requests.Enqueue(request); available.Release(); return request.Ready.Task.WaitAsync(cancellation);
        }
        public async Task<Request> Next()
        {
            if (!await available.WaitAsync(TimeSpan.FromSeconds(2)) || !requests.TryDequeue(out var request)) throw new Exception("Repeat worker did not request its next delay");
            return request;
        }
    }
}
