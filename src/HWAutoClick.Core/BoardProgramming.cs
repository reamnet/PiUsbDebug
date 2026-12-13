using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;

namespace HWAutoClick.Core;

public sealed record ProgrammingPort(string Port, string? UsbIdentity, string? UsbLocation = null);
public static class BoardProgramming
{
    public const int ApplicationFlashSize = 28672; // 32 KB minus Caterina's 4 KB bootloader.
    public static string? BootloaderIdentity(string? applicationIdentity) => applicationIdentity?.ToUpperInvariant() switch
    {
        "VID_1B4F&PID_9206" => "VID_1B4F&PID_9205", // SparkFun Pro Micro 5V/16MHz
        "VID_2341&PID_8036" => "VID_2341&PID_0036", // Leonardo
        "VID_2341&PID_8037" => "VID_2341&PID_0037", // Micro
        "VID_2A03&PID_8036" => "VID_2A03&PID_0036",
        "VID_2A03&PID_8037" => "VID_2A03&PID_0037",
        _ => null
    };
    public static bool IsBootloader(string? usbIdentity) => usbIdentity?.ToUpperInvariant() is
        "VID_1B4F&PID_9205" or "VID_2341&PID_0036" or "VID_2341&PID_0037" or "VID_2A03&PID_0036" or "VID_2A03&PID_0037";

    public static bool IsUnsupportedProMicro(string? usbIdentity) => usbIdentity?.ToUpperInvariant() is
        "VID_1B4F&PID_9203" or "VID_1B4F&PID_9204";

    public static string? FindBootloader(ProgrammingPort? selected, IReadOnlyCollection<ProgrammingPort> before,
        IReadOnlyCollection<ProgrammingPort> now, bool manualReset = false, bool selectedPortDisappeared = false, bool probeSelectedInPlace = false)
    {
        string? expected = BootloaderIdentity(selected?.UsbIdentity);
        if (expected is null && !manualReset) return null;
        // An unknown application port must leave or become a recognized bootloader before we follow a new port.
        bool originalStillPresent = expected is null && selected is not null &&
            now.Any(p => Same(p.Port, selected.Port) && Same(p.UsbIdentity, selected.UsbIdentity));
        string? match = null;
        foreach (var candidate in now)
        {
            if (IsUnsupportedProMicro(candidate.UsbIdentity)) continue;

            bool sameLocation = selected?.UsbLocation is not null && Same(selected.UsbLocation, candidate.UsbLocation);
            if (selected?.UsbLocation is not null && candidate.UsbLocation is not null && !sameLocation) continue;

            bool samePort = selected is not null && Same(selected.Port, candidate.Port);
            bool returned = samePort && selectedPortDisappeared;
            if (originalStillPresent && !returned) continue;
            bool changedIdentity = samePort && selected!.UsbIdentity is not null && !Same(selected.UsbIdentity, candidate.UsbIdentity);
            if (before.Any(p => Same(p.Port, candidate.Port)) && !returned && !changedIdentity) continue;

            // The sketch supplies its own VID/PID. A clone's factory loader can use a different one.
            // Keep location-matched alternatives and a returning selected COM port eligible for inspection.
            if (!IsRecognizedBootloaderFor(selected, candidate) && !sameLocation && !returned) continue;
            if (match is not null) throw new IOException("More than one possible bootloader appeared. Disconnect other boards and try again.");
            match = candidate.Port;
        }
        if (match is not null || !probeSelectedInPlace || selected is null || expected is null) return match;

        // Some Windows drivers keep the original COM entry throughout a reset. Probe only the explicitly
        // selected endpoint after a 1200-baud touch. Its application ID always requires an AVR109 signature.
        return now.FirstOrDefault(p => Same(p.Port, selected.Port) && Same(p.UsbIdentity, selected.UsbIdentity) &&
            Same(p.UsbLocation, selected.UsbLocation))?.Port;
    }

    public static bool IsRecognizedBootloaderFor(ProgrammingPort? application, ProgrammingPort candidate)
    {
        if (!IsBootloader(candidate.UsbIdentity)) return false;
        bool sameSocket = application?.UsbLocation is not null && Same(application.UsbLocation, candidate.UsbLocation);
        if (application?.UsbLocation is not null && candidate.UsbLocation is not null && !sameSocket) return false;

        string? expected = BootloaderIdentity(application?.UsbIdentity);
        return expected is null || Same(expected, candidate.UsbIdentity) || sameSocket;
    }

    public static string? PhysicalUsbLocation(string locationPaths)
    {
        foreach (string path in locationPaths.Split('\0', StringSplitOptions.RemoveEmptyEntries))
        {
            // Composite application interfaces add USBMI(n) below the physical USB socket.
            var match = System.Text.RegularExpressions.Regex.Match(path, @"^(.+#USB\([0-9A-F]+\))(?:#USBMI\([0-9A-F]+\))?$",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (match.Success) return match.Groups[1].Value;
        }
        return null;
    }

    public static bool IsAtmega32U4BootSignature(ReadOnlySpan<byte> response) =>
        response is [0x87, 0x95, 0x1E]; // AVR109 's' returns the signature in reverse order.

    private static bool Same(string? a, string? b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

    public static bool FailedToOpenUploadPort(string output) =>
        output.Contains("cannot open port", StringComparison.OrdinalIgnoreCase) ||
        output.Contains("cannot set buffers for", StringComparison.OrdinalIgnoreCase) ||
        output.Contains("cannot set com-state for", StringComparison.OrdinalIgnoreCase) ||
        output.Contains("cannot set initial timeout for", StringComparison.OrdinalIgnoreCase);

    public static string DescribeUploadFailure(string port, int exitCode, string output)
    {
        bool Contains(string value) => output.Contains(value, StringComparison.OrdinalIgnoreCase);

        if (Contains("verification error") || Contains("verification mismatch"))
            return $"Read-back verification failed on {port}. Check the USB cable, then retry with Wait for double-reset.";
        var reportedSignature = System.Text.RegularExpressions.Regex.Match(output, @"device signature\s*=\s*0x([0-9a-f]{6})",
            System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        if (reportedSignature.Success && reportedSignature.Groups[1].Value.ToUpperInvariant() is not ("000000" or "FFFFFF" or "1E9587"))
            return $"The chip on {port} reported 0x{reportedSignature.Groups[1].Value}. Select the intended 5V/16MHz ATmega32U4 Pro Micro.";
        if (FailedToOpenUploadPort(output) || Contains("can't open device"))
            return $"Windows exposed bootloader port {port}, but AVRDUDE could not open or configure it. Close other serial tools and retry Upgrade firmware.";
        if (Contains("signature") || Contains("butterfly_recv") || Contains("butterfly_send") ||
            Contains("unable to write") || Contains("initialization failed"))
            return $"The Caterina bootloader did not stay in communication on {port}. Click Wait for double-reset, then double-tap reset when prompted.";
        return $"AVRDUDE exited with code {exitCode} on {port}. See the programmer log for details.";
    }

    public static string[] UploadArguments(string config, string hex, string port)
    {
        if (!port.StartsWith("COM", StringComparison.OrdinalIgnoreCase) || !int.TryParse(port.AsSpan(3), out int number) || number < 1 || port[3..].Any(c => c is < '0' or > '9'))
            throw new InvalidDataException("Select a Windows COM port.");
        // Default AVRDUDE signature and read-back verification stay enabled.
        // No EEPROM, fuse, lock, bootloader, force-signature, or chip-erase operations.
        return ["-C", config, "-p", "atmega32u4", "-c", "avr109", "-P", port, "-b", "57600", "-D", "-U", $"flash:w:{hex}:i"];
    }
    public static int ValidateHex(string text)
    {
        bool eof = false;
        uint upper = 0;
        var addresses = new HashSet<uint>();
        foreach (string raw in text.Split('\n'))
        {
            string line = raw.Trim();
            if (line.Length == 0) continue;
            if (eof || !line.StartsWith(':')) throw new InvalidDataException("Invalid Intel HEX record or data after EOF.");
            byte[] bytes;
            try { bytes = Convert.FromHexString(line[1..]); }
            catch (FormatException e) { throw new InvalidDataException("Invalid HEX encoding.", e); }
            if (bytes.Length < 5 || bytes.Length != bytes[0] + 5 || bytes.Sum(b => b) % 256 != 0)
                throw new InvalidDataException("HEX length/checksum failed.");
            uint address = (uint)(bytes[1] << 8 | bytes[2]);
            switch (bytes[3])
            {
                case 0:
                    for (uint i = 0; i < bytes[0]; i++)
                    {
                        uint absolute = upper + address + i;
                        if (absolute >= ApplicationFlashSize || !addresses.Add(absolute))
                            throw new InvalidDataException("HEX overlaps data or the bootloader/reserved flash region.");
                    }
                    break;
                case 1 when bytes[0] == 0 && address == 0: eof = true; break;
                case 2 when bytes[0] == 2 && address == 0: upper = (uint)(bytes[4] << 8 | bytes[5]) << 4; break;
                case 4 when bytes[0] == 2 && address == 0: upper = (uint)(bytes[4] << 8 | bytes[5]) << 16; break;
                default: throw new InvalidDataException("Unsupported HEX record.");
            }
        }
        if (!eof || addresses.Count == 0) throw new InvalidDataException("Firmware HEX is empty or incomplete.");
        return addresses.Count;
    }
    public static string VerifyPackage(string root)
    {
        var manifest = JsonSerializer.Deserialize<ProgrammingManifest>(File.ReadAllText(Path.Combine(root, "programmer", "manifest.json")), new JsonSerializerOptions(JsonSerializerDefaults.Web))
            ?? throw new InvalidDataException("Missing programmer manifest.");
        if (manifest.FirmwareVersion is not ("1.2.0" or "1.2.1" or "1.3.0" or "1.4.0" or "1.5.0" or "1.6.0" or "1.6.1") || manifest.ToolHashes is null) throw new InvalidDataException("Unsupported firmware package.");
        void Verify(string path, string? hash)
        {
            using var file = File.OpenRead(path);
            if (hash is null || !Convert.ToHexString(SHA256.HashData(file)).Equals(hash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException($"Integrity check failed: {Path.GetFileName(path)}");
        }
        Verify(Path.Combine(root, "HWAutoClick.hex"), manifest.FirmwareSha256);
        foreach (string name in new[] { "avrdude.exe", "avrdude.conf" })
        {
            if (!manifest.ToolHashes.TryGetValue(name, out string? hash)) throw new InvalidDataException("Incomplete tool manifest.");
            Verify(Path.Combine(root, "programmer", name), hash);
        }
        ValidateHex(File.ReadAllText(Path.Combine(root, "HWAutoClick.hex")));
        return manifest.FirmwareVersion;
    }
    private sealed record ProgrammingManifest(string FirmwareVersion, string FirmwareSha256, Dictionary<string, string> ToolHashes);
}

public static class SetupFiles
{
    public static void Extract(Stream zip, string destination)
    {
        string root = Path.GetFullPath(destination) + Path.DirectorySeparatorChar;
        using var archive = new ZipArchive(zip, ZipArchiveMode.Read, true);
        foreach (var entry in archive.Entries)
        {
            string relative = entry.FullName.Replace('\\', '/');
            if (relative.Split('/').Any(p => p is ".." or "." || p.Contains(':')) || relative.StartsWith('/'))
                throw new InvalidDataException("Unsafe installer archive path.");
            string path = Path.GetFullPath(Path.Combine(root, relative));
            if (!path.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Archive path escapes installation.");
            if (entry.Name.Length == 0) { Directory.CreateDirectory(path); continue; }
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            using var input = entry.Open();
            using var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write);
            input.CopyTo(output);
        }
    }
    public static string? Install(string source, string destination)
    {
        string stage = destination + ".install-" + Guid.NewGuid().ToString("N");
        string? backup = null;
        try
        {
            Directory.CreateDirectory(stage);
            foreach (string file in Directory.EnumerateFiles(source, "*", SearchOption.AllDirectories))
            {
                string target = Path.Combine(stage, Path.GetRelativePath(source, file));
                Directory.CreateDirectory(Path.GetDirectoryName(target)!); File.Copy(file, target);
            }
            if (!File.Exists(Path.Combine(stage, "HWAC.exe"))) throw new InvalidDataException("Installer payload lacks HWAC.exe.");
            if (Directory.Exists(destination))
            { backup = destination + ".previous-" + Guid.NewGuid().ToString("N"); Directory.Move(destination, backup); }
            try { Directory.Move(stage, destination); }
            catch { if (backup is not null) Directory.Move(backup, destination); throw; }
            return backup; // Preserve previous files rather than deleting users' local additions.
        }
        finally { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
    }
}
