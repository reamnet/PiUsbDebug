using System.Buffers.Binary;
using System.Text.Json;
using System.Collections.Concurrent;
using HWAutoClick.Core;
using HWAutoClick.Windows;

static class LogitechG6Tests
{
    public static void Run(Action<bool, string> check)
    {
        byte[] press = Convert.FromHexString("11010C0002000000000000000000000000000000");
        byte[] release = Convert.FromHexString("11010C0000000000000000000000000000000000");
        CheckRecorder(check, press, release);
        var edges = new List<(int Key, bool Down)>();
        var g6 = new LogitechG6Trigger((key, down) => edges.Add((key, down)));
        void Report(byte[] data, long device = 1) => g6.Process(device, 0x046D, 0xC547, 0xFF00, 2, data);
        Report(press); Report(press);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "Captured G6 press starts once and duplicate reports do not restart it");
        Report(release);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true), (LogitechG6Trigger.KeyCode, false) }), "The user's exact G6 release report produces key-up");
        edges.Clear();
        g6.Process(1, 0x1234, 0xC547, 0xFF00, 2, press); g6.Process(1, 0x046D, 0x1234, 0xFF00, 2, press);
        g6.Process(1, 0x046D, 0xC547, 0xFF01, 2, press); g6.Process(1, 0x046D, 0xC547, 0xFF00, 1, press);
        check(edges.Count == 0, "G6 profile is restricted to the captured vendor/product/usage collection");
        foreach (int position in new[] { 0, 1, 2, 3 })
        { var other = press.ToArray(); other[position] ^= 1; Report(other); }
        check(edges.Count == 0, "Other report IDs, receiver slots, feature indices and functions cannot activate G6");
        Report(press[..^1]); check(edges.Count == 0, "Truncated G6 notifications cannot activate the binding");
        Report(press); var anotherHighButton = press.ToArray(); anotherHighButton[4] = 3; Report(anotherHighButton);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "Another high-byte button bit does not release G6");
        Report(release);
        edges.Clear(); Report(press); var battery = press.ToArray(); battery[2] = 9; Report(battery);
        check(edges.Count == 1, "Unrelated feature notifications do not spuriously release an active G6");
        g6.Remove(1); check(edges.Last() == (LogitechG6Trigger.KeyCode, false), "Receiver removal immediately releases the captured HID trigger");
        edges.Clear(); Report(press, 1); Report(press, 2); g6.Remove(1);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "One receiver cannot release another receiver's held G6");
        g6.Clear(); check(edges.Last() == (LogitechG6Trigger.KeyCode, false), "Stopping or rediscovering HID input clears held trigger state");

        var packet = new byte[32 + 20 * 10];
        BinaryPrimitives.WriteUInt32LittleEndian(packet, 2);
        BinaryPrimitives.WriteUInt32LittleEndian(packet.AsSpan(24), 20);
        BinaryPrimitives.WriteUInt32LittleEndian(packet.AsSpan(28), 10);
        for (int i = 0; i < 9; i++) press.CopyTo(packet, 32 + i * 20);
        release.CopyTo(packet, 32 + 9 * 20);
        edges.Clear(); HidReports.Visit(packet, report => g6.Process(1, 0x046D, 0xC547, 0xFF00, 2, report));
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true), (LogitechG6Trigger.KeyCode, false) }), "Trigger processing sees releases beyond the monitor's eight-report log limit");

        var config = new Settings { Enabled = true, Profiles = [new() { Bindings = [new() { Trigger = LogitechG6Trigger.KeyCode, Action = MouseAction.RepeatLeft, MinIntervalMs = 97, MaxIntervalMs = 103 }] }] };
        config.Validate();
        var saved = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(config, ConfigStore.Options), ConfigStore.Options)!; saved.Validate();
        check(saved.Current.Bindings[0].Trigger == LogitechG6Trigger.KeyCode, "Captured HID trigger survives JSON persistence");
        var sink = new FakeSink(); var delay = new PendingDelay();
        using var engine = new BindingEngine(sink, repeatDelay: delay);
        engine.Configure(config); sink.Clear();
        var active = new LogitechG6Trigger((key, down) => engine.Key(key, down));
        active.Process(1, 0x046D, 0xC547, 0xFF00, 2, press);
        check(sink.Commands.Count == 1 && sink.Commands[0].Op == 'C' && delay.Requested, "G6 queues its first click immediately before waiting for the repeat interval");
        active.Process(1, 0x046D, 0xC547, 0xFF00, 2, release);
        check(delay.Cancellation.IsCancellationRequested && sink.Commands[0].Cancellation.IsCancellationRequested, "Captured G6 release cancels the wait and any unsent click request");

        var binding = new KeyBinding(); var notifications = new List<string?>();
        binding.PropertyChanged += (_, e) => notifications.Add(e.PropertyName);
        binding.RepeatJitterMs = 3; binding.RepeatCps = 10;
        check(binding.MinIntervalMs == 97 && binding.MaxIntervalMs == 103, "Visible CPS and randomness controls configure the same delay bounds");
        binding.RepeatCps = 20;
        check(binding.MinIntervalMs == 47 && binding.MaxIntervalMs == 53 && binding.RepeatJitterMs == 3, "Changing CPS retains the configured randomness");
        binding.MinIntervalMs = 80; binding.MaxIntervalMs = 120;
        check(binding.RepeatCps == 10 && binding.RepeatJitterMs == 20, "Editing min/max updates the visible CPS and randomness values");
        check(new[] { "MinIntervalMs", "MaxIntervalMs", "RepeatCps", "RepeatJitterMs" }.All(notifications.Contains), "Linked timing controls notify the UI when their values change");
        notifications.Clear(); var copy = binding.Copy(); copy.RepeatCps = 15;
        check(notifications.Count == 0 && binding.RepeatCps == 10, "Active binding copies do not retain UI subscribers or alter editor timing");
        string json = JsonSerializer.Serialize(binding, ConfigStore.Options);
        check(!json.Contains("repeatCps") && !json.Contains("repeatJitterMs"), "UI timing aliases do not create conflicting persisted values");

        byte[] rightOnly = Convert.FromHexString("11010C0000020000000000000000000000000000");
        byte[] rightAndG6 = Convert.FromHexString("11010C0002020000000000000000000000000000");
        edges.Clear(); Report(rightOnly); Report(rightAndG6);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "The supplied right-click then G6 capture starts G6 while right remains held");
        Report(rightOnly);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true), (LogitechG6Trigger.KeyCode, false) }), "Releasing G6 stops it even while right-click remains held");
        edges.Clear(); Report(press); Report(rightAndG6); Report(press);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "Pressing and releasing right-click while holding G6 never restarts its repeat");
        Report(release); edges.Clear();
        for (int low = 0; low < 256; low++)
        {
            var combination = press.ToArray(); combination[5] = (byte)low; Report(combination);
        }
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true) }), "Other low-byte button combinations cannot cancel or restart a held G6");
        for (int low = 0; low < 256; low++)
        {
            var combination = release.ToArray(); combination[5] = (byte)low; Report(combination);
        }
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true), (LogitechG6Trigger.KeyCode, false) }), "Other low-byte buttons cannot keep G6 active after its own bit clears");
        edges.Clear(); Report(press); Report(press[..^1]);
        check(edges.Last() == (LogitechG6Trigger.KeyCode, false), "Truncated notifications release G6 even if its byte is present");
        g6.Clear();

        var combinedSink = new FakeSink(); var combinedDelay = new PendingDelay();
        using var combinedEngine = new BindingEngine(combinedSink, repeatDelay: combinedDelay);
        combinedEngine.Configure(config); combinedSink.Clear();
        var combinedTrigger = new LogitechG6Trigger((key, down) => combinedEngine.Key(key, down));
        void Combined(byte[] data) => combinedTrigger.Process(1, 0x046D, 0xC547, 0xFF00, 2, data);
        Combined(rightOnly);
        check(combinedSink.Commands.Count == 0, "Right-click by itself cannot start G6 auto-clicking");
        Combined(rightAndG6);
        var pendingClick = combinedSink.Commands.Single();
        check(pendingClick.Op == 'C' && !pendingClick.Cancellation.IsCancellationRequested && combinedDelay.Requested, "G6 requests its first left click immediately while physical right-click is held");
        Combined(press); Combined(rightAndG6);
        check(combinedSink.Commands.Count == 1 && !pendingClick.Cancellation.IsCancellationRequested && !combinedDelay.Cancellation.IsCancellationRequested, "Toggling right-click neither cancels the pending G6 repeat nor queues another first click");
        Combined(rightOnly);
        check(pendingClick.Cancellation.IsCancellationRequested && combinedDelay.Cancellation.IsCancellationRequested, "G6 release with right still held cancels the repeat and unsent click");
    }

    private static void CheckRecorder(Action<bool, string> check, byte[] press, byte[] release)
    {
        var recorder = new TriggerRecorder();
        recorder.Start(1, hidOnly: true, armedAt: 100);
        check(!recorder.TryRecord(down: true, isHid: false, eventTime: 101, out _) &&
            !recorder.TryRecord(down: false, isHid: true, eventTime: 101, out _) && recorder.IsActive,
            "HID capture waits through keyboard, ordinary mouse, and HID release events");

        var captured = new List<(long Id, int Key)>();
        var decoder = new LogitechG6Trigger((key, down) =>
        {
            if (recorder.TryRecord(down, isHid: true, eventTime: 102, out long id)) captured.Add((id, key));
        });
        decoder.Process(1, 0x046D, 0xC547, 0xFF00, 2, press);
        decoder.Process(1, 0x046D, 0xC547, 0xFF00, 2, release);
        decoder.Process(1, 0x046D, 0xC547, 0xFF00, 2, press);
        check(captured.SequenceEqual(new[] { (1L, LogitechG6Trigger.KeyCode) }) && !recorder.IsActive,
            "A native C547 G6 press records one binding even after non-HID events arrive first");

        recorder.Start(2, hidOnly: false, armedAt: 200);
        check(recorder.TryRecord(down: true, isHid: false, eventTime: 201, out long requestId) && requestId == 2,
            "General recording still accepts a keyboard or standard mouse trigger");
        recorder.Start(3, hidOnly: true, armedAt: 300);
        recorder.Cancel();
        check(!recorder.TryRecord(down: true, isHid: true, eventTime: 301, out _), "Canceling capture drops later HID events");

        var binding = new KeyBinding();
        string? updatedProperty = null;
        binding.PropertyChanged += (_, args) => updatedProperty = args.PropertyName;
        binding.Trigger = captured.Single().Key;
        check(binding.Trigger == LogitechG6Trigger.KeyCode && updatedProperty == nameof(KeyBinding.Trigger),
            "Assigning the captured trigger updates the existing grid row");

        var sink = new FakeSink();
        using var engine = new BindingEngine(sink);
        engine.Configure(new Settings { Enabled = true, Profiles = [new() { Bindings = [binding] }] });
        sink.Clear();
        engine.Key(binding.Trigger, true, trackOnly: true);
        engine.Key(binding.Trigger, true);
        check(sink.Commands.Count == 0, "Tracking a recorded press cannot fire an action or replay a still-held trigger");
        engine.Key(binding.Trigger, false);
        engine.Key(binding.Trigger, true);
        check(sink.Commands.Count == 1, "The next fresh press can fire the recorded binding");
    }

    private sealed class PendingDelay : IRepeatDelay
    {
        public bool Requested;
        public CancellationToken Cancellation;
        public Task Wait(TimeSpan interval, CancellationToken cancellation)
        { Requested = true; Cancellation = cancellation; return Task.Delay(Timeout.InfiniteTimeSpan, cancellation); }
    }
    public static async Task RunHeldRightRepeat(Action<bool, string> check)
    {
        byte[] right = Convert.FromHexString("11010C0000020000000000000000000000000000");
        byte[] both = Convert.FromHexString("11010C0002020000000000000000000000000000");
        byte[] g6Only = Convert.FromHexString("11010C0002000000000000000000000000000000");
        var sink = new FakeSink(); var delay = new SteppedDelay();
        using var engine = new BindingEngine(sink, repeatDelay: delay);
        engine.Configure(new Settings { Enabled = true, Profiles = [new() { Bindings = [new() { Trigger = LogitechG6Trigger.KeyCode, Action = MouseAction.RepeatLeft, MinIntervalMs = 97, MaxIntervalMs = 103 }] }] });
        sink.Clear();
        var trigger = new LogitechG6Trigger((key, down) => engine.Key(key, down));
        void Report(byte[] data) => trigger.Process(1, 0x046D, 0xC547, 0xFF00, 2, data);
        Report(right); Report(both);
        var first = await delay.Next(); first.Ready.TrySetResult();
        var second = await delay.Next();
        check(sink.Commands.Count == 2 && sink.Commands.All(c => c.Op == 'C'), "Held right-click permits both the immediate G6 click and subsequent timed clicks");
        Report(g6Only); Report(both);
        check(!second.Cancellation.IsCancellationRequested && sink.Commands.Count == 2, "Right-click changes do not reset the active G6 repeat interval");
        second.Ready.TrySetResult(); var third = await delay.Next();
        check(sink.Commands.Count == 3, "G6 continues its existing cadence after right-click changes");
        Report(right); third.Ready.TrySetResult(); await Task.Delay(15);
        check(third.Cancellation.IsCancellationRequested && sink.Commands.Count == 3 && sink.Commands.All(c => c.Cancellation.IsCancellationRequested), "G6 key-up stops timed and queued clicks while right-click remains held");
    }
    private sealed class SteppedDelay : IRepeatDelay
    {
        public sealed record Request(TaskCompletionSource Ready, CancellationToken Cancellation);
        private readonly ConcurrentQueue<Request> pending = new();
        private readonly SemaphoreSlim available = new(0);
        public Task Wait(TimeSpan interval, CancellationToken cancellation)
        {
            var request = new Request(new(TaskCreationOptions.RunContinuationsAsynchronously), cancellation);
            pending.Enqueue(request); available.Release(); return request.Ready.Task.WaitAsync(cancellation);
        }
        public async Task<Request> Next()
        {
            if (!await available.WaitAsync(TimeSpan.FromSeconds(2)) || !pending.TryDequeue(out var request)) throw new Exception("Expected G6 repeat delay was not requested");
            return request;
        }
    }
}
