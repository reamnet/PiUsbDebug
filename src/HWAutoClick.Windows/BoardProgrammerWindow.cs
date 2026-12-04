using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;

namespace HWAutoClick.Windows;

internal sealed class BoardProgrammerWindow : Window
{
    private readonly string root;
    private readonly ComboBox ports = new() { DisplayMemberPath = "Display", Width = 310, Foreground = Brushes.Black };
    private readonly CheckBox confirm = new() { Content = "I connected only the intended 5V/16MHz Pro Micro and want to replace its sketch." };
    private readonly Button upgrade = new() { Content = "Upgrade firmware" };
    private readonly Button wait = new() { Content = "Wait for double-reset" };
    private readonly Button usePort = new() { Content = "Flash selected bootloader port" };
    private readonly Button cancel = new() { Content = "Cancel waiting", Visibility = Visibility.Collapsed };
    private readonly TextBlock status = new() { Margin = new Thickness(0, 0, 0, 8) };
    private readonly TextBox output = new()
    {
        IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, Height = 175,
        VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Foreground = Brushes.Black
    };
    private readonly Expander details;
    private readonly StackPanel controls = new();
    private CancellationTokenSource? waiting;
    private bool busy;

    public bool FirmwareVerified { get; private set; }

    public BoardProgrammerWindow(string packageRoot)
    {
        root = packageRoot;
        SetResourceReference(StyleProperty, typeof(Window));
        Title = "HWAutoClick · Firmware upgrade";
        SizeToContent = SizeToContent.Height;
        Width = 730; MinWidth = 560; MaxHeight = SystemParameters.WorkArea.Height;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;

        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(new TextBlock { Text = "Upgrade Pro Micro firmware", FontSize = 25, FontWeight = FontWeights.SemiBold });
        panel.Children.Add(new TextBlock
        {
            Text = "For 5V/16MHz ATmega32U4 boards with Caterina. Close any other app using the board’s serial port.",
            Style = (Style)FindResource("SupportingText"), Margin = new Thickness(0, 5, 0, 16)
        });

        var target = new StackPanel();
        var portLabel = new Label { Content = "_Board port", Target = ports };
        portLabel.SetResourceReference(ForegroundProperty, "Text");
        target.Children.Add(portLabel);
        var row = new WrapPanel();
        var refresh = new Button { Content = "Refresh ports" };
        row.Children.Add(ports);
        row.Children.Add(refresh);
        target.Children.Add(row);
        target.Children.Add(confirm);
        upgrade.SetResourceReference(StyleProperty, "PrimaryButton");
        var actions = new WrapPanel();
        actions.Children.Add(upgrade);
        actions.Children.Add(wait);
        target.Children.Add(actions);
        target.Children.Add(new TextBlock
        {
            Text = "Use Wait for double-reset if the port is missing or automatic reset fails. Reset only after the prompt.",
            Style = (Style)FindResource("SupportingText")
        });
        controls.Children.Add(new Border { Child = target, Style = (Style)FindResource("Card") });

        var customization = new StackPanel { Margin = new Thickness(0, 6, 0, 6) };
        customization.Children.Add(new TextBlock
        {
            Text = "For a custom bootloader USB identity, select its live bootloader COM port before flashing.",
            Style = (Style)FindResource("SupportingText")
        });
        customization.Children.Add(usePort);
        usePort.HorizontalAlignment = HorizontalAlignment.Left;
        controls.Children.Add(new Expander { Foreground = (Brush)FindResource("Text"), Header = "Advanced port selection", Content = customization, Margin = new Thickness(0, 0, 0, 12) });
        panel.Children.Add(controls);
        status.SetResourceReference(ForegroundProperty, "Muted");
        AutomationProperties.SetLiveSetting(status, AutomationLiveSetting.Polite);
        panel.Children.Add(status);
        cancel.HorizontalAlignment = HorizontalAlignment.Left;
        panel.Children.Add(cancel);
        details = new Expander { Foreground = (Brush)FindResource("Text"), Header = "Programmer log", Content = output };
        panel.Children.Add(details);
        Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };

        refresh.Click += (_, _) => Refresh();
        ports.SelectionChanged += (_, _) => { confirm.IsChecked = false; UpdateButtons(); };
        confirm.Click += (_, _) => UpdateButtons();
        upgrade.Click += async (_, _) => await RunUpgrade(UpgradeMode.Automatic);
        wait.Click += async (_, _) => await RunUpgrade(UpgradeMode.WaitForReset);
        usePort.Click += async (_, _) => await RunUpgrade(UpgradeMode.SelectedBootloader);
        cancel.Click += (_, _) => waiting?.Cancel();
        Closing += (_, e) => { if (busy) e.Cancel = true; };
        Refresh();
    }

    private async Task RunUpgrade(UpgradeMode mode)
    {
        if (confirm.IsChecked != true || busy) return;
        if (SetupWindow.ApplicationRunning())
        {
            SetStatus("Exit the other HWAutoClick instance from its tray menu, then retry.", false, "Warning");
            return;
        }

        var selected = ports.SelectedItem as SerialDevice;
        using var cancellation = new CancellationTokenSource();
        waiting = cancellation;
        FirmwareVerified = false;
        busy = true;
        controls.IsEnabled = false;
        output.Clear();
        details.IsExpanded = false;
        SetStatus("Checking the bundled firmware and programmer…", false);
        try
        {
            await Task.Run(() => BoardFlasher.Flash(root, selected, mode, cancellation.Token,
                (message, canCancel) => Dispatcher.Invoke(() => SetStatus(message, canCancel)), Log));
            FirmwareVerified = true;
            status.SetResourceReference(ForegroundProperty, "Success");
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
            SetStatus("Stopped waiting for the bootloader.", false, "Muted");
        }
        catch (Exception e)
        {
            Log(e.GetBaseException().Message);
            details.IsExpanded = true;
            SetStatus("Upload not confirmed. " + e.Message, false, "Warning");
        }
        finally
        {
            busy = false;
            waiting = null;
            controls.IsEnabled = true;
            confirm.IsChecked = false;
            UpdateButtons();
        }
    }

    private void Refresh()
    {
        string? previous = (ports.SelectedItem as SerialDevice)?.Port;
        try
        {
            var available = SerialDevices.Enumerate(includeUsbLocation: true);
            ports.ItemsSource = available;
            ports.SelectedItem = available.FirstOrDefault(p => p.Port == previous);
            confirm.IsChecked = false;
            SetStatus(available.Length == 0
                ? "No COM ports found. Use Wait for double-reset to catch the bootloader."
                : "Select the board’s current port, or wait for its bootloader.", false, "Muted");
        }
        catch (Exception e) { SetStatus($"Port enumeration failed: {e.Message}", false, "Warning"); }
        UpdateButtons();
    }

    private void UpdateButtons()
    {
        bool confirmed = confirm.IsChecked == true;
        wait.IsEnabled = confirmed;
        upgrade.IsEnabled = usePort.IsEnabled = confirmed && ports.SelectedItem is SerialDevice;
    }

    private void SetStatus(string message, bool canCancel, string color = "Accent")
    {
        status.Text = message;
        status.SetResourceReference(ForegroundProperty, color);
        cancel.Visibility = canCancel ? Visibility.Visible : Visibility.Collapsed;
    }

    private void Log(string message)
    {
        if (!Dispatcher.CheckAccess()) { Dispatcher.BeginInvoke(() => Log(message)); return; }
        output.AppendText(message + Environment.NewLine);
        output.ScrollToEnd();
    }
}
