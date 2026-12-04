using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class InputMonitorWindow : Window
{
    public InputMonitorWindow(InputMonitor monitor)
    {
        SetResourceReference(StyleProperty, typeof(Window));
        Title = "HWAutoClick · Raw Input / Logitech HID monitor"; Width = 1000; Height = 600; MinWidth = 650; MinHeight = 400;
        var panel = new DockPanel { Margin = new Thickness(20) };
        var help = new StackPanel(); DockPanel.SetDock(help, Dock.Top);
        help.Children.Add(new TextBlock { Text = "Press G6/G7 and inspect what Windows receives", FontSize = 22, FontWeight = FontWeights.SemiBold });
        help.Children.Add(new TextBlock { Margin = new Thickness(0, 8, 0, 8), Text = "Raw Input exposes standard mouse buttons, not every Logitech G-button. If nothing appears, assign that button to Back/Forward (X1/X2) or an unused keyboard key in G HUB. F13–F24 and navigation-key down/up events appear here. Verify down on press and up on release for hold-to-repeat. Normal mouse input is not blocked." });
        help.Children.Add(new TextBlock { Margin = new Thickness(0, 0, 0, 8), Text = "Also shows driver-delivered Logitech HID reports, usage IDs, and report lengths. Record trigger recognizes the supplied C547 G6 profile (11 01 0C 00 / 02 00). Other proprietary reports, including G7, need separate captures. No custom driver, firmware access, or HID++ writes are used. Capture is bounded and kept in memory only." });
        var buttons = new WrapPanel();
        var start = new Button { Content = "Restart capture" }; start.Click += (_, _) => monitor.Start(); buttons.Children.Add(start);
        var pause = new Button { Content = "Pause capture" }; pause.Click += (_, _) => monitor.Pause(); buttons.Children.Add(pause);
        var clear = new Button { Content = "Clear" }; clear.Click += (_, _) => monitor.Clear(); buttons.Children.Add(clear);
        help.Children.Add(buttons); panel.Children.Add(help);
        var text = new TextBox { IsReadOnly = true, FontFamily = new FontFamily("Consolas"), Foreground = Brushes.Black, FontSize = 12,
            TextWrapping = TextWrapping.NoWrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto };
        panel.Children.Add(text); Content = panel;
        var refresh = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(150) };
        string previous = "";
        refresh.Tick += (_, _) => { string snapshot = monitor.Snapshot(); if (snapshot != previous) { previous = snapshot; text.Text = snapshot; text.ScrollToEnd(); } };
        Closed += (_, _) => { refresh.Stop(); monitor.Pause(); monitor.Clear(); };
        monitor.Start(); refresh.Start();
    }
}
