using System.Collections.ObjectModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using HWAutoClick.Core;
using KeyBinding = HWAutoClick.Core.KeyBinding;

namespace HWAutoClick.Windows;

internal sealed partial class MacroEditorWindow : Window
{
    private readonly ObservableCollection<MacroStep> steps;
    private readonly KeyboardHook hook;
    private readonly BindingEngine engine;
    private readonly Func<long> newRequestId;
    private readonly Action<int> ensureTriggerChoice;
    private readonly Func<int, string> triggerName;
    private long? recording;
    private bool hidOnly;
    private CancellationTokenSource? preview;

    public int Trigger { get; private set; }
    public KeyboardMacro Result { get; private set; } = new();

    public MacroEditorWindow(KeyBinding binding, IEnumerable<MainWindow.KeyChoice> triggers, KeyboardHook hook, BindingEngine engine,
        Func<long> newRequestId, Action<int> ensureTriggerChoice, Func<int, string> triggerName)
    {
        InitializeComponent();
        this.hook = hook;
        this.engine = engine;
        this.newRequestId = newRequestId;
        this.ensureTriggerChoice = ensureTriggerChoice;
        this.triggerName = triggerName;
        var draft = binding.Macro?.Copy() ?? new KeyboardMacro { Steps = [new()] };
        steps = new(draft.Steps);
        StepsGrid.ItemsSource = steps;
        var outputKeys = Enumerable.Range(1, 254).Where(KeyboardMacro.IsOutputKey)
            .Select(code => new MainWindow.KeyChoice(code, KeyInterop.KeyFromVirtualKey(code).ToString()))
            .Where(choice => choice.Name != nameof(Key.None)).ToList();
        outputKeys.Add(new(KeyboardMacro.NumpadEnter, "Numpad Enter"));
        foreach (int code in steps.Select(step => step.Key).Distinct())
            if (!outputKeys.Any(choice => choice.Code == code)) outputKeys.Add(new(code, $"Keyboard VK 0x{code:X2}"));
        OutputKeyColumn.ItemsSource = outputKeys.OrderBy(choice => choice.Name).ToArray();
        TriggerBox.ItemsSource = triggers;
        TriggerBox.SelectedValue = binding.Trigger;
        PlaybackBox.SelectedIndex = draft.Playback == MacroPlayback.RepeatWhileHeld ? 1 : 0;
        hook.Recorded += OnRecorded;
        hook.Emergency += OnEmergency;
        Closed += (_, _) =>
        {
            CancelRecording();
            preview?.Cancel();
            hook.Recorded -= OnRecorded;
            hook.Emergency -= OnEmergency;
        };
    }

    private bool CommitSteps()
    {
        if (StepsGrid.CommitEdit(DataGridEditingUnit.Cell, true) && StepsGrid.CommitEdit(DataGridEditingUnit.Row, true)) return true;
        Status.Text = "Enter a whole number for the step delay.";
        return false;
    }

    private void AddClick(object sender, RoutedEventArgs e)
    {
        if (!CommitSteps()) return;
        if (steps.Count >= KeyboardMacro.MaximumSteps) { Status.Text = $"A macro can have up to {KeyboardMacro.MaximumSteps} steps."; return; }
        var step = new MacroStep();
        steps.Add(step);
        StepsGrid.SelectedItem = step;
        StepsGrid.ScrollIntoView(step);
    }

    private void RemoveClick(object sender, RoutedEventArgs e)
    {
        if (!CommitSteps()) return;
        int index = StepsGrid.SelectedIndex;
        if (index >= 0) steps.RemoveAt(index);
    }

    private void MoveUpClick(object sender, RoutedEventArgs e) => Move(-1);
    private void MoveDownClick(object sender, RoutedEventArgs e) => Move(1);
    private void Move(int offset)
    {
        if (!CommitSteps()) return;
        int index = StepsGrid.SelectedIndex;
        int destination = index + offset;
        if (index < 0 || destination < 0 || destination >= steps.Count) return;
        steps.Move(index, destination);
        StepsGrid.SelectedIndex = destination;
        StepsGrid.ScrollIntoView(steps[destination]);
    }

    private void RecordClick(object sender, RoutedEventArgs e) => Record(hid: false);
    private void HidClick(object sender, RoutedEventArgs e) => Record(hid: true);
    private void Record(bool hid)
    {
        if (preview is not null) { Status.Text = "Finish or cancel the preview before recording."; return; }
        if (recording.HasValue && hidOnly == hid)
        {
            CancelRecording();
            Status.Text = "Trigger capture canceled.";
            return;
        }
        if (hid && !hook.MouseInputAvailable) { Status.Text = "Windows Raw Input is unavailable. See Diagnostics."; return; }
        hidOnly = hid;
        recording = newRequestId();
        RecordButton.Content = hid ? "Record trigger" : "Cancel recording";
        HidButton.Content = hid ? "Cancel HID capture" : "Capture HID trigger";
        Status.Text = hid ? "Press and release Logitech G6." : "Press a key or mouse button, or scroll the wheel.";
        hook.RecordNextTrigger(recording.Value, hid);
    }

    private void OnRecorded(long id, int key) => Dispatcher.BeginInvoke(() =>
    {
        if (recording != id) return;
        CancelRecording();
        ensureTriggerChoice(key);
        TriggerBox.SelectedValue = key;
        Status.Text = $"Captured {triggerName(key)}.";
    });

    private void OnEmergency() => Dispatcher.BeginInvoke(() =>
    {
        preview?.Cancel();
        if (!recording.HasValue) return;
        CancelRecording();
        Status.Text = "Emergency stop canceled trigger capture.";
    });

    private void CancelRecording()
    {
        if (!recording.HasValue) return;
        recording = null;
        hook.CancelRecording();
        RecordButton.Content = "Record trigger";
        HidButton.Content = "Capture HID trigger";
    }

    private void SaveClick(object sender, RoutedEventArgs e)
    {
        if (preview is not null) { Status.Text = "Finish or cancel the preview before saving."; return; }
        if (recording.HasValue) { Status.Text = "Finish or cancel trigger capture first."; return; }
        if (TriggerBox.SelectedValue is not int trigger) { Status.Text = "Choose or record a trigger."; return; }
        var macro = ReadMacro(trigger);
        if (macro is null) return;
        Trigger = trigger;
        Result = macro;
        DialogResult = true;
    }

    private KeyboardMacro? ReadMacro(int trigger, bool previewOnce = false)
    {
        if (!CommitSteps()) return null;
        var macro = new KeyboardMacro
        {
            Playback = !previewOnce && PlaybackBox.SelectedIndex == 1 ? MacroPlayback.RepeatWhileHeld : MacroPlayback.OncePerPress,
            Steps = steps.Select(step => step with { }).ToList()
        };
        try { macro.Validate(trigger); }
        catch (InvalidDataException error) { Status.Text = error.Message; return null; }
        return macro;
    }

    private async void PreviewClick(object sender, RoutedEventArgs e)
    {
        if (preview is not null) { preview.Cancel(); return; }
        if (recording.HasValue) { Status.Text = "Finish or cancel trigger capture first."; return; }
        var macro = ReadMacro(0, previewOnce: true);
        if (macro is null) return;

        using var cancellation = new CancellationTokenSource();
        preview = cancellation;
        PreviewButton.Content = "Cancel preview";
        try
        {
            for (int seconds = 3; seconds > 0; seconds--)
            {
                Status.Text = $"Preview in {seconds}s. Focus the target app or press Ctrl+Alt+F12 to cancel.";
                await Task.Delay(1000, cancellation.Token);
            }
            Status.Text = "Playing preview…";
            bool completed = await engine.PreviewMacroAsync(macro, cancellation.Token);
            Status.Text = completed ? "Preview finished." : "Preview stopped. Check Diagnostics if a key was blocked.";
        }
        catch (OperationCanceledException) { Status.Text = "Preview canceled."; }
        finally
        {
            preview = null;
            PreviewButton.Content = "Preview once";
        }
    }
}
