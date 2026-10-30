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
}
