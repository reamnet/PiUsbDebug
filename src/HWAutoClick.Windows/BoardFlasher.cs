using System.Diagnostics;
using System.IO.Ports;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal enum UpgradeMode { Automatic, WaitForReset, SelectedBootloader }

internal static class BoardFlasher
{
    public static async Task Flash(string root, SerialDevice? selected, UpgradeMode mode, CancellationToken waitCancellation,
        Action<string, bool> status, Action<string> log)
    {
        string firmwareVersion = BoardProgramming.VerifyPackage(root);
        ProgrammingPort[] before = ReadPorts();
        ProgrammingPort? current = before.FirstOrDefault(p => p.Port.Equals(selected?.Port, StringComparison.OrdinalIgnoreCase));
        if (BoardProgramming.IsUnsupportedProMicro(current?.UsbIdentity ?? selected?.UsbIdentity))
            throw new IOException("This port identifies a 3.3V/8MHz Pro Micro. The bundled firmware requires the 5V/16MHz model.");

        if (mode != UpgradeMode.WaitForReset && (current is null || !string.Equals(current.UsbIdentity, selected?.UsbIdentity, StringComparison.OrdinalIgnoreCase)))
            throw new IOException("The selected port disappeared or changed. Click Wait for double-reset to catch the next bootloader port.");

        string port;
        if (mode == UpgradeMode.SelectedBootloader || (mode == UpgradeMode.Automatic && BoardProgramming.IsBootloader(current?.UsbIdentity)))
        {
            if (BoardProgramming.BootloaderIdentity(current!.UsbIdentity) is not null)
                throw new IOException("The selected COM port is running the application. Use Upgrade firmware or Wait for double-reset.");
            port = current.Port;
        }
        else
        {
            bool automaticReset = mode == UpgradeMode.Automatic && BoardProgramming.BootloaderIdentity(current?.UsbIdentity) is not null;
            if (automaticReset)
            {
                status($"Resetting the board on {current!.Port}…", true);
                waitCancellation.ThrowIfCancellationRequested();
                try
                {
                    using var serial = new SerialPort(current.Port, 1200) { DtrEnable = true };
                    serial.Open();
                    serial.DtrEnable = false; // Trigger the application USB core's Caterina reset.
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException)
                {
                    throw new IOException($"Could not reset {current.Port}. Close other serial tools, or click Wait for double-reset.", e);
                }
            }
            else status("Double-tap the board’s reset now. The upgrader is watching for its bootloader.", true);

            var elapsed = Stopwatch.StartNew();
            bool selectedPortDisappeared = false;
            string? found = null;
            TimeSpan wait = TimeSpan.FromSeconds(automaticReset ? 15 : 30);
            while (elapsed.Elapsed < wait)
            {
                waitCancellation.ThrowIfCancellationRequested();
                var ports = ReadPorts();
                selectedPortDisappeared |= current is not null && !ports.Any(p => p.Port.Equals(current.Port, StringComparison.OrdinalIgnoreCase));
                found = BoardProgramming.FindBootloader(current, before, ports, manualReset: !automaticReset,
                    selectedPortDisappeared: selectedPortDisappeared);
                if (found is not null) break;
                await Task.Delay(75, waitCancellation).ConfigureAwait(false);
            }
            port = found ?? throw new IOException(automaticReset
                ? "The automatic reset did not expose a matching bootloader. Click Wait for double-reset and reset the board when prompted."
                : "No supported bootloader appeared in 30 seconds. Check the USB data cable and repeat the double-reset. For a custom bootloader USB ID, use Advanced with its live bootloader COM port.");
        }

        status($"Writing and verifying firmware {firmwareVersion} on {port}…", false);
        waitCancellation.ThrowIfCancellationRequested();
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
        async Task<string> Read(StreamReader reader)
        {
            var output = new System.Text.StringBuilder();
            while (await reader.ReadLineAsync().ConfigureAwait(false) is string line)
            {
                log(line);
                output.AppendLine(line);
            }
            return output.ToString();
        }
        var stdout = Read(process.StandardOutput);
        var stderr = Read(process.StandardError);
        using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        try { await process.WaitForExitAsync(timeout.Token).ConfigureAwait(false); }
        catch (OperationCanceledException)
        {
            process.Kill(true); await process.WaitForExitAsync().ConfigureAwait(false);
            await Task.WhenAll(stdout, stderr).ConfigureAwait(false);
            throw new IOException("Upload timed out. The sketch may be incomplete. Retry with Wait for double-reset.");
        }
        string[] output = await Task.WhenAll(stdout, stderr).ConfigureAwait(false);
        if (process.ExitCode != 0)
            throw new IOException(BoardProgramming.DescribeUploadFailure(port, process.ExitCode, string.Join("\n", output)));
        status($"Firmware {firmwareVersion} uploaded and verified. Wait for the application COM port before reconnecting.", false);
    }

    private static ProgrammingPort[] ReadPorts() =>
        SerialDevices.Enumerate().Select(p => new ProgrammingPort(p.Port, p.UsbIdentity)).ToArray();
}
