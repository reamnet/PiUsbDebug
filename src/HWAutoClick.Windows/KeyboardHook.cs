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
    private int recording;
    private Exception? startError;
    private bool mouseInputAvailable;
    public bool MouseInputAvailable => Volatile.Read(ref mouseInputAvailable);
    public int LastKey;
    public event Action<int>? Recorded;
    public event Action? Emergency;
    public event Action<bool>? PullDownToggled;
    public KeyboardHook(BindingEngine engine, PullDownEngine pullDown, Func<string, bool> isBoardMouse, Diagnostics log)
    {
        this.engine = engine; this.pullDown = pullDown; this.isBoardMouse = isBoardMouse; this.log = log; callback = OnKey;
        thread = new Thread(Run) { IsBackground = true, Name = "HWAutoClick keyboard hook" };
        thread.Start(); ready.Wait();
        if (startError is not null) throw new InvalidOperationException("Global keyboard hook could not start.", startError);
    }
    public void RecordNextKey() { engine.Stop(); pullDown.Stop(); Interlocked.Exchange(ref recording, 1); }
    public void CancelRecording() => Interlocked.Exchange(ref recording, 0);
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
        try { mouse = new(pullDown, isBoardMouse, log, threadId); Volatile.Write(ref mouseInputAvailable, true); }
        catch (Exception e) { log.Write($"Physical mouse monitoring unavailable; pull-down disabled: {e.Message}"); }
        using var movement = new Timer(_ =>
        {
            try { pullDown.Tick(Stopwatch.GetTimestamp()); }
            catch (Exception e) { pullDown.Stop(); log.Write($"Pull-down stopped: {e.Message}"); }
        }, null, 20, 20);
        ready.Set();
        try
        {
            while (GetMessage(out var msg, IntPtr.Zero, 0, 0) > 0)
            {
                if (msg.Id == 0x0312) EmergencyStop();
                else mouse?.Process(msg.Id, msg.Hwnd, msg.WParam, msg.LParam);
            }
        }
        finally { mouse?.Dispose(); Volatile.Write(ref mouseInputAvailable, false); if (registered) UnregisterHotKey(IntPtr.Zero, 1); UnhookWindowsHookEx(hook); }
    }
    private void EmergencyStop() { engine.Stop(); pullDown.Stop(); Emergency?.Invoke(); }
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
                    Volatile.Write(ref LastKey, (int)k.Vk);
                    if (down && k.Vk == 0x7B && (GetAsyncKeyState(0x11) & 0x8000) != 0 && (GetAsyncKeyState(0x12) & 0x8000) != 0) EmergencyStop();
                    else if (down && Volatile.Read(ref recording) != 0)
                    {
                        if (k.Vk != 0x7B) { Interlocked.Exchange(ref recording, 0); Recorded?.Invoke((int)k.Vk); }
                    }
                    else
                    {
                        // Do not feed this app's software output back into its own bindings/toggle.
                        if (k.Extra == SoftwareKeyboard.InputTag) return CallNextHookEx(hook, code, message, data);
                        bool wasArmed = pullDown.Armed;
                        if (!pullDown.ToggleKey((int)k.Vk, down)) engine.Key((int)k.Vk, down, timestamp);
                        else if (wasArmed != pullDown.Armed) PullDownToggled?.Invoke(pullDown.Armed);
                    }
                }
            }
            catch (Exception e) { engine.Stop(); pullDown.Stop(); log.Write($"Keyboard handling failed: {e.Message}"); }
        }
        return CallNextHookEx(hook, code, message, data); // Always preserve normal input, including injected key events.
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
