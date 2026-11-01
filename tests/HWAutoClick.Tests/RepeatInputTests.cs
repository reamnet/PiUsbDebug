using System.Collections.Concurrent;
using System.Text.Json;
using HWAutoClick.Core;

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
        var random = new Random(42);
        var intervals = Enumerable.Range(0, 128).Select(_ => RepeatTiming.Interval(20, 4, random.NextDouble()).TotalMilliseconds).ToArray();
        check(intervals.All(ms => ms >= 46 && ms <= 54) && intervals.Distinct().Count() > 1, "Repeat intervals vary independently within configured bounds");
        check(Enumerable.Range(0, 10).All(i => RepeatTiming.Interval(10, 0, i / 10.0).TotalMilliseconds == 100), "Zero jitter preserves fixed-rate repeat timing");
        Invalid(Config(new KeyBinding { Action = MouseAction.RepeatLeft, Cps = 100, JitterMs = 5 }), "Reject repeat jitter whose shortest interval cannot fit the board press and release gap");
        Invalid(Config(new KeyBinding { JitterMs = -1 }), "Reject negative repeat jitter");
        Invalid(Config(new KeyBinding { JitterMs = 101 }), "Bound repeat jitter to 100 ms");
        var saved = Config(new KeyBinding { Trigger = 5, Action = MouseAction.RepeatLeft, Cps = 10, JitterMs = 3 }, new KeyBinding { Trigger = 6, Action = MouseAction.RepeatRight, Cps = 12, JitterMs = 4 });
        var restored = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(saved, ConfigStore.Options), ConfigStore.Options)!; restored.Validate();
        check(restored.Current.Bindings.Select(b => b.JitterMs).SequenceEqual(new[] { 3, 4 }) && restored.Current.Bindings.Select(b => b.Trigger).SequenceEqual(new[] { 5, 6 }), "Native side-button triggers and per-binding jitter survive JSON export/import");
        check(JsonSerializer.Deserialize<KeyBinding>("{}", ConfigStore.Options)!.JitterMs == 0, "Old bindings default to zero jitter");
        Invalid(Config(new KeyBinding { Trigger = 4 }), "Unsupported mouse trigger codes remain invalid");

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
        check(events.Count == 0, "Ordinary left/right/middle buttons cannot trigger X1/X2 bindings");

        var sink = new FakeSink(); var clock = new ControlledDelay();
        using var engine = new BindingEngine(sink, repeatDelay: clock);
        engine.Configure(Config(new KeyBinding { Trigger = 0x87, Action = MouseAction.RepeatLeft, MinIntervalMs = 97, MaxIntervalMs = 103 }));
        sink.Clear(); engine.Key(0x87, true); engine.Key(0x87, true);
        var first = await clock.Next();
        check(sink.Commands.Count == 1 && first.Interval.TotalMilliseconds is >= 97 and <= 103, "Held F24 starts one immediate click and one randomized wait, ignoring key autorepeat");
        first.Ready.TrySetResult(); var second = await clock.Next();
        check(sink.Commands.Count == 2 && second.Interval.TotalMilliseconds is >= 97 and <= 103, "Repeat click requests a fresh randomized interval after each click");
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
