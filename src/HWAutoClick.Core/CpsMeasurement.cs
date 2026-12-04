namespace HWAutoClick.Core;

public sealed class CpsMeasurement(TimeSpan duration)
{
    private readonly Queue<TimeSpan> recent = new();
    public TimeSpan Duration { get; } = duration;
    public int Clicks { get; private set; }
    public int Peak { get; private set; }

    public bool Click(TimeSpan elapsed)
    {
        if (elapsed < TimeSpan.Zero || elapsed >= Duration) return false;
        Clicks++;
        recent.Enqueue(elapsed);
        Peak = Math.Max(Peak, Recent(elapsed));
        return true;
    }

    public int Recent(TimeSpan elapsed)
    {
        while (recent.TryPeek(out var click) && elapsed - click >= TimeSpan.FromSeconds(1)) recent.Dequeue();
        return recent.Count;
    }

    public double Average(TimeSpan elapsed)
    {
        double seconds = Math.Min(Duration.TotalSeconds, elapsed.TotalSeconds);
        return seconds > 0 ? Clicks / seconds : 0;
    }
}
