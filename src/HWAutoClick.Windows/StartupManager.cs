using Microsoft.Win32;
namespace HWAutoClick.Windows;
internal static class StartupManager
{
    public static void SetEnabled(bool enabled)
    {
        using var run = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run");
        if (enabled) run.SetValue("HWAutoClick", $"\"{Environment.ProcessPath}\" --startup");
        else run.DeleteValue("HWAutoClick", false);
    }

    public static void MigrateExecutable(string previous, string current)
    {
        using var run = Registry.CurrentUser.OpenSubKey(@"SoftwareMicrosoftWindowsCurrentVersionRun", writable: true);
        if (run?.GetValue("HWAutoClick") is string command &&
            command.Equals($"\"{previous}\" --startup", StringComparison.OrdinalIgnoreCase))
            run.SetValue("HWAutoClick", $"\"{current}\" --startup");
    }
}
