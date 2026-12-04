using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class InputMonitorWindow : Window
{
    private readonly InputMonitor monitor;
    private readonly Button record = new() { Content = "Record trigger" };
    private readonly Button recordHid = new() { Content = "Capture HID trigger" };
    private readonly TextBlock recordingStatus = new() { Margin = new Thickness(0, 4, 0, 8) };

    public InputMonitorWindow(InputMonitor monitor, Action<bool> toggleRecording)
    {
        this.monitor = monitor;
        SetResourceReference(StyleProperty, typeof(Window));
        Title = "HWAutoClick · Raw Input / Logitech HID monitor"; Width = 1000; Height = 600; MinWidth = 650; MinHeight = 400;
        var panel = new DockPanel { Margin = new Thickness(20) };
        var help = new StackPanel(); DockPanel.SetDock(help, Dock.Top);
        help.Children.Add(new TextBlock { Text = "Hardware input monitor", FontSize = 22, FontWeight = FontWeights.SemiBold });
        help.Children.Add(new TextBlock
        {
            Margin = new Thickness(0, 8, 0, 8),
            Text = "Record a key, mouse button, wheel direction, or supported Logitech HID trigger. Use Capture HID trigger for native G6 when G HUB also sends a keystroke."
        });
        var buttons = new WrapPanel();
        record.Click += (_, _) => toggleRecording(false);
        buttons.Children.Add(record);
        recordHid.Click += (_, _) => toggleRecording(true);
        buttons.Children.Add(recordHid);
        var start = new Button { Content = "Restart capture" }; start.Click += (_, _) => monitor.Start(); buttons.Children.Add(start);
        var pause = new Button { Content = "Pause capture" }; pause.Click += (_, _) => monitor.Pause(); buttons.Children.Add(pause);
        var clear = new Button { Content = "Clear" }; clear.Click += (_, _) => monitor.Clear(); buttons.Children.Add(clear);
        var allKeys = new CheckBox { Content = "Show all keyboard keys" };
        allKeys.Checked += (_, _) => monitor.ShowAllKeys = true;
        allKeys.Unchecked += (_, _) => monitor.ShowAllKeys = false;
        buttons.Children.Add(allKeys);
        help.Children.Add(buttons);
        recordingStatus.SetResourceReference(ForegroundProperty, "Accent");
        recordingStatus.Visibility = Visibility.Collapsed;
        help.Children.Add(recordingStatus);
        panel.Children.Add(help);
        var text = new TextBox { IsReadOnly = true, FontFamily = new FontFamily("Consolas"), Foreground = Brushes.Black, FontSize = 12,
            TextWrapping = TextWrapping.NoWrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto };
        panel.Children.Add(text); Content = panel;
        var refresh = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(150) };
        string previous = "";
        refresh.Tick += (_, _) => { string snapshot = monitor.Snapshot(); if (snapshot != previous) { previous = snapshot; text.Text = snapshot; text.ScrollToEnd(); } };
        Closed += (_, _) => { refresh.Stop(); monitor.Pause(); monitor.ShowAllKeys = false; monitor.Clear(); };
        monitor.Start(); refresh.Start();
    }

    public void ResumeCapture()
    {
        if (!monitor.IsCapturing) monitor.Start();
    }

    public void SetRecording(bool? hidOnly, string message)
    {
        record.Content = hidOnly == false ? "Cancel recording" : "Record trigger";
        recordHid.Content = hidOnly == true ? "Cancel HID capture" : "Capture HID trigger";
        recordingStatus.Text = message;
        recordingStatus.Visibility = message.Length == 0 ? Visibility.Collapsed : Visibility.Visible;
    }
}
