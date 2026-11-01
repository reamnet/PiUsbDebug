using System.Diagnostics;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class SetupWindow : Window
{
    internal const string PayloadResource = "HWAutoClick.Payload.zip";
    private static readonly string InstallPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "HWAutoClick");
    private readonly StackPanel controls = new();
    private readonly TextBlock status = new() { Margin = new Thickness(0, 14, 0, 0) };
    private Task<string>? payload;
    private bool busy;
    public SetupWindow()
    {
        Title = "HWAutoClick · All-in-one setup"; Width = 750; Height = 490; MinWidth = 620; MinHeight = 440;
        var panel = new StackPanel { Margin = new Thickness(28) };
        panel.Children.Add(new TextBlock { Text = "HWAutoClick setup + board programmer", FontSize = 25, FontWeight = FontWeights.SemiBold });
        panel.Children.Add(new TextBlock { Margin = new Thickness(0, 12, 0, 12), Text = "Install the Windows app, program a fresh Pro Micro, or do both. Everything is bundled for offline use. No administrator access, Arduino IDE, or separate .NET runtime is required." });
        controls.Children.Add(new TextBlock { Text = "1. Install or update HWAutoClick for this Windows user." });
        var install = new Button { Content = "Install / update HWAutoClick", HorizontalAlignment = HorizontalAlignment.Left };
        controls.Children.Add(install);
        controls.Children.Add(new TextBlock { Text = $"Destination: {InstallPath}\nCreates a Start menu shortcut. Existing settings are retained; startup and mappings remain under your control." });
        controls.Children.Add(new TextBlock { Text = "2. Program a 5V/16MHz ATmega32U4 Pro Micro with its factory bootloader.", Margin = new Thickness(0, 14, 0, 0) });
        var program = new Button { Content = "Open board programmer…", HorizontalAlignment = HorizontalAlignment.Left };
        controls.Children.Add(program);
        var launch = new Button { Content = "Launch installed HWAutoClick", HorizontalAlignment = HorizontalAlignment.Left };
        controls.Children.Add(launch); panel.Children.Add(controls); panel.Children.Add(status);
        Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        install.Click += async (_, _) => await Work(async () =>
        {
            if (ApplicationRunning()) throw new IOException("Exit HWAutoClick from its tray menu before installing/upgrading.");
            string source = await GetPayload();
            string? backup = await Task.Run(() => SetupFiles.Install(source, InstallPath));
            string shortcutStatus = "Start menu shortcut created.";
            try
            {
                var type = Type.GetTypeFromProgID("WScript.Shell") ?? throw new IOException("Windows shortcut service unavailable.");
                dynamic shell = Activator.CreateInstance(type)!;
                string menu = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                Directory.CreateDirectory(menu);
                dynamic link = shell.CreateShortcut(Path.Combine(menu, "HWAutoClick.lnk"));
                link.TargetPath = Path.Combine(InstallPath, "HWAutoClick.exe"); link.WorkingDirectory = InstallPath; link.Save();
            }
            catch (Exception e) { shortcutStatus = "Installed, but shortcut creation failed: " + e.Message; }
            status.Text = $"Installed to {InstallPath}. {shortcutStatus}" + (backup is null ? "" : $"\nPrevious application files preserved at {backup}.");
        });
        program.Click += async (_, _) => await Work(async () =>
        {
            if (ApplicationRunning()) throw new IOException("Exit HWAutoClick from its tray menu before programming with setup.");
            string source = await GetPayload();
            new BoardProgrammerWindow(source) { Owner = this }.ShowDialog();
            status.Text = "Board programmer closed. Use Launch after a successful upload, then Refresh and Connect / pair selected in the app.";
        });
        launch.Click += (_, _) =>
        {
            string exe = Path.Combine(InstallPath, "HWAutoClick.exe");
            if (!File.Exists(exe)) { status.Text = "Install HWAutoClick first."; return; }
            try { Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true, WorkingDirectory = InstallPath }); }
            catch (Exception e) { status.Text = "Launch failed: " + e.Message; }
        };
        Closing += (_, e) =>
        {
            if (busy) { e.Cancel = true; return; }
            if (payload?.IsCompletedSuccessfully == true)
                try { Directory.Delete(payload.Result, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        };
    }
    private async Task Work(Func<Task> action)
    {
        busy = true; controls.IsEnabled = false; status.Text = "Preparing bundled software and firmware…";
        try { await action(); }
        catch (Exception e) { status.Text = "Setup could not complete: " + e.Message; }
        finally { busy = false; controls.IsEnabled = true; }
    }
    private Task<string> GetPayload() => payload ??= Task.Run(() =>
    {
        string path = Path.Combine(Path.GetTempPath(), "HWAutoClick-setup-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        try
        {
            using Stream zip = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResource) ?? throw new IOException("Installer payload missing. Use the all-in-one setup EXE.");
            SetupFiles.Extract(zip, path);
            // Reuse this self-contained EXE as the installed app; avoid bundling two runtimes.
            File.Copy(Environment.ProcessPath ?? throw new IOException("Could not locate setup executable."), Path.Combine(path, "HWAutoClick.exe"));
            BoardProgramming.VerifyPackage(path); return path;
        }
        catch { Directory.Delete(path, true); throw; }
    });
    internal static bool ApplicationRunning() => Process.GetProcessesByName("HWAutoClick").Any(p =>
    {
        using (p) return p.Id != Environment.ProcessId;
    });
}
