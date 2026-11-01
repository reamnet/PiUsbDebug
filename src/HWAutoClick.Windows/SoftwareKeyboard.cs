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
        Input Make(uint flags) => new() { Type = 1, Data = new() { Keyboard = new() { Vk = 0x87, Flags = flags, Extra = InputTag } } };
        // Submit down/up together: no held key or worker is left behind after a tap.
        var inputs = new[] { Make(0), Make(2) };
        uint sent = sendInputs(2, inputs, Marshal.SizeOf<Input>());
        if (sent != 2)
        {
            int error = Marshal.GetLastWin32Error();
            // A partially accepted pair must not leave F24 down.
            if (sent == 1) sendInputs(1, [Make(2)], Marshal.SizeOf<Input>());
            log.Write($"Software F24 was not fully delivered (Win32 {error}). Windows may block input to an elevated application.");
            return false;
        }
        log.Write("Software F24 press/release sent.");
        return true;
    }
    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint SendInput(uint count, Input[] inputs, int size);
}
