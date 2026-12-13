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

    private readonly TextBlock copyStatus = new() { TextWrapping = TextWrapping.Wrap, Visibility = Visibility.Collapsed };
    private int copyGeneration;
    private int? pressed, released;

    public InputMonitorWindow(InputMonitor monitor, Action<bool> toggleRecording)
    {
        this.monitor = monitor;
        SetResourceReference(StyleProperty, typeof(Window));
        Title = "HWAC · Raw Input / Logitech HID monitor"; Width = 1000; Height = 600; MinWidth = 650; MinHeight = 400;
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
        var copy = new Button { Content = "Copy click HID info", ToolTip = "Click with the mouse whose HID details you want on the clipboard." };
        copy.PreviewMouseLeftButtonDown += (_, e) => { pressed = e.Timestamp; released = null; };
        copy.PreviewMouseLeftButtonUp += (_, e) =>
        {
            released = e.Timestamp;
            // A drag off the button raises no Click. Never reuse that gesture for a keyboard activation.
            Dispatcher.InvokeAsync(() => released = null, DispatcherPriority.Send);
        };
        copy.Click += CopyClickInfo;
        buttons.Children.Add(copy);
        var start = new Button { Content = "Restart capture" }; start.Click += (_, _) => { ResetCopy(); monitor.Start(); }; buttons.Children.Add(start);
        var pause = new Button { Content = "Pause capture" }; pause.Click += (_, _) => { ResetCopy(); monitor.Pause(); }; buttons.Children.Add(pause);
        var clear = new Button { Content = "Clear" }; clear.Click += (_, _) => { ResetCopy(); monitor.Clear(); }; buttons.Children.Add(clear);
        var allKeys = new CheckBox { Content = "Show all keyboard keys" };
        allKeys.Checked += (_, _) => monitor.ShowAllKeys = true;
        allKeys.Unchecked += (_, _) => monitor.ShowAllKeys = false;
        buttons.Children.Add(allKeys);
        help.Children.Add(buttons);
        help.Children.Add(copyStatus);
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
        Closed += (_, _) => { refresh.Stop(); ResetCopy(); monitor.Pause(); monitor.ShowAllKeys = false; monitor.Clear(); };
        monitor.Start(); refresh.Start();
    }

    private void ResetCopy()
    {
        copyGeneration++;
        pressed = released = null;
        copyStatus.Visibility = Visibility.Collapsed;
    }

    private async void CopyClickInfo(object sender, RoutedEventArgs args)
    {
        int generation = ++copyGeneration;
        copyStatus.Visibility = Visibility.Visible;
        if (!monitor.IsCapturing) { copyStatus.Text = "Restart capture before copying mouse details."; return; }
        if (pressed is not int down || released is not int up)
        {
            copyStatus.Text = "Use the mouse you want to inspect to click this button.";
            return;
        }
        pressed = released = null;
        bool swapped = System.Windows.Forms.SystemInformation.MouseButtonsSwapped;
        copyStatus.Text = "Reading mouse details…";
        // Raw Input arrives on the hook thread independently of WPF's click event.
        await Task.Delay(50);
        if (generation != copyGeneration) return;
        string? path = monitor.ClickSource(down, up, swapped);
        if (path == null)
        {
            copyStatus.Text = "Couldn’t identify one mouse. Click again using only the mouse you want to inspect.";
            return;
        }
        MouseHidInfo? info;
        try { info = await Task.Run(() => MouseHidInfo.Read(path, swapped)); }
        catch (Exception e) when (e is DllNotFoundException or EntryPointNotFoundException or UnauthorizedAccessException or IOException)
        {
            info = null;
        }
        if (generation != copyGeneration || !monitor.IsCapturing) return;
        if (info == null)
        {
            copyStatus.Text = "Windows couldn’t read HID details for this mouse. Check its connection and try again.";
            return;
        }
        try
        {
            Clipboard.SetText(info.Details);
            copyStatus.Text = "Copied " + info.Summary;
        }
        catch (System.Runtime.InteropServices.ExternalException)
        {
            copyStatus.Text = "The clipboard is busy. Click again to retry.";
        }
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
