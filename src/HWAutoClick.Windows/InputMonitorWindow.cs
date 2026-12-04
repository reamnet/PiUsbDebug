using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class InputMonitorWindow : Window
{
    private readonly InputMonitor monitor;
    private readonly Button record = new() { Content = "Capture HID trigger" };
    private readonly TextBlock recordingStatus = new() { Margin = new Thickness(0, 4, 0, 8) };

    public InputMonitorWindow(InputMonitor monitor, Action toggleHidRecording)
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
            Text = "Inspect raw mouse buttons, spare keyboard keys, and Logitech HID reports exposed by Windows. Use Capture HID trigger to assign the supported C547 G6 report to the selected binding or create one if no row is selected."
        });
        var buttons = new WrapPanel();
        record.Click += (_, _) => toggleHidRecording();
        buttons.Children.Add(record);
        var start = new Button { Content = "Restart capture" }; start.Click += (_, _) => monitor.Start(); buttons.Children.Add(start);
        var pause = new Button { Content = "Pause capture" }; pause.Click += (_, _) => monitor.Pause(); buttons.Children.Add(pause);
        var clear = new Button { Content = "Clear" }; clear.Click += (_, _) => monitor.Clear(); buttons.Children.Add(clear);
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
        Closed += (_, _) => { refresh.Stop(); monitor.Pause(); monitor.Clear(); };
        monitor.Start(); refresh.Start();
    }

    public void ResumeCapture()
    {
        if (!monitor.IsCapturing) monitor.Start();
    }

    public void SetRecording(bool recording, string message)
    {
        record.Content = recording ? "Cancel HID capture" : "Capture HID trigger";
        recordingStatus.Text = message;
        recordingStatus.Visibility = message.Length == 0 ? Visibility.Collapsed : Visibility.Visible;
    }
}
