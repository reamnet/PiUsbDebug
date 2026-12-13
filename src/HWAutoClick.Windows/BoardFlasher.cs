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
        log("Before reset: " + DescribePorts(before));
        ProgrammingPort? current = before.FirstOrDefault(p => p.Port.Equals(selected?.Port, StringComparison.OrdinalIgnoreCase));
        if (BoardProgramming.IsUnsupportedProMicro(current?.UsbIdentity ?? selected?.UsbIdentity))
            throw new IOException("This port identifies a 3.3V/8MHz Pro Micro. The bundled firmware requires the 5V/16MHz model.");

        if (selected?.UsbLocation is not null && current?.UsbLocation is not null &&
            !string.Equals(selected.UsbLocation, current.UsbLocation, StringComparison.OrdinalIgnoreCase))
            throw new IOException("The selected COM number has moved to another USB socket. Refresh ports and select the board again.");
        if (mode != UpgradeMode.WaitForReset && (current is null || !string.Equals(current.UsbIdentity, selected?.UsbIdentity, StringComparison.OrdinalIgnoreCase)))
            throw new IOException("The selected port disappeared or changed. Click Wait for double-reset to catch the next bootloader port.");

        ProgrammingPort bootloader;
        if (mode == UpgradeMode.SelectedBootloader || (mode == UpgradeMode.Automatic && BoardProgramming.IsBootloader(current?.UsbIdentity)))
        {
            if (BoardProgramming.BootloaderIdentity(current!.UsbIdentity) is not null)
                throw new IOException("The selected COM port is running the application. Use Upgrade firmware or Wait for double-reset.");
            bootloader = current;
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
                    await Task.Delay(100, waitCancellation).ConfigureAwait(false);
                    serial.DtrEnable = false; // Trigger the application USB core's Caterina reset.
                }
                catch (IOException e)
                {
                    // Windows may remove the application COM handle while the touch is completing.
                    log($"1200-baud reset on {current.Port}: {e.Message}. Continuing to watch USB ports.");
                }
                catch (UnauthorizedAccessException e)
                {
                    throw new IOException($"Windows denied access to {current.Port}. Close any other app using the port and retry.", e);
                }
            }
            else status("Double-tap the board’s reset now. The upgrader is watching for its bootloader.", true);

            bootloader = await WaitForBootloader(current, before, automaticReset, waitCancellation, status, log).ConfigureAwait(false);
        }

        string port = bootloader.Port;
        status($"Writing and verifying firmware {firmwareVersion} on {port}…", false);
        waitCancellation.ThrowIfCancellationRequested();
        log($"Programming {port}: ATmega32U4, firmware {firmwareVersion}. Signature and read-back verification enabled.");
        var result = await Upload(root, port, log).ConfigureAwait(false);
        // These failures occur before AVRDUDE sends any programming commands.
        if (result.ExitCode != 0 && BoardProgramming.FailedToOpenUploadPort(result.Output))
        {
            await Task.Delay(300).ConfigureAwait(false);
            if (ReadPorts().Contains(bootloader))
            {
                log($"Retrying {port} after Windows reported a port open or configuration error.");
                result = await Upload(root, port, log).ConfigureAwait(false);
            }
        }
        if (result.ExitCode != 0)
            throw new IOException(BoardProgramming.DescribeUploadFailure(port, result.ExitCode, result.Output));
        status($"Firmware {firmwareVersion} uploaded and verified. Wait for the application COM port before reconnecting.", false);
    }

    private static async Task<(int ExitCode, string Output)> Upload(string root, string port, Action<string> log)
    {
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
        return (process.ExitCode, string.Join("\n", output));
    }

    private static async Task<ProgrammingPort> WaitForBootloader(ProgrammingPort? selected, ProgrammingPort[] before, bool automaticReset,
        CancellationToken cancellation, Action<string, bool> status, Action<string> log)
    {
        var elapsed = Stopwatch.StartNew();
        bool disappeared = false;
        bool prompted = !automaticReset;
        string previous = DescribePorts(before);
        bool changed = false;
        ProgrammingPort? lastProbe = null;
        int attempts = 0;
        TimeSpan nextProbe = TimeSpan.Zero;
        TimeSpan deadline = TimeSpan.FromSeconds(automaticReset ? 38 : 30);
        while (elapsed.Elapsed < deadline)
        {
            cancellation.ThrowIfCancellationRequested();
            var ports = ReadPorts();
            string snapshot = DescribePorts(ports);
            if (snapshot != previous)
            {
                log($"+{elapsed.Elapsed.TotalSeconds:F1}s: {snapshot}");
                previous = snapshot;
                changed = true;
            }

            disappeared |= selected is not null && !ports.Any(p => p.Port.Equals(selected.Port, StringComparison.OrdinalIgnoreCase));
            string? found = BoardProgramming.FindBootloader(selected, before, ports, manualReset: prompted,
                selectedPortDisappeared: disappeared,
                probeSelectedInPlace: automaticReset && !prompted && elapsed.ElapsedMilliseconds >= 500);
            var candidate = ports.FirstOrDefault(p => p.Port == found);
            if (candidate != lastProbe)
            {
                lastProbe = candidate;
                attempts = 0;
                nextProbe = TimeSpan.Zero;
            }
            if (candidate is not null)
            {
                if (BoardProgramming.IsRecognizedBootloaderFor(selected, candidate))
                {
                    log($"Found recognized bootloader {candidate.UsbIdentity} on {candidate.Port}. Handing the port directly to AVRDUDE.");
                    return candidate;
                }
                if (attempts < 3 && elapsed.Elapsed >= nextProbe)
                {
                    attempts++;
                    if (ProbeSignature(candidate.Port, log) && ReadPorts().Contains(candidate)) return candidate;
                    nextProbe = elapsed.Elapsed + TimeSpan.FromMilliseconds(450);
                }
            }
            if (!prompted && elapsed.Elapsed >= TimeSpan.FromSeconds(8))
            {
                prompted = true;
                status("Double-tap the board’s reset now. Watching for its bootloader for 30 more seconds…", true);
                log("Automatic reset has not identified the bootloader. Waiting for a physical double-reset.");
            }
            await Task.Delay(75, cancellation).ConfigureAwait(false);
        }
        if (!changed)
            throw new IOException("Windows showed no COM-port or USB identity change during the reset watch. Check Device Manager while double-tapping reset to see whether a bootloader or an unrecognized USB device appears.");
        throw new IOException("USB ports changed, but a compatible bootloader could not be confirmed. The programmer log shows the ports and USB identities Windows reported.");
    }

    private static bool ProbeSignature(string port, Action<string> log)
    {
        // Read-only AVR109 's'. Leave the bootloader running for AVRDUDE's own signature check and verification.
        try
        {
            using var serial = new SerialPort(port, 57600) { DtrEnable = true, ReadTimeout = 250, WriteTimeout = 250 };
            serial.Open();
            serial.DiscardInBuffer();
            serial.Write("s");
            byte[] reply = new byte[3];
            for (int i = 0; i < reply.Length; i++) reply[i] = checked((byte)serial.ReadByte());
            log($"{port} AVR109 signature bytes: {Convert.ToHexString(reply)}.");
            return BoardProgramming.IsAtmega32U4BootSignature(reply);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or TimeoutException)
        {
            log($"{port} bootloader signature probe: {e.Message}");
            return false;
        }
    }

    private static string DescribePorts(ProgrammingPort[] ports) => ports.Length == 0 ? "No COM ports" :
        string.Join(", ", ports.Select(p => $"{p.Port} [{p.UsbIdentity ?? "USB ID unavailable"}; {p.UsbLocation ?? "USB location unavailable"}]"));

    private static ProgrammingPort[] ReadPorts() =>
        SerialDevices.Enumerate(includeUsbLocation: true).Select(p => new ProgrammingPort(p.Port, p.UsbIdentity, p.UsbLocation)).ToArray();
}
