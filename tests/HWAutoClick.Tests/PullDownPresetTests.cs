using HWAutoClick.Core;
using System.Text.Json;

static class PullDownPresetTests
{
    public static void Run(Action<bool, string> check)
    {
        var legacy = JsonSerializer.Deserialize<Settings>("{\"pullDown\":{\"countsPerSecond\":73}}", ConfigStore.Options)!;
        legacy.Validate();
        check(legacy.PullDownPresets.Count == 12 && legacy.PullDownPresets.Select(p => p.Name).Distinct().Count() == 12 &&
            legacy.SelectedPullDownPreset is null && legacy.PullDown.CountsPerSecond == 73,
            "Older settings receive twelve named presets without changing manual pull-down values");
        var settings = new Settings();
        settings.PullDown.Enabled = true;
        settings.PullDown.ToggleKey = 0x79;
        var preset = new PullDownPreset { Name = "Custom profile", CountsPerSecond = 240, SpeedVariationPercent = 21, AngleVariationDegrees = 8 };
        settings.PullDownPresets[11] = preset;
        preset.ApplyTo(settings.PullDown);
        settings.SelectedPullDownPreset = 11;
        check(preset.Matches(settings.PullDown) && settings.PullDown.Enabled && settings.PullDown.ToggleKey == 0x79 && !settings.Enabled,
            "Selecting a preset copies all three motion values while preserving arming, toggle key, and master enable");
        string path = Path.Combine(Path.GetTempPath(), "hwac-presets-" + Guid.NewGuid() + ".json");
        try
        {
            ConfigStore.Save(path, settings);
            var restored = ConfigStore.Load(path);
            check(restored.SelectedPullDownPreset == 11 && restored.PullDownPresets[11].Name == "Custom profile" &&
                restored.PullDownPresets[11].Matches(restored.PullDown) && restored.PullDownPresets[0].CountsPerSecond == 30,
                "Preset labels, independent values, and selection survive settings save/load and JSON export/import");
        }
        finally { File.Delete(path); }
        void Reject(Action<Settings> edit, string message)
        {
            var invalid = new Settings(); edit(invalid);
            try { invalid.Validate(); throw new Exception("Accepted " + message); }
            catch (InvalidDataException) { check(true, message); }
        }
        Reject(s => s.PullDownPresets = null!, "Reject missing preset collections");
        Reject(s => s.PullDownPresets.RemoveAt(0), "Reject incomplete preset collections");
        Reject(s => s.PullDownPresets[0] = null!, "Reject null preset boxes");
        Reject(s => s.SelectedPullDownPreset = 12, "Reject out-of-range preset selection");
        Reject(s => s.SelectedPullDownPreset = -1, "Reject negative preset selection");
        Reject(s => s.PullDownPresets[0].Name = " ", "Reject blank preset names");
        Reject(s => s.PullDownPresets[0].Name = new string('x', 41), "Bound preset name length");
        Reject(s => s.PullDownPresets[0].CountsPerSecond = 1001, "Bound saved preset speeds");
        Reject(s => s.PullDownPresets[0].SpeedVariationPercent = 51, "Bound saved preset speed variation");
        Reject(s => s.PullDownPresets[0].AngleVariationDegrees = 16, "Bound saved preset angle variation");
    }
}
