namespace HWAutoClick.Core;

public interface IRepeatDelay
{
    Task Wait(TimeSpan interval, CancellationToken cancellation);
}
public sealed class SystemRepeatDelay : IRepeatDelay
{
    public Task Wait(TimeSpan interval, CancellationToken cancellation) => Task.Delay(interval, cancellation);
}
public static class RepeatTiming
{
    public static bool IsValidClickHold(int durationMs, int variationMs) =>
        durationMs is >= 1 and <= 1000 && variationMs >= 0 &&
        variationMs <= Math.Min(durationMs - 1, 1000 - durationMs);

    public static ushort SampleClickHold(int durationMs, int variationMs) =>
        (ushort)(variationMs == 0 ? durationMs : Random.Shared.Next(durationMs - variationMs, durationMs + variationMs + 1));

    public static TimeSpan Interval(int cps, int jitterMs, double sample)
    {
        if (cps is < 1 or > 100 || jitterMs is < 0 or > 100 || sample is < 0 or > 1 || !double.IsFinite(sample))
            throw new ArgumentOutOfRangeException(nameof(cps));
        return Between(1000.0 / cps - jitterMs, 1000.0 / cps + jitterMs, sample);
    }
    public static TimeSpan Between(double minimumMs, double maximumMs, double sample)
    {
        if (!double.IsFinite(minimumMs) || !double.IsFinite(maximumMs) || minimumMs < 1 || maximumMs > 10000 || minimumMs > maximumMs || !double.IsFinite(sample) || sample is < 0 or > 1)
            throw new ArgumentOutOfRangeException(nameof(minimumMs));
        return TimeSpan.FromMilliseconds(minimumMs + sample * (maximumMs - minimumMs));
    }
}
