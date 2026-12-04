using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace HWAutoClick.Windows;

internal sealed class BoardProgrammerWindow : Window
{
    private readonly string root;
    private readonly ComboBox ports = new() { DisplayMemberPath = "Display", MinWidth = 380 };
    private readonly CheckBox manual = new() { Content = "Already in bootloader mode (manual reset / recovery)" };
    private readonly CheckBox confirm = new() { Content = "I selected the intended 5V/16MHz ATmega32U4 board. Replace its sketch with HWAutoClick firmware." };
    private readonly TextBox output = new() { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, Height = 220, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Foreground = Brushes.Black };
    private readonly StackPanel controls = new();
    private bool busy;
    public BoardProgrammerWindow(string packageRoot)
    {
        root = packageRoot;
        SetResourceReference(StyleProperty, typeof(Window));
        Title = "HWAutoClick · Board programmer"; Width = 800; Height = 620; MinWidth = 620; MinHeight = 500;
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(new TextBlock { Text = "Program a Pro Micro", FontSize = 24, FontWeight = FontWeights.SemiBold });
        panel.Children.Add(new TextBlock { Margin = new Thickness(0, 10, 0, 10), Text = "For 5V/16MHz ATmega32U4 boards with a working Caterina bootloader. Close Arduino Serial Monitor and other serial tools; connect only the board you intend to program. No Arduino IDE or .NET installation is needed." });
        controls.Children.Add(new TextBlock { Text = "1. Select the board's current application COM port, or its bootloader COM port for manual recovery." });
        var row = new WrapPanel(); row.Children.Add(ports);
        var refresh = new Button { Content = "Refresh ports" }; refresh.Click += (_, _) => Refresh(); row.Children.Add(refresh); controls.Children.Add(row);
        controls.Children.Add(manual);
        controls.Children.Add(new TextBlock { Text = "Automatic mode resets the selected board at 1200 baud and follows a matching bootloader port. For an unknown clone or a board already in its bootloader, check manual mode, double-tap reset if needed, Refresh, select the temporary COM port, and Flash promptly." });
        controls.Children.Add(confirm);
        var flash = new Button { Content = "Flash bundled firmware", HorizontalAlignment = HorizontalAlignment.Left };
        controls.Children.Add(flash); panel.Children.Add(controls);
        panel.Children.Add(new TextBlock { Text = "Flashing replaces the current sketch. The upload verifies the chip signature and written flash; it does not program EEPROM, fuses, or the bootloader. Keep USB connected until it finishes.", Margin = new Thickness(0, 8, 0, 8) });
        panel.Children.Add(output);
        var guide = new Button { Content = "Open firmware / recovery guide", HorizontalAlignment = HorizontalAlignment.Left };
        guide.Click += (_, _) => Process.Start(new ProcessStartInfo("notepad.exe") { ArgumentList = { Path.Combine(root, "docs", "firmware-setup.md") } });
        panel.Children.Add(guide); Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        ports.SelectionChanged += (_, _) => confirm.IsChecked = false;
        manual.Click += (_, _) => confirm.IsChecked = false;
        Closing += (_, e) => { if (busy) { e.Cancel = true; Log("Wait for programming and verification to finish before closing."); } };
        flash.Click += async (_, _) =>
        {
            if (ports.SelectedItem is not SerialDevice port || confirm.IsChecked != true)
            { Log("Select a COM port and confirm the board type and replacement before flashing."); return; }
            if (SetupWindow.ApplicationRunning()) { Log("Exit the other HWAutoClick instance from its tray menu first, then retry."); return; }
            busy = true; controls.IsEnabled = false; output.Clear();
            try { await BoardFlasher.Flash(root, port, manual.IsChecked == true, Log); }
            catch (Exception e) { Log("UPLOAD NOT CONFIRMED: " + e.Message); }
            finally { busy = false; controls.IsEnabled = true; confirm.IsChecked = false; }
        };
        Refresh();
    }
    private void Refresh()
    {
        string? previous = (ports.SelectedItem as SerialDevice)?.Port;
        try
        {
            var available = SerialDevices.Enumerate(); ports.ItemsSource = available;
            ports.SelectedItem = available.FirstOrDefault(p => p.Port == previous);
            confirm.IsChecked = false;
            if (available.Length == 0) Log("No serial ports found. Check the data cable or enter the board's factory bootloader using reset.");
        }
        catch (Exception e) { Log("Port enumeration failed: " + e.Message); }
    }
    private void Log(string message)
    {
        if (!Dispatcher.CheckAccess()) { Dispatcher.BeginInvoke(() => Log(message)); return; }
        output.AppendText(message + Environment.NewLine); output.ScrollToEnd();
    }
}
