using System.Windows;
namespace HWAutoClick.Windows;
public partial class App : Application
{
    private Mutex? mutex;
    private EventWaitHandle? showEvent;
    private RegisteredWaitHandle? showWait;
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        string? executable = System.IO.Path.GetFileNameWithoutExtension(Environment.ProcessPath);
        if (System.Reflection.Assembly.GetExecutingAssembly().GetManifestResourceNames().Contains(SetupWindow.PayloadResource) &&
            (e.Args.Contains("--setup") || executable?.StartsWith("HWAC-Setup", StringComparison.OrdinalIgnoreCase) == true ||
             executable?.StartsWith("HWAutoClick-Setup", StringComparison.OrdinalIgnoreCase) == true ||
             !System.IO.File.Exists(System.IO.Path.Combine(AppContext.BaseDirectory, "programmer", "manifest.json"))))
        {
            mutex = new Mutex(true, @"Local\HWAutoClick.Setup", out bool firstSetup);
            if (!firstSetup) { MessageBox.Show("HWAC setup is already open.", "Setup"); Shutdown(); return; }
            var setup = new SetupWindow(); MainWindow = setup;
            setup.Closed += (_, _) => Shutdown(); setup.Show(); return;
        }
        mutex = new Mutex(true, @"Local\HWAutoClick.SingleInstance", out bool first);
        showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\HWAutoClick.Show");
        if (!first) { showEvent.Set(); Shutdown(); return; }
        try
        {
            var window = new MainWindow(e.Args.Contains("--startup"));
            MainWindow = window;
            showWait = ThreadPool.RegisterWaitForSingleObject(showEvent, (_, _) => Dispatcher.BeginInvoke(window.OpenSettings), null, Timeout.Infinite, false);
            window.Show();
            if (window.StartHidden) window.Hide();
        }
        catch (Exception ex) { MessageBox.Show($"HWAC could not start: {ex.Message}", "Startup problem"); Shutdown(1); }
    }
    protected override void OnExit(ExitEventArgs e)
    {
        (MainWindow as MainWindow)?.ShutdownServices();
        showWait?.Unregister(null); showEvent?.Dispose(); mutex?.Dispose(); base.OnExit(e);
    }
}
