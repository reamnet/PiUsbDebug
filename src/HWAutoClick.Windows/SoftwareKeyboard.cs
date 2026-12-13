using System.Runtime.InteropServices;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class SoftwareKeyboard(Diagnostics log, SoftwareKeyboard.SendInputs? send = null) : IKeyboardSink
{
    internal delegate uint SendInputs(uint count, Input[] inputs, int size);
    private readonly SendInputs sendInputs = send ?? SendInput;
    // Recognizable by our hook; other applications still receive the key normally.
    internal static readonly UIntPtr InputTag = (UIntPtr)0x48574624;
    [StructLayout(LayoutKind.Sequential)]
    internal struct KeyboardInput
    {
        public ushort Vk, Scan;
        public uint Flags, Time;
        public UIntPtr Extra;
    }
    // INPUT's union must include the larger MOUSEINPUT size (32 bytes on x64).
    [StructLayout(LayoutKind.Explicit, Size = 32)]
    internal struct InputUnion { [FieldOffset(0)] public KeyboardInput Keyboard; }
    [StructLayout(LayoutKind.Sequential)]
    internal struct Input { public uint Type; public InputUnion Data; }

    public bool TapF24()
    {
        if (!TapKey(0x87)) return false;
        log.Write("Software F24 press/release sent.");
        return true;
    }

    public bool TapKey(int key)
    {
        if (!KeyboardMacro.IsOutputKey(key)) return false;
        uint extended = key is KeyboardMacro.NumpadEnter or 0xA3 or 0xA5 or >= 0x21 and <= 0x28 or
            0x2C or 0x2D or 0x2E or 0x5B or 0x5C or 0x5D or 0x6F or 0x90 ? 1u : 0u;
        ushort vk = (ushort)(key == KeyboardMacro.NumpadEnter ? 0x0D : key);
        Input Make(uint flags) => new() { Type = 1, Data = new() { Keyboard = new() { Vk = vk, Flags = flags | extended, Extra = InputTag } } };
        // Submit down/up together: no held key or worker is left behind after a tap.
        var inputs = new[] { Make(0), Make(2) };
        uint sent = sendInputs(2, inputs, Marshal.SizeOf<Input>());
        if (sent != 2)
        {
            int error = Marshal.GetLastWin32Error();
            // A partially accepted pair must not leave the key down.
            if (sent == 1) sendInputs(1, [Make(2)], Marshal.SizeOf<Input>());
            log.Write($"Windows accepted {sent} of 2 keyboard events (Win32 {error}). Check the target application's elevation.");
            return false;
        }
        return true;
    }
    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint SendInput(uint count, Input[] inputs, int size);
}
