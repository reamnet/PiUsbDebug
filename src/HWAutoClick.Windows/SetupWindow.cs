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
        Title = "HWAutoClick Setup";
        Width = 700; Height = 635; MinWidth = 540; MinHeight = 480;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        SetResourceReference(StyleProperty, typeof(Window));
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(new TextBlock { Text = "HWAutoClick Setup", FontSize = 28, FontWeight = FontWeights.SemiBold });
        var intro = new TextBlock { Text = "Install the Windows controller or program a Pro Micro. Setup works offline.", Margin = new Thickness(0, 6, 0, 18) };
        intro.SetResourceReference(ForegroundProperty, "Muted");
        panel.Children.Add(intro);

        var installSection = new StackPanel();
        var installTitle = new TextBlock { Text = "Install for this user", Style = (Style)FindResource("SectionTitle") };
        installSection.Children.Add(installTitle);
        installSection.Children.Add(new TextBlock { Text = InstallPath, Style = (Style)FindResource("SupportingText") });
        installSection.Children.Add(new TextBlock { Text = "Setup adds a Start menu shortcut and keeps your saved settings.", Style = (Style)FindResource("SupportingText") });
        var desktopShortcut = new CheckBox { Content = "Create a desktop shortcut" };
        installSection.Children.Add(desktopShortcut);
        var installActions = new WrapPanel();
        var install = new Button { Content = "Install / update HWAutoClick", Style = (Style)FindResource("PrimaryButton") };
        var launch = new Button { Content = "Launch installed app", IsEnabled = File.Exists(Path.Combine(InstallPath, "HWAutoClick.exe")) };
        installActions.Children.Add(install);
        installActions.Children.Add(launch);
        installSection.Children.Add(installActions);
        controls.Children.Add(new Border { Child = installSection, Style = (Style)FindResource("Card") });

        var programmerSection = new StackPanel();
        programmerSection.Children.Add(new TextBlock { Text = "Board programmer", Style = (Style)FindResource("SectionTitle") });
        programmerSection.Children.Add(new TextBlock { Text = "For a 5V/16MHz ATmega32U4 Pro Micro with its factory bootloader.", Style = (Style)FindResource("SupportingText") });
        var program = new Button { Content = "Open board programmer…", HorizontalAlignment = HorizontalAlignment.Left };
        programmerSection.Children.Add(program);
        controls.Children.Add(new Border { Child = programmerSection, Style = (Style)FindResource("Card") });
        panel.Children.Add(controls);
        status.SetResourceReference(ForegroundProperty, "Accent");
        System.Windows.Automation.AutomationProperties.SetLiveSetting(status, System.Windows.Automation.AutomationLiveSetting.Polite);
        panel.Children.Add(status);
        Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };

        install.Click += async (_, _) => await Work(async () =>
        {
            if (ApplicationRunning()) throw new IOException("Exit HWAutoClick from its tray menu before installing/upgrading.");
            bool createDesktopShortcut = desktopShortcut.IsChecked == true;
            string source = await GetPayload();
            string? backup = await Task.Run(() => SetupFiles.Install(source, InstallPath));
            launch.IsEnabled = true;
            var shortcutResults = new List<string>
            {
                CreateShortcut(Environment.SpecialFolder.Programs, "Start menu")
            };
            if (createDesktopShortcut)
                shortcutResults.Add(CreateShortcut(Environment.SpecialFolder.DesktopDirectory, "Desktop"));
            status.Text = "HWAutoClick installed. " + string.Join(" ", shortcutResults) +
                (backup is null ? "" : $"\nPrevious application files preserved at {backup}.");
        });
        program.Click += async (_, _) => await Work(async () =>
        {
            if (ApplicationRunning()) throw new IOException("Exit HWAutoClick from its tray menu before programming with setup.");
            string source = await GetPayload();
            var programmer = new BoardProgrammerWindow(source) { Owner = this };
            programmer.ShowDialog();
            status.Text = programmer.FirmwareVerified
                ? "Firmware verified. Launch the controller and connect or pair the board if needed."
                : "Board programmer closed.";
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
    private static string CreateShortcut(Environment.SpecialFolder location, string label)
    {
        try
        {
            string folder = Environment.GetFolderPath(location);
            if (string.IsNullOrEmpty(folder)) throw new IOException($"The {label} folder is unavailable.");
            Directory.CreateDirectory(folder);
            var type = Type.GetTypeFromProgID("WScript.Shell") ?? throw new IOException("Windows shortcut service unavailable.");
            dynamic shell = Activator.CreateInstance(type)!;
            dynamic link = shell.CreateShortcut(Path.Combine(folder, "HWAutoClick.lnk"));
            link.TargetPath = Path.Combine(InstallPath, "HWAutoClick.exe");
            link.WorkingDirectory = InstallPath;
            link.Save();
            return $"{label} shortcut created.";
        }
        catch (Exception e) { return $"{label} shortcut could not be created: {e.Message}"; }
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
