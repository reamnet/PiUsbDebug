using System.Text.Json;
using System.Text.Json.Serialization;
using System.ComponentModel;

namespace HWAutoClick.Core;
public enum MouseAction { LeftClick, RightClick, MiddleClick, HoldLeft, HoldRight, HoldMiddle, ReleaseAll, RepeatLeft, RepeatRight, SoftwareF24, BoardF24, KeyboardMacro }
public sealed class KeyBinding : INotifyPropertyChanged
{
    public int Trigger
    {
        get => trigger;
        set
        {
            if (trigger == value) return;
            trigger = value;
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(Trigger)));
        }
    }
    private int trigger = 0x23;
    public MouseAction Action { get; set; } = MouseAction.LeftClick;
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public KeyboardMacro? Macro { get; set; }
    public bool Enabled { get; set; } = true;
    public int Cps { get; set; } = 10;
    public int JitterMs { get; set; }
    private double? minimumInterval, maximumInterval;
    // Missing fields in older configurations keep their original CPS/jitter behavior.
    public double MinIntervalMs { get => minimumInterval ?? 1000.0 / Cps - JitterMs; set { minimumInterval = value; RangeChanged(); } }
    public double MaxIntervalMs { get => maximumInterval ?? 1000.0 / Cps + JitterMs; set { maximumInterval = value; RangeChanged(); } }
    [JsonIgnore] public double RepeatCps
    {
        get => 1000.0 / ((MinIntervalMs + MaxIntervalMs) / 2);
        set { double jitter = RepeatJitterMs, center = 1000.0 / value; minimumInterval = center - jitter; maximumInterval = center + jitter; RangeChanged(); }
    }
    [JsonIgnore] public double RepeatJitterMs
    {
        get => (MaxIntervalMs - MinIntervalMs) / 2;
        set { double center = (MinIntervalMs + MaxIntervalMs) / 2; minimumInterval = center - value; maximumInterval = center + value; RangeChanged(); }
    }
    public bool TryAddRepeatVariance(int clickDurationMs)
    {
        double interval = MinIntervalMs;
        if (Action is not (MouseAction.RepeatLeft or MouseAction.RepeatRight) ||
            clickDurationMs is < 1 or > 1000 || !double.IsFinite(interval) ||
            interval != MaxIntervalMs || interval < clickDurationMs + 1 || interval > 10000)
            return false;

        double variance = interval * 0.10;
        minimumInterval = Math.Max(clickDurationMs + 1, interval - variance);
        maximumInterval = Math.Min(10000, interval + variance);
        RangeChanged();
        return true;
    }
    public event PropertyChangedEventHandler? PropertyChanged;
    private void RangeChanged()
    {
        foreach (string name in new[] { nameof(MinIntervalMs), nameof(MaxIntervalMs), nameof(RepeatCps), nameof(RepeatJitterMs) })
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
    }
    public KeyBinding Copy()
    {
        var copy = (KeyBinding)MemberwiseClone();
        copy.PropertyChanged = null;
        copy.Macro = Action == MouseAction.KeyboardMacro ? Macro?.Copy() : null;
        return copy;
    }
}
public sealed class Profile
{
    public string Name { get; set; } = "Default";
    public List<KeyBinding> Bindings { get; set; } = [new()];
}
public sealed class PullDownSettings
{
    public bool Enabled { get; set; }
    public int ToggleKey { get; set; } = 0x77; // F8
    public int CountsPerSecond { get; set; } = 30;
    public int SpeedVariationPercent { get; set; } = 15;
    public int AngleVariationDegrees { get; set; } = 3;
    public PullDownSettings Copy() => (PullDownSettings)MemberwiseClone();
    public void Validate()
    {
        if (ToggleKey is < 8 or > 254 || ToggleKey == 0x7B || CountsPerSecond is < 1 or > 1000 ||
            SpeedVariationPercent is < 0 or > 50 || AngleVariationDegrees is < 0 or > 15)
            throw new InvalidDataException("Pull-down needs a toggle key other than F12, speed 1–1000 HID counts/s, speed variation 0–50%, and angle 0–15 degrees.");
    }
}
public sealed class PullDownPreset
{
    public string Name { get; set; } = "Preset";
    public int CountsPerSecond { get; set; } = 30;
    public int SpeedVariationPercent { get; set; } = 15;
    public int AngleVariationDegrees { get; set; } = 3;
    public bool Matches(PullDownSettings value) => CountsPerSecond == value.CountsPerSecond &&
        SpeedVariationPercent == value.SpeedVariationPercent && AngleVariationDegrees == value.AngleVariationDegrees;
    public void ApplyTo(PullDownSettings value)
    {
        value.CountsPerSecond = CountsPerSecond;
        value.SpeedVariationPercent = SpeedVariationPercent;
        value.AngleVariationDegrees = AngleVariationDegrees;
    }
    public void Validate()
    {
        if (string.IsNullOrWhiteSpace(Name) || Name.Length > 40)
            throw new InvalidDataException("Pull-down preset names need 1–40 characters.");
        var value = new PullDownSettings(); ApplyTo(value); value.Validate();
    }
}
public sealed class Settings
{
    public static bool IsKeyboardTrigger(int key) => key is 3 or (>= 8 and <= 254 and not 0x7B);
    public static bool IsSupportedTrigger(int key) => IsKeyboardTrigger(key) ||
        MouseButtonTriggers.IsMouseTrigger(key) || key == LogitechG6Trigger.KeyCode;

    public int Version { get; set; } = 1;
    public bool Enabled { get; set; }
    public bool AutoConnect { get; set; } = true;
    public bool StartWithWindows { get; set; }
    public bool StartMinimized { get; set; }
    public bool MinimizeToTray { get; set; } = true;
    public bool DebugLogging { get; set; }
    public int StartupDelaySeconds { get; set; } = 30;
    public int ClickDurationMs { get; set; } = 5;
    public int ClickDurationVariationMs { get; set; }
    public bool CursorWiggle { get; set; }
    public uint? DeviceId { get; set; }
    public string? LastPort { get; set; }
    public int ActiveProfile { get; set; }
    public List<Profile> Profiles { get; set; } = [new()];
    public PullDownSettings PullDown { get; set; } = new();
    public List<PullDownPreset> PullDownPresets { get; set; } = Enumerable.Range(1, 12)
        .Select(i => new PullDownPreset { Name = $"Preset {i}" }).ToList();
    public int? SelectedPullDownPreset { get; set; }
    [JsonIgnore] public Profile Current => Profiles[ActiveProfile];
    public void Validate()
    {
        if (PullDown is null) throw new InvalidDataException("Pull-down settings cannot be null.");
        PullDown.Validate();
        if (PullDownPresets is null || PullDownPresets.Count != 12 || PullDownPresets.Any(p => p is null) ||
            SelectedPullDownPreset is < 0 or >= 12)
            throw new InvalidDataException("Use exactly 12 pull-down presets and a valid preset selection.");
        foreach (var preset in PullDownPresets) preset.Validate();
        if (Version != 1 || ClickDurationMs is < 1 or > 1000 || StartupDelaySeconds is < 0 or > 600)
            throw new InvalidDataException("Use configuration v1, click duration 1–1000 ms, startup delay 0–600 seconds.");
        if (!RepeatTiming.IsValidClickHold(ClickDurationMs, ClickDurationVariationMs))
            throw new InvalidDataException("Click hold plus or minus the variation must stay within 1–1000 ms.");
        if (DeviceId is 0 or uint.MaxValue) throw new InvalidDataException("Invalid paired board ID.");
        if (Profiles is null || Profiles.Count is < 1 or > 32 || ActiveProfile < 0 || ActiveProfile >= Profiles.Count)
            throw new InvalidDataException("Select a valid profile (1–32 profiles allowed).");
        foreach (var p in Profiles)
        {
            if (p is null || string.IsNullOrWhiteSpace(p.Name) || p.Name.Length > 80 || p.Bindings is null || p.Bindings.Count > 64)
                throw new InvalidDataException("Profiles need a name and at most 64 bindings.");
            foreach (var b in p.Bindings)
            {
                if (b is null || !IsSupportedTrigger(b.Trigger) || !Enum.IsDefined(b.Action) || b.Cps is < 1 or > 100 || b.JitterMs is < 0 or > 100 ||
                    !double.IsFinite(b.MinIntervalMs) || !double.IsFinite(b.MaxIntervalMs) || b.MinIntervalMs < 1 || b.MaxIntervalMs > 10000 || b.MinIntervalMs > b.MaxIntervalMs ||
                    (b.Action is MouseAction.RepeatLeft or MouseAction.RepeatRight && ClickDurationMs + ClickDurationVariationMs + 1 > b.MinIntervalMs))
                    throw new InvalidDataException("Choose a supported keyboard or mouse trigger. F12 is reserved. Repeat delays must be ordered within 1–10000 ms and allow the longest click hold plus 1 ms.");
                if (b.Enabled && MouseButtonTriggers.IsWheelTrigger(b.Trigger) &&
                    b.Action is MouseAction.HoldLeft or MouseAction.HoldRight or MouseAction.HoldMiddle or MouseAction.RepeatLeft or MouseAction.RepeatRight)
                    throw new InvalidDataException("Use a single-press action for a mouse wheel trigger.");
                if (b.Action == MouseAction.KeyboardMacro && b.Macro is null)
                    throw new InvalidDataException("Open Edit macro and add a keyboard sequence.");
                b.Macro?.Validate(b.Action == MouseAction.KeyboardMacro ? b.Trigger : 0);
            }
            if (p.Bindings.Where(b => b.Enabled).GroupBy(b => b.Trigger).Any(g => g.Count() > 1))
                throw new InvalidDataException("Enabled bindings must have different trigger keys.");
            if (p.Bindings.Any(b => b.Enabled && b.Trigger == PullDown.ToggleKey))
                throw new InvalidDataException("The pull-down toggle key cannot also be an enabled click binding.");
            if (p.Bindings.Any(b => b.Enabled && (b.Action is MouseAction.SoftwareF24 or MouseAction.BoardF24) && b.Trigger == 0x87))
                throw new InvalidDataException("Use a trigger other than F24 for an F24 output action to prevent feedback.");
            if (PullDown.ToggleKey == 0x87 && p.Bindings.Any(b => b.Enabled && b.Action == MouseAction.BoardF24))
                throw new InvalidDataException("Choose a pull-down toggle other than F24 when using F24 board output.");
        }
    }
}
public static class ConfigStore
{
    private const int MaximumConfigBytes = 1048576;
    public static readonly JsonSerializerOptions Options = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true,
        Converters = { new JsonStringEnumConverter() }
    };
    public static Settings Load(string path)
    {
        if (new FileInfo(path).Length > MaximumConfigBytes) throw new InvalidDataException("Configuration exceeds 1 MB.");
        var text = File.ReadAllText(path);
        var s = JsonSerializer.Deserialize<Settings>(text, Options) ?? throw new InvalidDataException("Configuration is empty.");
        using var document = JsonDocument.Parse(text);
        if (!document.RootElement.TryGetProperty("pullDown", out _))
        {
            // Older settings may already bind F8. Preserve those bindings and pick an unused toggle.
            var used = s.Profiles?.Where(p => p is not null && p.Bindings is not null)
                .SelectMany(p => p.Bindings).Where(b => b is not null && b.Enabled).Select(b => b.Trigger).ToHashSet() ?? [];
            if (used.Contains(s.PullDown.ToggleKey))
                s.PullDown.ToggleKey = new[] { 0x78, 0x79, 0x7A, 0x76, 0x75, 0x74, 0x13, 0x91 }
                    .Concat(Enumerable.Range(8, 247)).FirstOrDefault(key => key != 0x7B && !used.Contains(key));
        }
        s.Validate(); return s;
    }
    public static void Save(string path, Settings settings)
    {
        settings.Validate();
        byte[] json = JsonSerializer.SerializeToUtf8Bytes(settings, Options);
        if (json.Length > MaximumConfigBytes) throw new InvalidDataException("Configuration exceeds 1 MB. Reduce the number of macro steps or profiles.");
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
        var temp = path + ".tmp";
        File.WriteAllBytes(temp, json);
        File.Move(temp, path, true);
    }
}
