using HWAutoClick.Core;
using System.Collections.Concurrent;
using System.Text.Json;
using System.Diagnostics;

int passed = 0;
void Check(bool condition, string name) { if (!condition) throw new Exception("FAIL: " + name); passed++; Console.WriteLine("PASS " + name); }
void Invalid(Settings s, string name) { try { s.Validate(); throw new Exception("Accepted " + name); } catch (InvalidDataException) { Check(true, name); } }
Settings Config(params KeyBinding[] bindings) => new() { Enabled = true, Profiles = [new() { Bindings = bindings.ToList() }] };
var sink = new FakeSink();
using var engine = new BindingEngine(sink);
engine.Configure(Config(new KeyBinding())); sink.Clear();
engine.Key(0x23, true); engine.Key(0x23, true); engine.Key(0x23, true);
Check(sink.Commands.Count == 1 && sink.Commands[0].Op == 'C' && sink.Commands[0].Value == 5, "End repeat suppression and firmware-timed single command");
engine.Key(0x23, false); engine.Key(0x23, true);
Check(sink.Commands.Count == 2, "New click after key-up");
engine.Stop(); sink.Clear(); engine.Key(0x23, false); engine.Key(0x23, true);
Check(sink.Commands.Count == 0, "Disable prevents clicks");
engine.Configure(Config(new KeyBinding())); sink.Clear(); engine.Key(0x23, true);
Check(sink.Commands.Count == 0, "Re-enable while held requires release");
engine.Key(0x23, false);
engine.Configure(Config(new KeyBinding() { Action = MouseAction.HoldLeft }, new() { Trigger = 0x24, Action = MouseAction.HoldLeft })); sink.Clear();
engine.Key(0x23, true); engine.Key(0x24, true); engine.Key(0x23, false);
Check(sink.Commands.Count == 1 && sink.Commands[0] == new Command((byte)'D', 1, sink.Commands[0].KeyTimestamp), "Shared hold has one down and survives first release");
engine.Key(0x24, false);
Check(sink.Commands.Count == 2 && sink.Commands[1].Op == 'U', "Last hold owner emits up");
engine.Key(0x23, true); int stops = sink.Stops; engine.Stop();
Check(sink.Stops == stops + 1, "Stop requests priority release-all");
engine.Configure(Config(new KeyBinding() { Action = MouseAction.HoldLeft }, new() { Trigger = 0x24, Action = MouseAction.HoldLeft })); sink.Clear();
engine.Key(0x24, true); engine.Key(0x23, false);
Check(sink.Commands.Count == 1, "Stale key-up after reconfigure cannot release another owner");
engine.Key(0x24, false);
engine.Configure(Config(new KeyBinding() { Action = MouseAction.RepeatRight, Cps = 100 })); sink.Clear(); engine.Key(0x23, true);
await Task.Delay(75); engine.Key(0x23, false); int repeated = sink.Commands.Count; await Task.Delay(40);
Check(repeated >= 2 && sink.Commands.Count == repeated && sink.Commands.All(c => c.Op == 'R'), "Repeat stops on release");
engine.Configure(Config(new KeyBinding() { Action = MouseAction.RepeatLeft, Cps = 100 })); sink.Clear(); engine.Key(0x23, true); engine.Stop();
int stopped = sink.Commands.Count; await Task.Delay(40);
Check(sink.Commands.Count == stopped, "Emergency stop cancels repeat worker"); engine.Key(0x23, false);
sink.Accept = false; engine.Configure(Config(new KeyBinding())); sink.Clear(); engine.Key(0x23, true); engine.Key(0x23, true);
Check(sink.Commands.Count == 0, "Disconnected output is not buffered by engine"); engine.Key(0x23, false); sink.Accept = true;
engine.Configure(Config(new KeyBinding() { Action = MouseAction.ReleaseAll })); sink.Clear(); stops = sink.Stops; engine.Key(0x23, true);
Check(sink.Stops == stops + 1, "Release action uses priority path"); engine.Key(0x23, false);
Span<byte> frame = stackalloc byte[5]; Protocol.Encode(new((byte)'C', 5), frame);
Check(frame[0] == 0xA5 && frame[1] == 'C' && frame[2] == 5 && frame[3] == 0 && frame[4] == 0xCB, "Golden click frame and CRC shared with firmware");
Check(Protocol.Crc("123456789"u8) == 0xF4, "CRC-8 standard check vector");
Check(Protocol.TryIdentity("HWAC/1|1.0.0|1234ABCD|12|0|1|1\r", out var id) && id?.Id == 0x1234ABCD && id.Overflow == 1, "Identity parsing");
Check(!Protocol.TryIdentity("other firmware", out _) && !Protocol.TryIdentity("HWAC/2|x|12345678|0|0|0|0", out _), "Reject unrelated or incompatible firmware");
Invalid(new() { ClickDurationMs = 0 }, "Reject zero-duration clicks");
Invalid(Config(new KeyBinding(), new()), "Reject duplicate trigger keys");
Invalid(Config(new KeyBinding() { Trigger = 0x7B }), "Reserve F12 for emergency hotkey");
Invalid(new() { ActiveProfile = 10 }, "Reject invalid profile index");
Invalid(Config(new KeyBinding() { Action = MouseAction.RepeatLeft, Cps = 101 }), "Bound repeat rate");
Invalid(new() { Profiles = null! }, "Reject null profile collection");
Invalid(new() { ClickDurationMs = 50, Profiles = [new() { Bindings = [new() { Action = MouseAction.RepeatLeft, Cps = 30 }] }] }, "Repeat period accommodates down and up");
string temp = Path.Combine(Path.GetTempPath(), "hwac-test-" + Guid.NewGuid() + ".json");
try
{
 var original = Config(new KeyBinding()); original.DeviceId = 0x12345678;
 ConfigStore.Save(temp, original); var read = ConfigStore.Load(temp);
 Check(read.DeviceId == original.DeviceId && read.Current.Bindings[0].Action == MouseAction.LeftClick, "JSON roundtrip preserves pairing and binding");
 File.WriteAllText(temp, "{bad json");
 try { ConfigStore.Load(temp); throw new Exception("Corrupt JSON accepted"); } catch (JsonException) { Check(true, "Reject corrupt JSON"); }
}
finally { File.Delete(temp); }

Check(id is not null && !id.SupportsMotion && new DeviceIdentity("1.1.0", 1, 0, 0, 0, true).SupportsMotion, "Movement requires firmware 1.1.0 or newer");
var vector = Protocol.Move(-3, 7);
Protocol.Encode(vector, frame);
Check(frame[1] == 'V' && frame[2] == 253 && frame[3] == 7 && frame[4] == Protocol.Crc(frame[..4]), "Signed movement vector wire layout");
var fixedSettings = new PullDownSettings { CountsPerSecond = 30, SpeedVariationPercent = 0, AngleVariationDegrees = 0 };
var fixedPattern = new MotionPattern(new Random(123));
int totalX = 0, totalY = 0;
for (int i = 0; i < 500; i++) { var v = fixedPattern.Step(fixedSettings, 0.02); totalX += v.X; totalY += v.Y; }
Check(totalX == 0 && totalY is >= 299 and <= 300, "Fractional movement preserves a slight 30 counts/s rate");
var variedSettings = new PullDownSettings { CountsPerSecond = 1000, SpeedVariationPercent = 50, AngleVariationDegrees = 15 };
var variedPattern = new MotionPattern(new Random(456));
var varied = Enumerable.Range(0, 500).Select(_ => variedPattern.Step(variedSettings, 0.02)).ToArray();
Check(varied.All(v => v.Y >= 0 && v.Y <= 30 && Math.Abs((int)v.X) <= 8) && varied.Select(v => v.Y).Distinct().Count() > 3 && varied.Any(v => v.X != 0), "Speed and angle variation stay bounded, downward, and nonconstant");
var slowPattern = new MotionPattern(new Random(1));
var longStep = slowPattern.Step(fixedSettings, 60);
Check(longStep.Y <= 2, "Scheduler stalls cannot produce a catch-up jump");

var motionSink = new FakeMotion();
using var pull = new PullDownEngine(motionSink, new Random(42));
var pullConfig = new Settings { Enabled = true, PullDown = new() { Enabled = true, CountsPerSecond = 100, SpeedVariationPercent = 0, AngleVariationDegrees = 0 } };
long clock = Stopwatch.GetTimestamp();
void Pulse(int milliseconds = 20) { clock += Stopwatch.Frequency * milliseconds / 1000; pull.PumpAlive(clock); pull.Tick(clock); }
void Chord(long device = 1) { pull.PumpAlive(clock); pull.Buttons(device, 1, clock); pull.Buttons(device, 3, clock); }
pull.Configure(pullConfig); pull.PumpAlive(clock);
pull.Buttons(1, 1, clock); pull.Buttons(2, 2, clock); Pulse();
Check(!pull.Active && motionSink.Moves.Count == 0, "Different mice cannot combine left and right to trigger pull-down");
pull.Buttons(1, 3, clock); Pulse();
Check(pull.Active && motionSink.Moves.Count == 1 && motionSink.Moves[0].Y == 2, "Both physical buttons on one mouse activate movement");
pull.Buttons(1, 2, clock); int moved = motionSink.Moves.Count; Pulse();
Check(!pull.Active && motionSink.Moves.Count == moved && motionSink.Stops > 0, "Releasing either button cancels pending motion");
Chord(); Pulse(); pull.Remove(1); moved = motionSink.Moves.Count; Pulse();
Check(!pull.Active && motionSink.Moves.Count == moved, "Mouse removal stops movement");
Chord(); Pulse(); pull.ToggleKey(0x77, true); bool off = !pull.Armed; pull.ToggleKey(0x77, true);
Check(off && !pull.Armed && !pull.Active, "F8 toggles once per press and stops active motion");
pull.ToggleKey(0x77, false); pull.ToggleKey(0x77, true); moved = motionSink.Moves.Count; Pulse();
Check(pull.Armed && !pull.Active && motionSink.Moves.Count == moved, "Toggling back on requires fresh mouse button edges");
pull.ToggleKey(0x77, false); Chord(); Pulse(); pull.Stop(); moved = motionSink.Moves.Count; Chord(); Pulse();
Check(!pull.Active && !pull.Armed && motionSink.Moves.Count == moved, "Emergency stop disarms pull-down despite mouse activity");
pull.Configure(pullConfig); Chord(); Pulse(); motionSink.Accept = false; Pulse(); moved = motionSink.Moves.Count; motionSink.Accept = true; Pulse();
Check(!pull.Active && motionSink.Moves.Count == moved, "Disconnect does not replay movement on recovery");
Chord(); Pulse(); clock += Stopwatch.Frequency; pull.Tick(clock);
Check(!pull.Active, "Input-pump/worker stall stops movement");
pull.Configure(new() { Enabled = false, PullDown = new() { Enabled = true } }); Chord(); Pulse();
Check(!pull.Active, "Master mapping switch also gates pull-down");
Invalid(new() { PullDown = new() { CountsPerSecond = 0 } }, "Reject zero pull-down speed");
Invalid(new() { PullDown = new() { SpeedVariationPercent = 51 } }, "Bound speed variation");
Invalid(new() { PullDown = new() { AngleVariationDegrees = 16 } }, "Bound angular variation");
Invalid(new() { PullDown = new() { ToggleKey = 0x7B } }, "Emergency key cannot toggle pull-down");
Invalid(Config(new KeyBinding { Trigger = 0x77 }), "Reject toggle/binding hotkey conflicts");
var roundtrip = JsonSerializer.Deserialize<Settings>(JsonSerializer.Serialize(pullConfig, ConfigStore.Options), ConfigStore.Options)!;
Check(roundtrip.PullDown.Enabled && roundtrip.PullDown.ToggleKey == 0x77 && roundtrip.PullDown.CountsPerSecond == 100, "Pull-down settings survive JSON export/import");
var legacy = JsonSerializer.Deserialize<Settings>("{\"version\":1}", ConfigStore.Options)!; legacy.Validate();
Check(!legacy.PullDown.Enabled, "Existing configurations default new motion feature to off");


var mailbox = new MotionMailbox();
for (sbyte v = 1; v <= 100; v++) mailbox.Offer(0, v);
Check(mailbox.TryTake(out var latest) && latest == Protocol.Move(0, 100) && !mailbox.TryTake(out _), "Rapid motion coalesces to latest report with no backlog");
mailbox.Offer(1, 2); mailbox.Clear();
Check(!mailbox.TryTake(out _), "Release/stop cancels pending unsent movement");
string migrationPath = Path.Combine(Path.GetTempPath(), "hwac-migrate-" + Guid.NewGuid() + ".json");
try
{
 File.WriteAllText(migrationPath, "{\"profiles\":[{\"name\":\"Existing\",\"bindings\":[{\"trigger\":119}]}]}");
 var migrated = ConfigStore.Load(migrationPath);
 Check(migrated.Current.Bindings[0].Trigger == 0x77 && migrated.PullDown.ToggleKey == 0x78 && !migrated.PullDown.Enabled, "Legacy F8 binding is preserved with a nonconflicting disabled pull-down toggle");
}
finally { File.Delete(migrationPath); }

Console.WriteLine($"{passed} checks passed.");

sealed class FakeSink : ICommandSink
{
 private readonly ConcurrentQueue<Command> commands = new();
 public List<Command> Commands => commands.ToList();
 public bool Accept = true;
 public int Stops;
 public bool TrySend(Command c) { if (!Accept) return false; commands.Enqueue(c); return true; }
 public void EmergencyStop() => Interlocked.Increment(ref Stops);
 public void Clear() { while (commands.TryDequeue(out _)) { } }
}

sealed class FakeMotion : IMotionSink
{
 public readonly List<(sbyte X, sbyte Y)> Moves = new();
 public bool Accept = true;
 public int Stops;
 public bool TryMove(sbyte x, sbyte y) { if (!Accept) return false; Moves.Add((x, y)); return true; }
 public void StopMotion() => Stops++;
}
