using System.Diagnostics;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed partial class CpsTestWindow : Window
{
    private static readonly MouseButton[] Buttons = [MouseButton.Left, MouseButton.Right, MouseButton.Middle, MouseButton.XButton1, MouseButton.XButton2];
    private readonly Stopwatch clock = new();
    private readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromMilliseconds(100) };
    private CpsMeasurement? measurement;
    private MouseButton button;
    private bool armed;

    public CpsTestWindow()
    {
        InitializeComponent();
        timer.Tick += (_, _) => UpdateReading();
        Closed += (_, _) => timer.Stop();
    }

    private void ArmClick(object sender, RoutedEventArgs e)
    {
        if (armed)
        {
            Finish();
            return;
        }
        int seconds = int.Parse((string)((ComboBoxItem)Duration.SelectedItem).Tag, CultureInfo.InvariantCulture);
        measurement = new(TimeSpan.FromSeconds(seconds));
        button = Buttons[TestButton.SelectedIndex];
        clock.Reset();
        armed = true;
        Duration.IsEnabled = TestButton.IsEnabled = CopyButton.IsEnabled = false;
        ArmButton.Content = "Stop test";
        Summary.Text = Status.Text = "";
        TargetText.Text = "First click starts the clock";
    }

    private void ClickTarget(object sender, MouseButtonEventArgs e)
    {
        if (!armed || measurement is null || e.ChangedButton != button) return;
        e.Handled = true;
        if (!clock.IsRunning)
        {
            clock.Start();
            timer.Start();
        }
        measurement.Click(clock.Elapsed);
        UpdateReading();
    }

    private void UpdateReading()
    {
        if (!armed || measurement is null) return;
        TimeSpan elapsed = clock.Elapsed;
        if (elapsed >= measurement.Duration)
        {
            Finish();
            return;
        }
        TargetText.Text = elapsed.TotalSeconds >= 0.25 ? $"{measurement.Average(elapsed):0.00} average CPS" : "Measuring clicks…";
        Summary.Text = $"{measurement.Clicks} clicks   ·   {measurement.Recent(elapsed)} in last second   ·   {(measurement.Duration - elapsed).TotalSeconds:0.0}s left";
    }

    private void Finish()
    {
        armed = false;
        clock.Stop();
        timer.Stop();
        Duration.IsEnabled = TestButton.IsEnabled = true;
        CopyButton.IsEnabled = measurement is { Clicks: > 0 };
        ArmButton.Content = "Start test";
        if (measurement is null || measurement.Clicks == 0)
        {
            TargetText.Text = "Click Start test to arm";
            Summary.Text = "";
            return;
        }
        TargetText.Text = $"{measurement.Average(clock.Elapsed):0.00} average CPS";
        Summary.Text = $"{measurement.Clicks} clicks   ·   Peak {measurement.Peak} in one second";
    }

    private void CopyClick(object sender, RoutedEventArgs e)
    {
        if (measurement is null) return;
        double seconds = Math.Min(clock.Elapsed.TotalSeconds, measurement.Duration.TotalSeconds);
        try
        {
            Clipboard.SetText($"HWAC CPS test\n{button} · {measurement.Clicks} clicks in {seconds:0.00}s · {measurement.Average(clock.Elapsed):0.00} average CPS · peak {measurement.Peak} clicks in one second");
            Status.Text = "Result copied.";
        }
        catch (System.Runtime.InteropServices.ExternalException) { Status.Text = "Clipboard is busy. Try Copy result again."; }
    }
}
