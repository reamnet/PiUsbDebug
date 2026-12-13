using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed partial class BoardLedWindow : Window
{
    private readonly SerialConnection connection;
    private readonly uint boardId;
    private bool closed;
    private sealed record Choice<T>(T Value, string Name);

    public BoardLedWindow(SerialConnection connection, uint boardId, BoardLedSettings settings)
    {
        InitializeComponent();
        this.connection = connection;
        this.boardId = boardId;
        Mode.ItemsSource = new Choice<BoardLedMode>[] { new(BoardLedMode.Basic, "Basic"), new(BoardLedMode.Silent, "Silent"), new(BoardLedMode.Custom, "Custom") };
        var behaviors = new Choice<BoardLedBehavior>[]
        {
            new(BoardLedBehavior.Off, "Off"), new(BoardLedBehavior.UsbActivity, "USB activity"),
            new(BoardLedBehavior.Connected, "Controller connected"), new(BoardLedBehavior.Armed, "Board armed"),
            new(BoardLedBehavior.OutputActivity, "Output activity"), new(BoardLedBehavior.On, "Always on"), new(BoardLedBehavior.Blink, "Slow blink")
        };
        Rx.ItemsSource = behaviors;
        Tx.ItemsSource = behaviors;
        Mode.SelectedValue = settings.Mode;
        Rx.SelectedValue = settings.Rx;
        Tx.SelectedValue = settings.Tx;
        Pulse.Text = settings.PulseMs.ToString();
        Closed += (_, _) => closed = true;
    }

    private void ModeChanged(object sender, SelectionChangedEventArgs e)
    {
        if (Mode?.SelectedValue is not BoardLedMode mode || CustomControls is null) return;
        CustomControls.IsEnabled = mode == BoardLedMode.Custom;
        ModeHelp.Text = mode switch
        {
            BoardLedMode.Basic => "Show the normal USB activity on both indicators.",
            BoardLedMode.Silent => "Keep both programmable indicators off.",
            _ => "Choose a behavior for each indicator."
        };
    }

    private async void ApplyClick(object sender, RoutedEventArgs e)
    {
        if (Mode.SelectedValue is not BoardLedMode mode || Rx.SelectedValue is not BoardLedBehavior rx ||
            Tx.SelectedValue is not BoardLedBehavior tx ||
            !int.TryParse(Pulse.Text, out int pulse) || pulse is < BoardLedSettings.MinimumPulseMs or > BoardLedSettings.MaximumPulseMs)
        { Status.Text = "Choose LED behaviors and a pulse from 20–250 ms."; return; }

        var desired = new BoardLedSettings(mode, rx, tx, pulse);
        bool available() => connection.Connected && connection.Identity?.Id == boardId && connection.LedSettings is not null;
        if (!available()) { Status.Text = "The board disconnected. Reopen this window after reconnecting."; return; }
        if (connection.LedSettings == desired) { Status.Text = "These settings are already saved on the board."; return; }
        if (!connection.TrySend(desired.ToCommand())) { Status.Text = "Could not queue the LED update."; return; }

        ApplyButton.IsEnabled = false;
        Status.Text = "Waiting for the board to confirm the settings…";
        try
        {
            var elapsed = Stopwatch.StartNew();
            while (!closed && available() && elapsed.Elapsed < TimeSpan.FromSeconds(2))
            {
                if (connection.LedSettings == desired) { Status.Text = $"{mode} mode saved on the board."; return; }
                await Task.Delay(50);
            }
            if (!closed) Status.Text = "The board did not confirm the update. Reconnect before trying again.";
        }
        finally { if (!closed) ApplyButton.IsEnabled = true; }
    }
}
