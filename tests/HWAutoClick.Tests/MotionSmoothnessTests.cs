using HWAutoClick.Core;

static class MotionSmoothnessTests
{
    public static void Run(Action<bool, string> check)
    {
        foreach (int rate in new[] { 1, 10, 30, 100, 1000 })
        {
            var settings = new PullDownSettings { CountsPerSecond = rate, SpeedVariationPercent = 0, AngleVariationDegrees = 0 };
            var pattern = new MotionPattern(new Random(17));
            var reports = Enumerable.Range(0, 2500).Select(_ => pattern.Step(settings, 0.004)).ToArray();
            check(reports.All(p => p.X == 0 && p.Y >= 0 && p.Y <= Math.Ceiling(rate * 0.004)) && Math.Abs(reports.Sum(p => p.Y) - rate * 10) <= 1,
                $"4 ms motion preserves {rate} counts/s with bounded per-report steps");
        }
        var fast = new PullDownSettings { CountsPerSecond = 1000, SpeedVariationPercent = 0, AngleVariationDegrees = 0 };
        var steady = new MotionPattern(new Random(1));
        check(Enumerable.Range(0, 250).All(_ => steady.Step(fast, 0.004) == (0, 4)), "High-speed motion uses evenly spaced four-count reports instead of twenty-count chunks");
        var delayed = steady.Step(fast, 0.05);
        check(delayed.Y == 8 && steady.Step(fast, 0.004).Y == 4, "Delayed callbacks cap displacement and discard excess time without later catch-up");

        var slow = new MotionPattern(new Random(1));
        var lowSpeed = new PullDownSettings { CountsPerSecond = 30, SpeedVariationPercent = 0, AngleVariationDegrees = 0 };
        var times = Enumerable.Range(0, 2500).Where(_ => slow.Step(lowSpeed, 0.004).Y != 0).ToArray();
        var gaps = times.Zip(times.Skip(1), (a, b) => b - a).ToArray();
        check(gaps.All(gap => gap is 8 or 9), "Low-speed fractional counts stay evenly distributed rather than arriving in bursts");

        var variation = new PullDownSettings { CountsPerSecond = 1000, SpeedVariationPercent = 50, AngleVariationDegrees = 15 };
        var fourMs = new MotionPattern(new Random(42));
        var twoMs = new MotionPattern(new Random(42));
        int x4 = 0, y4 = 0, x2 = 0, y2 = 0;
        for (int i = 0; i < 50; i++) { var p = fourMs.Step(variation, 0.004); x4 += p.X; y4 += p.Y; }
        for (int i = 0; i < 100; i++) { var p = twoMs.Step(variation, 0.002); x2 += p.X; y2 += p.Y; }
        check(Math.Abs(x4 - x2) <= 1 && Math.Abs(y4 - y2) <= 1, "Variation easing follows elapsed time rather than callback count");
        var irregular = new MotionPattern(new Random(9));
        var vectors = Enumerable.Range(0, 1000).Select(i => irregular.Step(variation, i % 9 == 0 ? 0.05 : 0.004)).ToArray();
        check(vectors.All(p => p.Y is >= 0 and <= 12 && Math.Abs((int)p.X) <= 4), "Even maximum variation and delayed callbacks cannot create large movement packets");

        var reset = new MotionPattern(new Random(1));
        for (int i = 0; i < 8; i++) reset.Step(lowSpeed, 0.004);
        reset.Reset();
        check(reset.Step(lowSpeed, 0.004) == (0, 0), "A new chord starts without carrying fractional movement from a previous hold");
        var noTime = new MotionPattern(new Random(42));
        var baseline = new MotionPattern(new Random(42));
        check(noTime.Step(variation, 0) == (0, 0) && noTime.Step(variation, -1) == (0, 0) && noTime.Step(variation, 0.004) == baseline.Step(variation, 0.004), "Zero or backward time does not advance the motion pattern");
    }
}
