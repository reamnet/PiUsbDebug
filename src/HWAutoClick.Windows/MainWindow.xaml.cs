using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using HWAutoClick.Core;
using MouseAction = HWAutoClick.Core.MouseAction;
using KeyBinding = HWAutoClick.Core.KeyBinding;
using Forms = System.Windows.Forms;
using WinDialogs = Microsoft.Win32;

namespace HWAutoClick.Windows;
public partial class MainWindow : Window
{
    private static readonly string ConfigPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "HWAutoClick", "settings.json");
    private Settings settings = new();
    private readonly Diagnostics log = new();
    private readonly SerialConnection connection;
    private readonly BindingEngine engine;
    private readonly SoftwareKeyboard keyboard;
    private readonly PullDownEngine pullDown;
    private readonly KeyboardHook hook;
    private readonly Forms.NotifyIcon tray;
    private readonly System.Drawing.Icon? appIcon;
    private readonly DispatcherTimer timer;
    private readonly DispatcherTimer f24Timer = new() { Interval = TimeSpan.FromSeconds(1) };
    private int f24Generation, scheduledF24Generation, f24Seconds;
    private bool scheduledBoardF24;
    private bool loading, exiting, firmwareProgramming;
    private bool usbNameChanging;
    private sealed record Recording(long Id, KeyBinding? Binding, bool HidOnly, bool CancelOnMonitorClose);
    private Recording? recording;
    private long nextRecordingId;
    private SerialDevice[] lastDevices = [];
    private InputMonitorWindow? inputMonitorWindow;
    private CpsTestWindow? cpsTestWindow;
    public bool StartHidden => settings.StartMinimized;
    internal sealed record KeyChoice(int Code, string Name);
    private sealed record ActionChoice(MouseAction Value, string Name);
    private static readonly KeyChoice[] KeyboardChoices = Enumerable.Range(1, 254).Where(Settings.IsKeyboardTrigger)
        .Select(v => new KeyChoice(v, KeyInterop.KeyFromVirtualKey(v).ToString()))
        .Where(k => k.Name != nameof(Key.None)).OrderBy(k => k.Name).ToArray();
    private readonly ObservableCollection<KeyChoice> keys = new(KeyboardChoices
        .Concat(MouseButtonTriggers.Buttons.Concat(MouseButtonTriggers.Wheels).Select(button => new KeyChoice(button.Key, $"Mouse {button.Name}")))
        .Append(new KeyChoice(LogitechG6Trigger.KeyCode, LogitechG6Trigger.Name))
        .OrderBy(key => key.Name));
    private string KeyName(int code) => keys.FirstOrDefault(k => k.Code == code)?.Name ??
        (Settings.IsKeyboardTrigger(code) ? $"Keyboard VK 0x{code:X2}" : "None");

    private void EnsureTriggerChoice(int code)
    {
        if (Settings.IsKeyboardTrigger(code) && !keys.Any(k => k.Code == code))
            keys.Add(new(code, KeyName(code)));
    }
    public MainWindow(bool startup)
    {
        InitializeComponent();
        string? problem = null;
        if (File.Exists(ConfigPath))
        {
            try { settings = ConfigStore.Load(ConfigPath); }
            catch (Exception e)
            {
                problem = $"Settings could not be read: {e.Message} Defaults loaded; mappings disabled.";
                try { File.Copy(ConfigPath, ConfigPath + $".invalid-{DateTime.UtcNow:yyyyMMddHHmmssfff}"); }
                catch (Exception backupError) { problem += $" Backup failed: {backupError.Message}"; }
            }
        }
        log.Enabled = settings.DebugLogging;
        connection = new(log);
        connection.Settings(false, settings.DeviceId); // Startup delay applies before discovery.
        keyboard = new(log);
        engine = new(connection, keyboard, new RepeatDelay(log));
        pullDown = new(connection);
        bool enabledAtStartup = settings.Enabled; settings.Enabled = false; pullDown.Configure(settings); settings.Enabled = enabledAtStartup;
        connection.ConnectionLost += () =>
        {
            Interlocked.Increment(ref f24Generation);
            engine.CancelBoardOutput();
            pullDown.CancelBoardOutput();
        };
        hook = new(engine, pullDown, connection.IsBoardMouse, log);
        hook.Emergency += () => { Interlocked.Increment(ref f24Generation); Dispatcher.BeginInvoke(EmergencyStop); };
        hook.PullDownToggled += armed => Dispatcher.BeginInvoke(() =>
        {
            if (exiting) return;
            settings.PullDown.Enabled = armed; PullEnabledBox.IsChecked = armed;
            Notice.Text = armed ? "Pull-down armed. Enable mappings, then press a fresh left+right mouse chord." : "Pull-down off.";
        });
        hook.Recorded += (id, key) => Dispatcher.BeginInvoke(() => CompleteRecording(id, key));
        hook.UseLogitechG6 = settings.Current.Bindings.Any(b => b.Enabled && b.Trigger == LogitechG6Trigger.KeyCode);
        connection.Paired += (id, port) => Dispatcher.BeginInvoke(() =>
        {
            if (exiting) return;
            if (settings.DeviceId == id && settings.LastPort == port) return;
            settings.DeviceId = id; settings.LastPort = port;
            try { ConfigStore.Save(ConfigPath, settings); }
            catch (Exception e) { Notice.Text = e.Message; }
        });
        KeyColumn.ItemsSource = keys;
        ActionColumn.ItemsSource = Enum.GetValues<MouseAction>().Select(a => new ActionChoice(a, a switch
        {
            MouseAction.RepeatLeft => "Auto-click Left (while held)", MouseAction.RepeatRight => "Auto-click Right (while held)",
            MouseAction.SoftwareF24 => "F24 (software)", MouseAction.BoardF24 => "F24 (board)",
            MouseAction.KeyboardMacro => "Keyboard macro", _ => a.ToString()
        })).ToArray();
        PullHotkey.ItemsSource = KeyboardChoices.Where(k => k.Code >= 8).ToArray();
        LoadControls();
        Notice.Text = problem ?? "For a new board, open Firmware setup under Board & F24.";
        if (Environment.ProcessPath is string executable) appIcon = System.Drawing.Icon.ExtractAssociatedIcon(executable);
        tray = new Forms.NotifyIcon { Icon = appIcon ?? System.Drawing.SystemIcons.Application, Text = "HWAC", Visible = true };
        var menu = new Forms.ContextMenuStrip();
        menu.Items.Add("Enable", null, (_, _) => Dispatcher.Invoke(() => SetEnabled(true)));
        menu.Items.Add("Disable", null, (_, _) => Dispatcher.Invoke(() => SetEnabled(false)));
        var profilesMenu = new Forms.ToolStripMenuItem("Profiles");
        menu.Items.Add(profilesMenu);
        menu.Opening += (_, _) => Dispatcher.Invoke(() =>
        {
            foreach (var previous in profilesMenu.DropDownItems.Cast<Forms.ToolStripItem>().ToArray()) previous.Dispose();
            profilesMenu.DropDownItems.Clear();
            for (int index = 0; index < settings.Profiles.Count; index++)
            {
                int profileIndex = index;
                var item = new Forms.ToolStripMenuItem(settings.Profiles[index].Name.Replace("&", "&&"))
                {
                    Checked = index == settings.ActiveProfile
                };
                item.Click += (_, _) => Dispatcher.Invoke(() =>
                {
                    if (profileIndex == settings.ActiveProfile) return;
                    Profiles.SelectedIndex = profileIndex;
                    Notice.Text = $"Profile {settings.Current.Name} selected. Enable mappings when ready.";
                    tray.ShowBalloonTip(2000, "HWAC", $"{settings.Current.Name} selected. Mappings paused.", Forms.ToolTipIcon.Info);
                });
                profilesMenu.DropDownItems.Add(item);
            }
        });
        menu.Items.Add("Open Settings", null, (_, _) => Dispatcher.Invoke(OpenSettings));
        menu.Items.Add("Reconnect Arduino", null, (_, _) => Dispatcher.Invoke(() => { if (!firmwareProgramming) connection.Refresh(); }));
        menu.Items.Add("Test Click", null, (_, _) => Dispatcher.Invoke(() => Test('C')));
        menu.Items.Add("Exit", null, (_, _) => Dispatcher.Invoke(Exit));
        tray.ContextMenuStrip = menu; tray.DoubleClick += (_, _) => Dispatcher.Invoke(OpenSettings);
        timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(300) };
        timer.Tick += (_, _) => UpdateStatus(); timer.Start();
        f24Timer.Tick += (_, _) =>
        {
            if (scheduledF24Generation != Volatile.Read(ref f24Generation) || exiting)
            { f24Timer.Stop(); F24Status.Text = "Scheduled F24 canceled."; return; }
            if (--f24Seconds > 0) { F24Status.Text = $"F24 in {f24Seconds} seconds — start recording in G HUB."; return; }
            f24Timer.Stop(); SendF24(scheduledBoardF24);
        };
        _ = StartAsync(startup);
    }
    private async Task StartAsync(bool startup)
    {
        if (startup && settings.StartupDelaySeconds > 0) await Task.Delay(TimeSpan.FromSeconds(settings.StartupDelaySeconds));
        if (exiting) return;
        connection.Settings(settings.AutoConnect, settings.DeviceId);
        connection.Refresh(); ApplyOutputs();
    }
    private void LoadControls()
    {
        loading = true;
        foreach (var binding in settings.Profiles.SelectMany(profile => profile.Bindings))
            EnsureTriggerChoice(binding.Trigger);
        Profiles.ItemsSource = null; Profiles.ItemsSource = settings.Profiles; Profiles.SelectedIndex = settings.ActiveProfile;
        Bindings.ItemsSource = settings.Current.Bindings; ProfileName.Text = settings.Current.Name;
        EnabledBox.IsChecked = settings.Enabled; AutoBox.IsChecked = settings.AutoConnect;
        StartupBox.IsChecked = settings.StartWithWindows; MinimizedBox.IsChecked = settings.StartMinimized;
        TrayBox.IsChecked = settings.MinimizeToTray; DebugBox.IsChecked = settings.DebugLogging;
        DurationBox.Text = settings.ClickDurationMs.ToString(); DelayBox.Text = settings.StartupDelaySeconds.ToString();
        DurationVariationBox.Text = settings.ClickDurationVariationMs.ToString();
        WiggleBox.IsChecked = settings.CursorWiggle;
        PullEnabledBox.IsChecked = settings.PullDown.Enabled; PullHotkey.SelectedValue = settings.PullDown.ToggleKey;
        PullSpeed.Text = settings.PullDown.CountsPerSecond.ToString(); PullVariation.Text = settings.PullDown.SpeedVariationPercent.ToString(); PullAngle.Text = settings.PullDown.AngleVariationDegrees.ToString();
        if (settings.SelectedPullDownPreset is int selected && !settings.PullDownPresets[selected].Matches(settings.PullDown)) settings.SelectedPullDownPreset = null;
        RefreshPullPresets();
        loading = false;
        hook.UseLogitechG6 = settings.Current.Bindings.Any(b => b.Enabled && b.Trigger == LogitechG6Trigger.KeyCode);
    }
    private void RefreshPullPresets()
    {
        PullPresetGrid.Children.Clear();
        for (int i = 0; i < settings.PullDownPresets.Count; i++)
        {
            int index = i;
            var preset = settings.PullDownPresets[i];
            bool selected = settings.SelectedPullDownPreset == i;
            var panel = new StackPanel { Margin = new Thickness(6) };
            var name = new TextBox { MaxLength = 40, Margin = new Thickness(0, 0, 0, 4), ToolTip = $"Preset {i + 1} name" };
            name.SetBinding(TextBox.TextProperty, new System.Windows.Data.Binding(nameof(PullDownPreset.Name))
            { Source = preset, UpdateSourceTrigger = System.Windows.Data.UpdateSourceTrigger.PropertyChanged });
            panel.Children.Add(name);
            var select = new Button
            {
                Content = $"{(selected ? "✓ Selected" : "Select")}\n{preset.CountsPerSecond} counts/s\n{preset.SpeedVariationPercent}% · {preset.AngleVariationDegrees}°",
                Padding = new Thickness(3, 8, 3, 8), Margin = new Thickness(0, 0, 0, 4), FontSize = 13,
                ToolTip = "Apply this preset's speed and variations. A fresh mouse-button chord is required."
            };
            if (selected) select.SetResourceReference(StyleProperty, "PrimaryButton");
            select.Click += (_, _) => SelectPullPreset(index);
            panel.Children.Add(select);
            var store = new Button { Content = "Store manual", Padding = new Thickness(2, 6, 2, 6), Margin = new Thickness(0), FontSize = 12 };
            store.Click += (_, _) => StorePullPreset(index);
            panel.Children.Add(store);
            PullPresetGrid.Children.Add(new Border
            {
                Child = panel, CornerRadius = new CornerRadius(6), Margin = new Thickness(3),
                BorderThickness = new Thickness(selected ? 2 : 1),
                BorderBrush = (System.Windows.Media.Brush)FindResource(selected ? "Accent" : "PanelBorder"),
                Background = (System.Windows.Media.Brush)FindResource("Canvas")
            });
        }
    }
    private void PullManualChanged(object sender, TextChangedEventArgs e)
    {
        if (loading || settings.SelectedPullDownPreset is null) return;
        settings.SelectedPullDownPreset = null;
        RefreshPullPresets();
    }
    private void SelectPullPreset(int index)
    {
        var preset = settings.PullDownPresets[index];
        loading = true;
        PullSpeed.Text = preset.CountsPerSecond.ToString();
        PullVariation.Text = preset.SpeedVariationPercent.ToString();
        PullAngle.Text = preset.AngleVariationDegrees.ToString();
        loading = false;
        if (!ReadControls()) { settings.SelectedPullDownPreset = null; RefreshPullPresets(); return; }
        settings.SelectedPullDownPreset = index;
        ApplyOutputs();
        RefreshPullPresets();
        Notice.Text = $"Selected {preset.Name}. Release both mouse buttons before a fresh chord. Apply & save keeps this selection.";
    }
    private void StorePullPreset(int index)
    {
        try
        {
            if (!int.TryParse(PullSpeed.Text, out int speed) || !int.TryParse(PullVariation.Text, out int variation) || !int.TryParse(PullAngle.Text, out int angle))
                throw new InvalidDataException("Enter whole numbers for pull-down speed and variations.");
            var preset = new PullDownPreset { Name = settings.PullDownPresets[index].Name, CountsPerSecond = speed,
                SpeedVariationPercent = variation, AngleVariationDegrees = angle };
            preset.Validate();
            settings.PullDownPresets[index] = preset;
            if (settings.SelectedPullDownPreset == index && !preset.Matches(settings.PullDown)) settings.SelectedPullDownPreset = null;
            RefreshPullPresets();
            Notice.Text = $"Stored manual values in {preset.Name}. Apply & save keeps your presets.";
        }
        catch (Exception error) { Notice.Text = error.Message; }
    }
    private void StopOutputs()
    {
        CancelRecording();
        Interlocked.Increment(ref f24Generation);
        engine.Stop();
        pullDown.Stop();
    }
    private void ApplyOutputs()
    {
        Interlocked.Increment(ref f24Generation);
        hook.UseLogitechG6 = settings.Current.Bindings.Any(b => b.Enabled && b.Trigger == LogitechG6Trigger.KeyCode);
        engine.Configure(settings); pullDown.Configure(settings);
    }
    private bool ReadControls()
    {
        CancelRecording();
        if (!CommitBindingEdit())
        { StopOutputs(); Notice.Text = "Finish or correct the binding edit first."; return false; }
        try
        {
            if (!TryReadClickHold(out int duration, out int clickVariation))
                throw new InvalidDataException("Enter whole numbers for click duration and hold variation within the 1–1000 ms hold range.");
            if (!int.TryParse(DelayBox.Text, out int delay)) throw new InvalidDataException("Enter a whole number for startup delay.");
            settings.ClickDurationMs = duration; settings.StartupDelaySeconds = delay;
            settings.ClickDurationVariationMs = clickVariation;
            settings.CursorWiggle = WiggleBox.IsChecked == true;
            settings.Enabled = EnabledBox.IsChecked == true; settings.AutoConnect = AutoBox.IsChecked == true;
            settings.StartWithWindows = StartupBox.IsChecked == true; settings.StartMinimized = MinimizedBox.IsChecked == true;
            settings.MinimizeToTray = TrayBox.IsChecked == true; settings.DebugLogging = DebugBox.IsChecked == true;
            if (!int.TryParse(PullSpeed.Text, out int speed) || !int.TryParse(PullVariation.Text, out int variation) || !int.TryParse(PullAngle.Text, out int angle) || PullHotkey.SelectedValue is not int toggleKey)
                throw new InvalidDataException("Enter whole numbers for pull-down speed, variation, and angle, and select a toggle key.");
            settings.PullDown = new() { Enabled = PullEnabledBox.IsChecked == true, CountsPerSecond = speed, SpeedVariationPercent = variation, AngleVariationDegrees = angle, ToggleKey = toggleKey };
            settings.Validate();
            if (settings.SelectedPullDownPreset is int selected && !settings.PullDownPresets[selected].Matches(settings.PullDown)) settings.SelectedPullDownPreset = null;
            return true;
        }
        catch (Exception e) { StopOutputs(); Notice.Text = e.Message; return false; }
    }
    private void SaveClick(object sender, RoutedEventArgs e)
    {
        if (!ReadControls()) return;
        try
        {
            ApplyOutputs(); connection.Settings(settings.AutoConnect, settings.DeviceId); log.Enabled = settings.DebugLogging;
            StartupManager.SetEnabled(settings.StartWithWindows); ConfigStore.Save(ConfigPath, settings);
            Notice.Text = $"Applied and saved to {ConfigPath}";
        }
        catch (Exception error) { StopOutputs(); Notice.Text = $"Settings were not fully applied: {error.Message}"; }
    }
    private void SetEnabled(bool enabled)
    {
        EnabledBox.IsChecked = enabled;
        // Stopping must always work, even while an editor contains invalid input.
        if (!enabled)
        {
            StopOutputs(); settings.Enabled = false;
            Notice.Text = "Mappings and pull-down stopped; release-all requested.";
            return;
        }
        if (!ReadControls()) { StopOutputs(); EnabledBox.IsChecked = false; settings.Enabled = false; return; }
        ApplyOutputs();
        Notice.Text = enabled ? "Mappings enabled. Ctrl+Alt+F12 stops output." : "Mappings disabled; release-all requested.";
    }
    private void EnableClick(object sender, RoutedEventArgs e) => SetEnabled(EnabledBox.IsChecked == true);
    private void EmergencyStop()
    {
        StopOutputs(); settings.Enabled = false; EnabledBox.IsChecked = false;
        settings.PullDown.Enabled = false; PullEnabledBox.IsChecked = false;
        Notice.Text = "Emergency stop: mappings disabled and release-all requested. Firmware also enforces a heartbeat timeout.";
        log.Write("Emergency stop");
    }
    private void EmergencyClick(object sender, RoutedEventArgs e) => EmergencyStop();
    private void UpdateStatus()
    {
        string boardStatus = connection.Status;
        if (ConnectionText.Text != boardStatus)
        {
            ConnectionText.Text = boardStatus;
            ConnectionText.SetResourceReference(ForegroundProperty, connection.Connected ? "Success" : "Muted");
        }
        F24BoardStatus.Text = connection.Connected && connection.Identity?.SupportsF24 == true
            ? "Board F24 ready (firmware 1.2.0+)."
            : "Board F24 needs a connection with firmware 1.2.0+. Software F24 needs no board or firmware update.";
        var leds = connection.Connected ? connection.LedSettings : null;
        BoardLedButton.IsEnabled = leds is not null;
        LedStatus.Text = leds is not null ? $"LED mode: {leds.Mode}." :
            connection.Connected && connection.Identity?.SupportsLeds == true ? "Waiting for the board LED settings…" :
            "Board LED controls require a connection with firmware 1.3.0 or newer.";
        var usbName = connection.Connected ? connection.UsbName : null;
        bool canChange = usbName is not null && !usbNameChanging && !firmwareProgramming;
        bool supportsMouse = connection.Identity?.SupportsUsbMouse == true;
        string mouseFirmwareNote = !supportsMouse ? " Dedicated mouse mode requires firmware 1.6.0 or newer."
            : connection.Identity?.SupportsBootMouse == true ? "" : " Update to firmware 1.6.1 for Boot Mouse support.";
        UsbMouseButton.IsEnabled = canChange && supportsMouse && usbName?.Saved != BoardUsbMode.Mouse;
        UsbNameButton.IsEnabled = canChange && usbName?.Saved != BoardUsbMode.Input;
        UsbDefaultButton.IsEnabled = canChange && usbName?.Saved != BoardUsbMode.Board;
        UsbNameStatus.Text = usbName is not null
            ? usbName.Active == usbName.Saved
                ? $"Using {BoardUsbName.Label(usbName.Active)}." + mouseFirmwareNote
                : $"Unplug and reconnect the board to use {BoardUsbName.Label(usbName.Saved)}."
            : connection.Connected && connection.Identity?.SupportsUsbName != true
                ? "USB naming requires firmware 1.5.0 or newer. Dedicated mouse mode requires 1.6.0 or newer."
                : "";
        PullStatus.Text = !connection.Connected ? "Pull-down: waiting for a board connection." :
            connection.Identity?.SupportsMotion != true ? "Pull-down needs firmware 1.1.0 or newer. Use Firmware setup to upload this release." :
            !connection.MotionReady ? "Pull-down paused: board USB identity unavailable. Refresh devices to identify its HID output safely." :
            !hook.MouseInputAvailable ? "Pull-down unavailable: physical mouse monitoring failed. See Diagnostics." :
            !settings.Enabled ? "Pull-down paused: enable mappings above." :
            !pullDown.Armed ? "Pull-down off." : pullDown.Active ? "Pull-down active — release either mouse button to stop." : "Pull-down armed — press left + right on the same physical mouse.";
        var devices = connection.Devices;
        if (!ReferenceEquals(devices, lastDevices))
        {
            string? selected = (Ports.SelectedItem as SerialDevice)?.Port ?? settings.LastPort;
            Ports.ItemsSource = devices; Ports.SelectedItem = devices.FirstOrDefault(d => d.Port == selected) ?? devices.FirstOrDefault();
            lastDevices = devices;
        }
        var info = connection.Identity;
        LiveText.Text = $"Last key: {KeyName(Volatile.Read(ref hook.LastKey))}  ·  Last command: {log.LastCommand}  ·  Host sent {log.Sent}, dropped {log.Dropped}" +
            (info is not null ? $"  ·  Board clicks {info.Clicks}, errors {info.Errors}, overflow {info.Overflow}" : "");
    }
    private void ConnectClick(object sender, RoutedEventArgs e)
    {
        if (Ports.SelectedItem is not SerialDevice device) { Notice.Text = "Select the board's COM port first."; return; }
        connection.Connect(device.Port);
    }
    private void DisconnectClick(object sender, RoutedEventArgs e) => connection.Disconnect();
    private void RefreshClick(object sender, RoutedEventArgs e) => connection.Refresh();
    private bool TryReadClickHold(out int duration, out int variation)
    {
        bool validDuration = int.TryParse(DurationBox.Text, out duration);
        return int.TryParse(DurationVariationBox.Text, out variation) && validDuration &&
            RepeatTiming.IsValidClickHold(duration, variation);
    }

    private void Test(char op)
    {
        if (!connection.Connected) { Notice.Text = "Connect a verified firmware board before testing."; return; }
        if (!TryReadClickHold(out int duration, out int variation))
        { Notice.Text = "Click duration plus or minus hold variation must stay within 1–1000 ms."; return; }
        bool wiggle = WiggleBox.IsChecked == true;
        ushort hold = RepeatTiming.SampleClickHold(duration, variation);
        if (connection.TrySend(new((byte)op, hold, Stopwatch.GetTimestamp(), CursorWiggle: wiggle)) &&
            wiggle && connection.Identity?.SupportsCursorWiggle != true)
            Notice.Text = "Test click sent. Cursor wiggle needs firmware 1.4.0 or newer.";
    }
    private void TestLeftClick(object sender, RoutedEventArgs e) => Test('C');
    private void TestRightClick(object sender, RoutedEventArgs e) => Test('R');
    private bool CanSendF24(bool board)
    {
        if (!board || connection.Connected && connection.Identity?.SupportsF24 == true) return true;
        F24Status.Text = "Board F24 needs a connected board with firmware 1.2.0+. Software mode works without reflashing.";
        return false;
    }
    private void SendF24(bool board)
    {
        if (!CanSendF24(board)) return;
        if (board && (!int.TryParse(DurationBox.Text, out int duration) || duration is < 1 or > 1000))
        { F24Status.Text = "Click duration must be 1–1000 ms."; return; }
        bool sent = board
            ? connection.TrySend(new((byte)'F', ushort.Parse(DurationBox.Text), Stopwatch.GetTimestamp()))
            : keyboard.TapF24();
        F24Status.Text = sent ? board ? "F24 queued on the board." : "Software F24 press/release sent." : "F24 could not be sent. See Diagnostics.";
    }
    private void TestF24Click(object sender, RoutedEventArgs e)
    { CancelF24Click(sender, e); SendF24(F24Mode.SelectedIndex == 1); }
    private void ScheduleF24Click(object sender, RoutedEventArgs e)
    {
        bool board = F24Mode.SelectedIndex == 1;
        if (!CanSendF24(board)) return;
        scheduledF24Generation = Interlocked.Increment(ref f24Generation);
        scheduledBoardF24 = board; f24Seconds = 5;
        F24Status.Text = "F24 in 5 seconds — start recording in G HUB.";
        f24Timer.Stop(); f24Timer.Start();
    }
    private void CancelF24Click(object sender, RoutedEventArgs e)
    { Interlocked.Increment(ref f24Generation); f24Timer.Stop(); F24Status.Text = "Scheduled F24 canceled."; }
    private void AddBindingClick(object sender, RoutedEventArgs e)
    {
        CancelRecording();
        if (!CommitBindingEdit()) { Notice.Text = "Finish or correct the binding edit first."; return; }
        if (settings.Current.Bindings.Count >= 64) { Notice.Text = "This profile already has 64 bindings."; return; }
        settings.Current.Bindings.Add(new() { Enabled = false }); Bindings.Items.Refresh();
        Bindings.SelectedItem = settings.Current.Bindings.Last();
    }
    private void RemoveBindingClick(object sender, RoutedEventArgs e)
    {
        if (!CommitBindingEdit()) { Notice.Text = "Finish or correct the binding edit first."; return; }
        if (Bindings.SelectedItem is KeyBinding binding) { StopOutputs(); settings.Current.Bindings.Remove(binding); Bindings.Items.Refresh(); }
    }

    private bool CommitBindingEdit() => Bindings.CommitEdit(DataGridEditingUnit.Cell, true) &&
        Bindings.CommitEdit(DataGridEditingUnit.Row, true);

    private void AddTimingVariationClick(object sender, RoutedEventArgs e)
    {
        if (!CommitBindingEdit())
        {
            Notice.Text = "Finish or correct the binding edit first.";
            return;
        }
        if (Bindings.SelectedItem is not KeyBinding { Action: MouseAction.RepeatLeft or MouseAction.RepeatRight } binding)
        {
            Notice.Text = "Select a held auto-click binding first.";
            return;
        }
        if (binding.MinIntervalMs < binding.MaxIntervalMs)
        {
            Notice.Text = "That binding already has a delay range. Edit the minimum and maximum to adjust it.";
            return;
        }
        if (!TryReadClickHold(out int duration, out int variation) || !binding.TryAddRepeatVariance(duration + variation))
        {
            Notice.Text = "Enter a valid click duration and a fixed delay that allows time for the button release.";
            return;
        }

        Notice.Text = $"Repeat delay set to {binding.MinIntervalMs:0.###}–{binding.MaxIntervalMs:0.###} ms. Select Apply & save.";
    }

    private void MacroClick(object sender, RoutedEventArgs e)
    {
        if (!CommitBindingEdit()) { Notice.Text = "Finish or correct the binding edit first."; return; }
        var selected = Bindings.SelectedItem as KeyBinding;
        if (selected is null && settings.Current.Bindings.Count >= 64) { Notice.Text = "Select an existing binding."; return; }
        SetEnabled(false);
        var binding = selected ?? new KeyBinding { Enabled = false };
        var editor = new MacroEditorWindow(binding, keys, hook, engine, () => ++nextRecordingId, EnsureTriggerChoice, KeyName) { Owner = this };
        bool? saved;
        tray.ContextMenuStrip!.Enabled = false;
        try { saved = editor.ShowDialog(); }
        finally { if (!exiting) tray.ContextMenuStrip!.Enabled = true; }
        if (saved != true || exiting) return;
        binding.Trigger = editor.Trigger;
        binding.Macro = editor.Result;
        binding.Action = MouseAction.KeyboardMacro;
        if (selected is null) settings.Current.Bindings.Add(binding);
        Bindings.Items.Refresh();
        Bindings.SelectedItem = binding;
        Bindings.ScrollIntoView(binding);
        Notice.Text = "Macro updated. Turn its row on, then enable mappings and save.";
    }

    private void RecordClick(object sender, RoutedEventArgs e) => ToggleRecording(hidOnly: false);
    private void HidCaptureClick(object sender, RoutedEventArgs e) => ToggleRecording(hidOnly: true);

    private void ToggleRecording(bool hidOnly, bool fromMonitor = false)
    {
        if (recording?.HidOnly == hidOnly)
        {
            CancelRecording();
            Notice.Text = "Trigger capture canceled. Mappings are paused.";
            inputMonitorWindow?.SetRecording(null, Notice.Text);
            return;
        }
        BeginRecording(hidOnly, fromMonitor);
    }

    private void BeginRecording(bool hidOnly, bool fromMonitor)
    {
        var binding = Bindings.SelectedItem as KeyBinding;
        if (hidOnly && !hook.MouseInputAvailable)
        {
            Notice.Text = "Windows Raw Input is unavailable. See Settings → Diagnostics.";
            inputMonitorWindow?.SetRecording(recording?.HidOnly, Notice.Text);
            return;
        }
        if (binding is null && settings.Current.Bindings.Count >= 64)
        {
            Notice.Text = "Select an existing binding. This profile already has 64 bindings.";
            inputMonitorWindow?.SetRecording(recording?.HidOnly, Notice.Text);
            return;
        }
        if (!CommitBindingEdit())
        {
            Notice.Text = "Finish or correct the binding edit first.";
            inputMonitorWindow?.SetRecording(recording?.HidOnly, Notice.Text);
            return;
        }

        SetEnabled(false);
        if (hidOnly) OpenInputMonitor();
        inputMonitorWindow?.ResumeCapture();
        recording = new(++nextRecordingId, binding, hidOnly, hidOnly || fromMonitor);
        Bindings.IsReadOnly = true;
        RecordButton.Content = hidOnly ? "Record trigger" : "Cancel recording";
        HidRecordButton.Content = hidOnly ? "Cancel HID capture" : "Capture HID trigger";
        Notice.Text = hidOnly ? "Press and release Logitech G6." : "Press a key or mouse button, or scroll the wheel.";
        inputMonitorWindow?.SetRecording(hidOnly, Notice.Text);
        hook.RecordNextTrigger(recording.Id, hidOnly);
    }

    private void CancelRecording()
    {
        if (recording is null) return;
        hook.CancelRecording();
        recording = null;
        Bindings.IsReadOnly = false;
        RecordButton.Content = "Record trigger";
        HidRecordButton.Content = "Capture HID trigger";
        inputMonitorWindow?.SetRecording(null, "");
    }

    private void CompleteRecording(long id, int key)
    {
        if (exiting || recording is not { } active || active.Id != id) return;
        var binding = active.Binding;
        CancelRecording();
        EnsureTriggerChoice(key);
        if (binding is null)
        {
            binding = new() { Enabled = false, Trigger = key };
            settings.Current.Bindings.Add(binding);
            Bindings.Items.Refresh();
        }
        else binding.Trigger = key;
        Bindings.SelectedItem = binding;
        Bindings.ScrollIntoView(binding);
        string actionHint = MouseButtonTriggers.IsWheelTrigger(key) ? "Choose a single-press action." : "Review the action.";
        Notice.Text = $"Captured {KeyName(key)}. {actionHint} Turn the row on, then enable mappings and save.";
        inputMonitorWindow?.SetRecording(null, Notice.Text);
    }
    private void ProfileChanged(object sender, SelectionChangedEventArgs e)
    {
        if (loading || Profiles.SelectedIndex < 0) return;
        StopOutputs(); settings.ActiveProfile = Profiles.SelectedIndex;
        Bindings.ItemsSource = settings.Current.Bindings; ProfileName.Text = settings.Current.Name;
        settings.Enabled = false; EnabledBox.IsChecked = false;
    }
    private void NewProfileClick(object sender, RoutedEventArgs e)
    {
        if (settings.Profiles.Count >= 32) return;
        StopOutputs(); settings.Profiles.Add(new() { Name = $"Profile {settings.Profiles.Count + 1}" });
        settings.ActiveProfile = settings.Profiles.Count - 1; settings.Enabled = false; LoadControls();
    }
    private void DeleteProfileClick(object sender, RoutedEventArgs e)
    {
        if (settings.Profiles.Count <= 1) return;
        StopOutputs(); settings.Profiles.RemoveAt(settings.ActiveProfile); settings.ActiveProfile = 0; settings.Enabled = false; LoadControls();
    }
    private void RenameClick(object sender, RoutedEventArgs e)
    {
        if (string.IsNullOrWhiteSpace(ProfileName.Text) || ProfileName.Text.Length > 80) { Notice.Text = "Use a profile name of 1–80 characters."; return; }
        settings.Current.Name = ProfileName.Text.Trim(); Profiles.Items.Refresh();
    }
    private void ImportClick(object sender, RoutedEventArgs e)
    {
        var dialog = new WinDialogs.OpenFileDialog { Filter = "JSON settings|*.json" };
        if (dialog.ShowDialog() != true) return;
        try { var imported = ConfigStore.Load(dialog.FileName); imported.Enabled = false; StopOutputs(); settings = imported; LoadControls(); Notice.Text = "Imported with mappings disabled. Apply to save and update startup settings."; }
        catch (Exception error) { Notice.Text = $"Import failed: {error.Message}"; }
    }
    private void ExportClick(object sender, RoutedEventArgs e)
    {
        if (!ReadControls()) return;
        var dialog = new WinDialogs.SaveFileDialog { Filter = "JSON settings|*.json", FileName = "hwautoclick-settings.json" };
        if (dialog.ShowDialog() != true) return;
        try { ConfigStore.Save(dialog.FileName, settings); Notice.Text = "Configuration exported. Board identity is included; select and pair a different board explicitly on another PC."; }
        catch (Exception error) { Notice.Text = error.Message; }
    }
    private void DefaultsClick(object sender, RoutedEventArgs e)
    { StopOutputs(); settings = new(); LoadControls(); Notice.Text = "Defaults restored in the editor. Apply to save."; }
    private void DiagnosticsClick(object sender, RoutedEventArgs e)
    {
        var text = new TextBox { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.NoWrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, FontFamily = new System.Windows.Media.FontFamily("Consolas"), Foreground = System.Windows.Media.Brushes.Black, FontSize = 12 };
        var layout = new DockPanel { Margin = new Thickness(16) };
        var toolbar = new WrapPanel();
        DockPanel.SetDock(toolbar, Dock.Top);
        var copy = new Button { Content = "Copy report" };
        var copied = new TextBlock { VerticalAlignment = VerticalAlignment.Center };
        toolbar.Children.Add(copy);
        toolbar.Children.Add(copied);
        layout.Children.Add(toolbar);
        layout.Children.Add(text);
        var window = new Window { Title = "HWAC · Diagnostics", Width = 900, Height = 520, Content = layout, Owner = this };
        var refresh = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        void Update()
        {
            string board = connection.Connected && connection.Identity is { } identity
                ? $"Firmware {identity.Firmware} · board {identity.IdText} · armed {identity.Armed}\nBoard clicks {identity.Clicks} · protocol errors {identity.Errors} · queue overflow {identity.Overflow}"
                : "Board counters unavailable while disconnected.";
            var macro = engine.MacroStatus;
            string report = $"HWAC diagnostic report\n{Environment.OSVersion}\n{connection.Status}\n{board}\n" +
                $"Raw mouse input {(hook.MouseInputAvailable ? "available" : "unavailable")} · last input {KeyName(Volatile.Read(ref hook.LastKey))}\n" +
                $"Serial writes {log.Sent} · drops {log.Dropped} · last command {log.LastCommand}\n" +
                $"Macros active {macro.Active} · started {macro.Started} · keyboard taps accepted {macro.StepsSent} · failed {macro.Failed}\n" +
                "Serial writes count host commands. Use CPS test to measure clicks delivered to Windows.\n\n" + log.Snapshot();
            if (text.Text != report) text.Text = report;
        }
        copy.Click += (_, _) =>
        {
            Update();
            try { Clipboard.SetText(text.Text); copied.Text = "Report copied."; }
            catch (System.Runtime.InteropServices.ExternalException) { copied.Text = "Clipboard is busy."; }
        };
        refresh.Tick += (_, _) => Update(); window.Closed += (_, _) => refresh.Stop(); Update(); refresh.Start(); window.Show();
    }

    private void CpsTestClick(object sender, RoutedEventArgs e)
    {
        if (cpsTestWindow is not null) { cpsTestWindow.Activate(); return; }
        var window = new CpsTestWindow { Owner = this };
        cpsTestWindow = window;
        window.Closed += (_, _) => cpsTestWindow = null;
        window.Show();
    }

    private void BoardLedsClick(object sender, RoutedEventArgs e)
    {
        if (!connection.Connected || connection.Identity is not { SupportsLeds: true } identity ||
            connection.LedSettings is not { } leds) return;
        SetEnabled(false);
        tray.ContextMenuStrip!.Enabled = false;
        try { new BoardLedWindow(connection, identity.Id, leds) { Owner = this }.ShowDialog(); }
        finally { if (!exiting) tray.ContextMenuStrip!.Enabled = true; }
    }

    private async void UsbNameClick(object sender, RoutedEventArgs e)
    {
        if (usbNameChanging || firmwareProgramming || !connection.Connected ||
            connection.Identity is not { SupportsUsbName: true } identity || connection.UsbName is not { } original) return;

        var requested = sender == UsbMouseButton ? BoardUsbMode.Mouse :
            sender == UsbNameButton ? BoardUsbMode.Input : BoardUsbMode.Board;
        if (requested == original.Saved) return;
        SetEnabled(false);
        if (!connection.TrySend(BoardUsbName.Set(requested)))
        {
            Notice.Text = "Could not send the USB mode change.";
            return;
        }

        usbNameChanging = true;
        UpdateStatus();
        Notice.Text = "Waiting for the board to save the USB mode…";
        try
        {
            var elapsed = Stopwatch.StartNew();
            while (!exiting && connection.Connected && connection.Identity?.Id == identity.Id &&
                elapsed.Elapsed < TimeSpan.FromSeconds(3))
            {
                if (connection.UsbName is { } updated && updated.Saved == requested)
                {
                    Notice.Text = updated.Active == updated.Saved
                        ? "The saved USB mode matches the active mode."
                        : "USB mode saved. Unplug and reconnect the board to apply it.";
                    return;
                }
                await Task.Delay(50);
            }
            if (!exiting) Notice.Text = "The board did not confirm the USB mode. Reconnect to check the saved mode.";
        }
        finally { usbNameChanging = false; }
    }

    private void InputMonitorClick(object sender, RoutedEventArgs e)
    {
        if (inputMonitorWindow is null && recording is null) SetEnabled(false);
        OpenInputMonitor();
    }

    private InputMonitorWindow OpenInputMonitor()
    {
        if (inputMonitorWindow is not null)
        {
            inputMonitorWindow.Activate();
            return inputMonitorWindow;
        }
        var monitor = new InputMonitorWindow(hook.Monitor, hidOnly => ToggleRecording(hidOnly, fromMonitor: true)) { Owner = this };
        inputMonitorWindow = monitor;
        monitor.Closed += (_, _) =>
        {
            inputMonitorWindow = null;
            if (recording?.CancelOnMonitorClose == true)
            {
                CancelRecording();
                Notice.Text = "Trigger capture canceled. Mappings are paused.";
            }
        };
        monitor.Show();
        return monitor;
    }
    private async void FirmwareClick(object sender, RoutedEventArgs e)
    {
        if (File.Exists(Path.Combine(AppContext.BaseDirectory, "programmer", "manifest.json")))
        {
            if (firmwareProgramming) return;
            firmwareProgramming = true;
            tray.ContextMenuStrip!.Enabled = false;
            IsEnabled = false;
            try
            {
                SetEnabled(false);
                Notice.Text = "Releasing the board’s serial port…";
                await connection.DisconnectAsync().WaitAsync(TimeSpan.FromSeconds(10));
                if (exiting) return;
                IsEnabled = true;
                var programmer = new BoardProgrammerWindow(AppContext.BaseDirectory) { Owner = this };
                programmer.ShowDialog();
                if (programmer.FirmwareVerified) connection.Refresh();
                Notice.Text = programmer.FirmwareVerified
                    ? "Firmware verified. Connect or pair the application port if needed, then enable mappings."
                    : "Mappings are paused. Reconnect the board when ready.";
            }
            catch (Exception error) { Notice.Text = $"Could not open firmware setup: {error.Message}"; }
            finally
            {
                firmwareProgramming = false;
                if (!exiting) { IsEnabled = true; tray.ContextMenuStrip!.Enabled = true; }
            }
            return;
        }
        string file = Path.Combine(AppContext.BaseDirectory, "docs", "firmware-setup.md");
        if (File.Exists(file))
        {
            try { Process.Start(new ProcessStartInfo("notepad.exe") { ArgumentList = { file } }); }
            catch (Exception error) { Notice.Text = $"Open {file}: {error.Message}"; }
        }
        else MessageBox.Show(this, "Open docs/firmware-setup.md in the source or release package. Install the SparkFun AVR boards in Arduino IDE, select Pro Micro / ATmega32U4 (5V, 16 MHz), open firmware/HWAutoClick/HWAutoClick.ino and upload to the explicitly selected COM port. No automatic flashing is performed.", "Firmware setup");
    }
    public void OpenSettings() { Show(); WindowState = WindowState.Normal; Activate(); }
    private void OnStateChanged(object? sender, EventArgs e) { if (WindowState == WindowState.Minimized && settings.MinimizeToTray) Hide(); }
    private void OnClosing(object? sender, CancelEventArgs e) { if (!exiting && settings.MinimizeToTray) { e.Cancel = true; Hide(); } else if (!exiting) { e.Cancel = true; Exit(); } }
    private void ExitClick(object sender, RoutedEventArgs e) => Exit();
    private void Exit()
    {
        ShutdownServices();
        Application.Current.Shutdown();
    }
    internal void ShutdownServices()
    {
        if (exiting) return;
        exiting = true; Interlocked.Increment(ref f24Generation); f24Timer.Stop(); timer?.Stop(); hook?.Dispose(); engine?.Dispose(); pullDown?.Dispose(); connection?.Dispose();
        if (tray is not null) { tray.Visible = false; tray.Dispose(); }
        appIcon?.Dispose();
    }
}
