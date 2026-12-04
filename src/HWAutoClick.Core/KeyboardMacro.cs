namespace HWAutoClick.Core;

public enum MacroPlayback { OncePerPress, RepeatWhileHeld }

public sealed record MacroStep
{
    public int Key { get; set; } = 0x41;
    public int DelayAfterMs { get; set; } = 100;
}

public sealed class KeyboardMacro
{
    public const int MaximumSteps = 64;
    public const int NumpadEnter = 0x200D;
    public MacroPlayback Playback { get; set; }
    public List<MacroStep> Steps { get; set; } = [];

    public static bool IsOutputKey(int key) => Settings.IsKeyboardTrigger(key) || key is 0x7B or NumpadEnter;

    public void Validate(int trigger)
    {
        if (!Enum.IsDefined(Playback) || Steps is null || Steps.Count is < 1 or > MaximumSteps)
            throw new InvalidDataException($"A keyboard macro needs a playback mode and 1–{MaximumSteps} steps.");
        if (Steps.Any(step => step is null || !IsOutputKey(step.Key) || step.DelayAfterMs is < 0 or > 60000))
            throw new InvalidDataException("Each macro step needs a keyboard key and a delay of 0–60000 ms.");
        if (Playback == MacroPlayback.RepeatWhileHeld && MouseButtonTriggers.IsWheelTrigger(trigger))
            throw new InvalidDataException("Use Once per press with a mouse wheel trigger.");
        if (Playback == MacroPlayback.RepeatWhileHeld && Steps.Sum(step => step.DelayAfterMs) < 10)
            throw new InvalidDataException("Add at least 10 ms of total delay to a repeating macro.");
    }

    public KeyboardMacro Copy() => new() { Playback = Playback, Steps = Steps.Select(step => step with { }).ToList() };
}
