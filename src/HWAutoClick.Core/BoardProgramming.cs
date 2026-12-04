using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;

namespace HWAutoClick.Core;

public sealed record ProgrammingPort(string Port, string? UsbIdentity);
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
    public static string? FindBootloader(ProgrammingPort selected, IReadOnlyCollection<ProgrammingPort> before, IReadOnlyCollection<ProgrammingPort> now)
    {
        string? expected = BootloaderIdentity(selected.UsbIdentity);
        if (expected is null) return null; // Never guess a port for an unknown clone.
        var matches = now.Where(p => string.Equals(p.UsbIdentity, expected, StringComparison.OrdinalIgnoreCase) &&
            (p.Port.Equals(selected.Port, StringComparison.OrdinalIgnoreCase) || !before.Any(b => b.Port.Equals(p.Port, StringComparison.OrdinalIgnoreCase)))).ToArray();
        if (matches.Length > 1) throw new IOException("Multiple new bootloader ports found. Connect only the intended board and retry.");
        return matches.SingleOrDefault()?.Port;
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
        if (manifest.FirmwareVersion is not ("1.2.0" or "1.2.1") || manifest.ToolHashes is null) throw new InvalidDataException("Unsupported firmware package.");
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
            if (!File.Exists(Path.Combine(stage, "HWAutoClick.exe"))) throw new InvalidDataException("Installer payload lacks HWAutoClick.exe.");
            if (Directory.Exists(destination))
            { backup = destination + ".previous-" + Guid.NewGuid().ToString("N"); Directory.Move(destination, backup); }
            try { Directory.Move(stage, destination); }
            catch { if (backup is not null) Directory.Move(backup, destination); throw; }
            return backup; // Preserve previous files rather than deleting users' local additions.
        }
        finally { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
    }
}
