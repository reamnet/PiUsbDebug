using System.Diagnostics;
using System.Runtime.InteropServices;
using HWAutoClick.Core;
namespace HWAutoClick.Windows;
internal sealed class KeyboardHook : IDisposable
{
    [StructLayout(LayoutKind.Sequential)] private struct Message { public IntPtr Hwnd; public uint Id; public UIntPtr WParam; public IntPtr LParam; public uint Time; public int X, Y; public uint Private; }
    [StructLayout(LayoutKind.Sequential)] private struct KeyData { public uint Vk, Scan, Flags, Time; public UIntPtr Extra; }
    private delegate IntPtr HookProc(int code, IntPtr message, IntPtr data);
    private readonly HookProc callback;
    private readonly BindingEngine engine;
    private readonly PullDownEngine pullDown;
    private readonly Func<string, bool> isBoardMouse;
    private readonly Diagnostics log;
    private readonly Thread thread;
    private readonly ManualResetEventSlim ready = new(false);
    private IntPtr hook;
    private uint threadId;
    private readonly TriggerRecorder recorder = new();
    private readonly HashSet<int> pressedKeyboardKeys = new();
    private int useLogitechG6;
    public bool UseLogitechG6
    {
        get => Volatile.Read(ref useLogitechG6) != 0;
        set { if (Interlocked.Exchange(ref useLogitechG6, value ? 1 : 0) != (value ? 1 : 0)) WakeInput(); }
    }
    private Exception? startError;
    private bool mouseInputAvailable;
    public bool MouseInputAvailable => Volatile.Read(ref mouseInputAvailable);
    public int LastKey;
    public InputMonitor Monitor { get; } = new();
    public event Action<long, int>? Recorded;
    public event Action? Emergency;
    public event Action<bool>? PullDownToggled;
    public KeyboardHook(BindingEngine engine, PullDownEngine pullDown, Func<string, bool> isBoardMouse, Diagnostics log)
    {
        this.engine = engine; this.pullDown = pullDown; this.isBoardMouse = isBoardMouse; this.log = log; callback = OnKey;
        thread = new Thread(Run) { IsBackground = true, Name = "HWAutoClick keyboard hook" };
        thread.Start(); ready.Wait();
        if (startError is not null) throw new InvalidOperationException("Global keyboard hook could not start.", startError);
    }
    public void RecordNextTrigger(long id, bool hidOnly) { recorder.Start(id, hidOnly, Environment.TickCount); WakeInput(); }
    public void CancelRecording() { recorder.Cancel(); WakeInput(); }
    private void WakeInput() => PostThreadMessage(threadId, RawMouseInput.PulseMessage, UIntPtr.Zero, IntPtr.Zero);
    private void Run()
    {
        threadId = GetCurrentThreadId();
        PeekMessage(out _, IntPtr.Zero, 0, 0, 0); // Create message queue before publishing readiness.
        hook = SetWindowsHookEx(13, callback, GetModuleHandle(null), 0);
        if (hook == IntPtr.Zero) startError = new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        bool registered = RegisterHotKey(IntPtr.Zero, 1, 0x4003, 0x7B); // Ctrl+Alt+F12, no repeat.
        if (!registered) log.Write("Emergency hotkey registration conflicts with another application; keyboard-hook fallback remains active.");
        if (startError is not null) { if (registered) UnregisterHotKey(IntPtr.Zero, 1); ready.Set(); return; }
        RawMouseInput? mouse = null;
        int rawEventTime = 0;
        try
        {
            mouse = new(pullDown, isBoardMouse, log, threadId,
                (key, down) => HandleInput(key, down, Stopwatch.GetTimestamp(), rawEventTime, false),
                (key, down) => HandleInput(key, down, Stopwatch.GetTimestamp(), rawEventTime, false, isHid: true),
                Monitor, () => UseLogitechG6 || recorder.IsActive);
            Volatile.Write(ref mouseInputAvailable, true);
        }
        catch (Exception e) { log.Write($"Physical mouse monitoring unavailable; pull-down disabled: {e.Message}"); }
        using var movement = new MotionScheduler(pullDown, log);
        ready.Set();
        try
        {
            while (GetMessage(out var msg, IntPtr.Zero, 0, 0) > 0)
            {
                if (msg.Id == 0x0312) EmergencyStop();
                else
                {
                    rawEventTime = unchecked((int)msg.Time);
                    mouse?.Process(msg.Id, msg.Hwnd, msg.WParam, msg.LParam, rawEventTime);
                }
            }
        }
        finally { mouse?.Dispose(); Volatile.Write(ref mouseInputAvailable, false); if (registered) UnregisterHotKey(IntPtr.Zero, 1); UnhookWindowsHookEx(hook); }
    }
    private void EmergencyStop() { recorder.Cancel(); engine.Stop(); pullDown.Stop(); Emergency?.Invoke(); }
    private IntPtr OnKey(int code, IntPtr message, IntPtr data)
    {
        if (code >= 0)
        {
            try
            {
                long timestamp = Stopwatch.GetTimestamp();
                var k = Marshal.PtrToStructure<KeyData>(data);
                bool down = message == (IntPtr)0x100 || message == (IntPtr)0x104;
                bool up = message == (IntPtr)0x101 || message == (IntPtr)0x105;
                if (down || up)
                {
                    bool ownOutput = k.Extra == SoftwareKeyboard.InputTag;
                    Monitor.Key((int)k.Vk, down, (k.Flags & 0x10) != 0, ownOutput);
                    int key = (int)k.Vk;
                    bool freshPress = down;
                    if (!ownOutput)
                    {
                        if (down) freshPress = pressedKeyboardKeys.Add(key);
                        else pressedKeyboardKeys.Remove(key);
                    }
                    HandleInput(key, down, timestamp, unchecked((int)k.Time), ownOutput, freshPress: freshPress);
                }
            }
            catch (Exception e) { engine.Stop(); pullDown.Stop(); log.Write($"Keyboard handling failed: {e.Message}"); }
        }
        return CallNextHookEx(hook, code, message, data); // Always preserve normal input, including injected key events.
    }
    private void HandleInput(int key, bool down, long timestamp, int eventTime, bool ownOutput, bool isHid = false, bool freshPress = true)
    {
        if (ownOutput) return;
        Volatile.Write(ref LastKey, key);
        if (down && key == 0x7B && (GetAsyncKeyState(0x11) & 0x8000) != 0 && (GetAsyncKeyState(0x12) & 0x8000) != 0) EmergencyStop();
        else if (!Settings.IsSupportedTrigger(key)) return;
        else if (recorder.IsActive)
        {
            // Track held keys while output is paused so enabling still requires a fresh press.
            engine.Key(key, down, timestamp, trackOnly: true);
            if (recorder.TryRecord(down && freshPress, isHid, eventTime, out long id)) Recorded?.Invoke(id, key);
        }
        else
        {
            bool wasArmed = pullDown.Armed;
            if (!pullDown.ToggleKey(key, down)) engine.Key(key, down, timestamp);
            else if (wasArmed != pullDown.Armed) PullDownToggled?.Invoke(pullDown.Armed);
        }
    }
    public void Dispose() { PostThreadMessage(threadId, 0x12, UIntPtr.Zero, IntPtr.Zero); thread.Join(); ready.Dispose(); }
    [DllImport("user32.dll", SetLastError = true)] private static extern IntPtr SetWindowsHookEx(int id, HookProc proc, IntPtr module, uint thread);
    [DllImport("user32.dll")] private static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] private static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr data);
    [DllImport("user32.dll")] private static extern int GetMessage(out Message message, IntPtr window, uint min, uint max);
    [DllImport("user32.dll")] private static extern bool PeekMessage(out Message message, IntPtr window, uint min, uint max, uint remove);
    [DllImport("user32.dll")] private static extern bool PostThreadMessage(uint id, uint message, UIntPtr wparam, IntPtr lparam);
    [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool RegisterHotKey(IntPtr window, int id, uint modifiers, uint key);
    [DllImport("user32.dll")] private static extern bool UnregisterHotKey(IntPtr window, int id);
    [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr GetModuleHandle(string? name);
}
