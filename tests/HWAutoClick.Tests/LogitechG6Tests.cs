using System.Buffers.Binary;
using System.Text.Json;
using HWAutoClick.Core;

static class LogitechG6Tests
{
    public static void Run(Action<bool, string> check)
    {
        byte[] press = Convert.FromHexString("11010C0002000000000000000000000000000000");
        byte[] release = Convert.FromHexString("11010C0000000000000000000000000000000000");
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
        Report(press); var unknown = press.ToArray(); unknown[4] = 3; Report(unknown);
        check(edges.SequenceEqual(new[] { (LogitechG6Trigger.KeyCode, true), (LogitechG6Trigger.KeyCode, false) }), "Unknown states in the same notification stream release instead of guessing at button bits");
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
    }
    private sealed class PendingDelay : IRepeatDelay
    {
        public bool Requested;
        public CancellationToken Cancellation;
        public Task Wait(TimeSpan interval, CancellationToken cancellation)
        { Requested = true; Cancellation = cancellation; return Task.Delay(Timeout.InfiniteTimeSpan, cancellation); }
    }
}
