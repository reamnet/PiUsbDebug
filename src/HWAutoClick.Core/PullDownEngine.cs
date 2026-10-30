using System.Diagnostics;
namespace HWAutoClick.Core;

/// <summary>Bounded, smooth rate/angle variation with fractional HID-count accumulation. Not a human classifier.</summary>
public sealed class MotionPattern(Random random)
{
    private double xRemainder, yRemainder, speed = 1, angle, targetSpeed = 1, targetAngle;
    private int untilTarget;
    public void Reset() { xRemainder = yRemainder = angle = targetAngle = 0; speed = targetSpeed = 1; untilTarget = 0; }
    public (sbyte X, sbyte Y) Step(PullDownSettings settings, double seconds)
    {
        seconds = Math.Clamp(seconds, 0, 0.04); // No catch-up burst after scheduler stalls.
        if (untilTarget-- <= 0)
        {
            targetSpeed = 1 + (random.NextDouble() * 2 - 1) * settings.SpeedVariationPercent / 100;
            targetAngle = (random.NextDouble() * 2 - 1) * settings.AngleVariationDegrees * Math.PI / 180;
            untilTarget = 4;
        }
        speed += (targetSpeed - speed) * 0.2;
        angle += (targetAngle - angle) * 0.2;
        double distance = settings.CountsPerSecond * speed * seconds;
        xRemainder += Math.Sin(angle) * distance;
        yRemainder += Math.Cos(angle) * distance;
        int x = (int)xRemainder, y = (int)yRemainder;
        xRemainder -= x; yRemainder -= y;
        return ((sbyte)Math.Clamp(x, -127, 127), (sbyte)Math.Clamp(y, 0, 127));
    }
}

/// <summary>Only raw button edges from one physical mouse may activate movement. All calls are short and I/O-free.</summary>
public sealed class PullDownEngine(IMotionSink sink, Random? random = null) : IDisposable
{
    private readonly object gate = new();
    private readonly Dictionary<long, byte> buttons = new();
    private readonly MotionPattern pattern = new(random ?? Random.Shared);
    private PullDownSettings settings = new();
    private bool masterEnabled, armed, toggleHeld, disposed;
    private long? activeDevice;
    private long lastTick, lastPump;
    public bool Armed { get { lock (gate) return armed; } }
    public bool Active { get { lock (gate) return activeDevice.HasValue; } }
    public void Configure(Settings config)
    {
        config.Validate();
        lock (gate)
        {
            Halt(); buttons.Clear();
            if (settings.ToggleKey != config.PullDown.ToggleKey) toggleHeld = false;
            settings = config.PullDown.Copy(); masterEnabled = config.Enabled; armed = settings.Enabled;
            // Preserve toggle key state to avoid auto-repeat toggling immediately after Apply.
        }
    }
    public void PumpAlive(long now) { lock (gate) lastPump = now; }
    public void Buttons(long device, byte mask, long now)
    {
        lock (gate)
        {
            if (disposed) return;
            buttons[device] = (byte)(mask & 3);
            if (activeDevice == device && (mask & 3) != 3) Halt();
            if (masterEnabled && armed && !activeDevice.HasValue && (mask & 3) == 3 && Healthy(now))
            {
                activeDevice = device; lastTick = now; pattern.Reset();
            }
        }
    }
    public void Remove(long device)
    {
        lock (gate) { buttons.Remove(device); if (activeDevice == device) Halt(); }
    }
    public bool ToggleKey(int key, bool down)
    {
        lock (gate)
        {
            if (key != settings.ToggleKey) return false;
            if (!down) { toggleHeld = false; return true; }
            if (toggleHeld || disposed) return true;
            toggleHeld = true; armed = !armed; Halt(); buttons.Clear();
            return true;
        }
    }
    public void Tick(long now)
    {
        lock (gate)
        {
            if (disposed || !activeDevice.HasValue) return;
            double elapsed = Stopwatch.GetElapsedTime(lastTick, now).TotalSeconds;
            if (!masterEnabled || !armed || !Healthy(now) || elapsed > 0.1 || elapsed < 0)
            { Halt(); buttons.Clear(); return; }
            if (!buttons.TryGetValue(activeDevice.Value, out byte mask) || mask != 3) { Halt(); return; }
            lastTick = now;
            var (x, y) = pattern.Step(settings, elapsed);
            if ((x != 0 || y != 0) && !sink.TryMove(x, y)) { Halt(); buttons.Clear(); }
        }
    }
    private bool Healthy(long now) => lastPump != 0 && Stopwatch.GetElapsedTime(lastPump, now).TotalMilliseconds is >= 0 and <= 500;
    private void Halt() { activeDevice = null; pattern.Reset(); sink.StopMotion(); }
    public void Stop()
    {
        lock (gate) { masterEnabled = false; armed = false; Halt(); buttons.Clear(); }
    }
    public void Dispose() { lock (gate) { Stop(); disposed = true; } }
}
