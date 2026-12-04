using System.Diagnostics;
using System.IO.Ports;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal static class BoardFlasher
{
    public static async Task Flash(string root, SerialDevice selected, bool bootloaderMode, Action<string> log)
    {
        string firmwareVersion = BoardProgramming.VerifyPackage(root);
        var before = SerialDevices.Enumerate().Select(p => new ProgrammingPort(p.Port, p.UsbIdentity)).ToArray();
        if (!before.Any(p => p.Port.Equals(selected.Port, StringComparison.OrdinalIgnoreCase)))
            throw new IOException("Selected port is no longer connected. Refresh and select the board again.");
        string port = selected.Port;
        if (!bootloaderMode)
        {
            if (BoardProgramming.BootloaderIdentity(selected.UsbIdentity) is null)
                throw new IOException("This board's USB identity is not recognized for automatic reset. Use manual bootloader mode and explicitly select its bootloader COM port.");
            log($"Resetting selected board on {port} into its factory bootloader…");
            await Task.Run(() =>
            {
                using var serial = new SerialPort(port, 1200) { DtrEnable = true, ReadTimeout = 250, WriteTimeout = 250 };
                serial.Open(); serial.DtrEnable = false; // Standard Caterina 1200-baud touch.
            });
            var elapsed = Stopwatch.StartNew();
            string? found = null;
            while (elapsed.Elapsed < TimeSpan.FromSeconds(15))
            {
                await Task.Delay(80);
                var now = SerialDevices.Enumerate().Select(p => new ProgrammingPort(p.Port, p.UsbIdentity)).ToArray();
                found = BoardProgramming.FindBootloader(new(selected.Port, selected.UsbIdentity), before, now);
                if (found is not null) break;
            }
            port = found ?? throw new IOException("No matching bootloader port appeared. Double-reset the board, select manual bootloader mode, refresh, and choose its bootloader port.");
        }
        log($"Programming {port}: ATmega32U4, firmware {firmwareVersion}. Signature and read-back verification enabled.");
        var start = new ProcessStartInfo(Path.Combine(root, "programmer", "avrdude.exe"))
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
            WorkingDirectory = Path.Combine(root, "programmer")
        };
        foreach (string argument in BoardProgramming.UploadArguments(Path.Combine(root, "programmer", "avrdude.conf"), Path.Combine(root, "HWAutoClick.hex"), port))
            start.ArgumentList.Add(argument);
        using var process = new Process { StartInfo = start };
        process.Start();
        async Task Read(StreamReader reader)
        {
            string? line;
            while ((line = await reader.ReadLineAsync()) is not null) log(line);
        }
        Task stdout = Read(process.StandardOutput), stderr = Read(process.StandardError);
        using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        try { await process.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException)
        {
            process.Kill(true); await process.WaitForExitAsync();
            await Task.WhenAll(stdout, stderr);
            throw new IOException("Upload timed out. The application may be incomplete; retry using the factory bootloader. Do not disconnect during a normal upload.");
        }
        await Task.WhenAll(stdout, stderr);
        if (process.ExitCode != 0) throw new IOException($"AVRDUDE failed (exit {process.ExitCode}). Read the log; check the bootloader port and retry. Firmware was not confirmed.");
        log("Upload and read-back verification completed. Wait for the application COM port, then Refresh and Connect / pair selected in HWAutoClick.");
    }
}
