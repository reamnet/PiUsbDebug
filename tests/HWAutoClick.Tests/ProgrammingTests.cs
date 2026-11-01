using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using HWAutoClick.Core;

static class ProgrammingTests
{
    public static void Run(Action<bool, string> check)
    {
        void Reject(Action action, string name)
        {
            bool rejected = false;
            try { action(); } catch (InvalidDataException) { rejected = true; }
            check(rejected, name);
        }
        var selected = new ProgrammingPort("COM4", "VID_1B4F&PID_9206");
        var boot = new ProgrammingPort("COM8", "VID_1B4F&PID_9205");
        check(BoardProgramming.FindBootloader(selected, [selected], [boot]) == "COM8", "Programmer follows a new matching Pro Micro bootloader port");
        check(BoardProgramming.FindBootloader(selected, [selected, boot], [boot]) is null, "Programmer does not select another board's preexisting bootloader port");
        check(BoardProgramming.FindBootloader(selected, [selected], [new("COM4", boot.UsbIdentity)]) == "COM4", "Programmer supports a bootloader returning on the same COM number");
        check(BoardProgramming.FindBootloader(new("COM4", null), [selected], [boot]) is null, "Unknown USB identities require explicit manual bootloader selection");
        check(BoardProgramming.FindBootloader(selected, [selected], [new("COM8", "VID_1B4F&PID_9203")]) is null, "Automatic reset does not select a 3.3V Pro Micro bootloader");
        bool ambiguous = false;
        try { BoardProgramming.FindBootloader(selected, [selected], [boot, new("COM9", boot.UsbIdentity)]); } catch (IOException) { ambiguous = true; }
        check(ambiguous, "Multiple new matching bootloaders stop automatic programming");
        var args = BoardProgramming.UploadArguments("C:/a path/avrdude.conf", "C:/a path/firmware.hex", "COM12");
        check(args.Contains("flash:w:C:/a path/firmware.hex:i") && args.Contains("atmega32u4") && args.Contains("avr109") && args.Contains("-D") && !args.Any(a => a is "-V" or "-F" or "-e") && !args.Any(a => a.Contains("eeprom", StringComparison.OrdinalIgnoreCase)), "Upload arguments retain signature/read-back verification and avoid EEPROM/fuse/chip erase");
        Reject(() => BoardProgramming.UploadArguments("config", "hex", "COM1 -F"), "Malformed COM port rejected");

        const string hex = ":0400000001020304F2\n:00000001FF\n";
        check(BoardProgramming.ValidateHex(hex) == 4, "Firmware parser accepts a checksummed application HEX");
        Reject(() => BoardProgramming.ValidateHex(hex.Replace("F2", "F3")), "Bad firmware checksum rejected before programming");
        Reject(() => BoardProgramming.ValidateHex(hex.Split('\n')[0]), "Truncated firmware without EOF rejected");
        Reject(() => BoardProgramming.ValidateHex(":01700000018E\n:00000001FF\n"), "Firmware cannot write the bootloader region");
        Reject(() => BoardProgramming.ValidateHex(hex + ":0400000001020304F2\n"), "HEX data after EOF rejected");
        Reject(() => BoardProgramming.ValidateHex(":0400000001020304F2\n" + hex), "Overlapping firmware records rejected");
        Reject(() => BoardProgramming.ValidateHex(":020000040001F9\n" + hex), "Extended addresses outside application flash rejected");
        string dir = Path.Combine(Path.GetTempPath(), "hwac-setup-tests-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try
        {
            var source = Path.Combine(dir, "source"); Directory.CreateDirectory(source);
            File.WriteAllText(Path.Combine(source, "HWAutoClick.exe"), "new app");
            var tools = Path.Combine(source, "programmer"); Directory.CreateDirectory(tools);
            File.WriteAllText(Path.Combine(source, "HWAutoClick.hex"), hex);
            File.WriteAllText(Path.Combine(tools, "avrdude.exe"), "tool");
            File.WriteAllText(Path.Combine(tools, "avrdude.conf"), "configuration");
            string Hash(string file) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(file)));
            File.WriteAllText(Path.Combine(tools, "manifest.json"), JsonSerializer.Serialize(new {
                firmwareVersion = "1.2.0", firmwareSha256 = Hash(Path.Combine(source, "HWAutoClick.hex")),
                toolHashes = new Dictionary<string,string> { ["avrdude.exe"] = Hash(Path.Combine(tools, "avrdude.exe")), ["avrdude.conf"] = Hash(Path.Combine(tools, "avrdude.conf")) }
            }));
            BoardProgramming.VerifyPackage(source); check(true, "Firmware and programmer package hashes verify together");
            File.AppendAllText(Path.Combine(tools, "avrdude.exe"), "changed");
            Reject(() => BoardProgramming.VerifyPackage(source), "Modified programmer executable rejected before use");
            string destination = Path.Combine(dir, "installed"); Directory.CreateDirectory(destination);
            File.WriteAllText(Path.Combine(destination, "HWAutoClick.exe"), "old app");
            File.WriteAllText(Path.Combine(destination, "user-note.txt"), "keep me");
            string? backup = SetupFiles.Install(source, destination);
            check(File.ReadAllText(Path.Combine(destination, "HWAutoClick.exe")) == "new app" && backup is not null && File.ReadAllText(Path.Combine(backup, "user-note.txt")) == "keep me", "Software upgrade installs new files and preserves previous local files in a backup");
            string empty = Path.Combine(dir, "empty"); Directory.CreateDirectory(empty);
            Reject(() => SetupFiles.Install(empty, destination), "Incomplete installer payload does not replace installed app");
            check(File.ReadAllText(Path.Combine(destination, "HWAutoClick.exe")) == "new app", "Failed staging leaves the previous installation intact");
            MemoryStream Archive(string name)
            {
                var stream = new MemoryStream();
                using (var archive = new ZipArchive(stream, ZipArchiveMode.Create, true))
                using (var writer = new StreamWriter(archive.CreateEntry(name).Open(), Encoding.UTF8)) writer.Write("payload");
                stream.Position = 0; return stream;
            }
            foreach (string name in new[] { "../escape", "..\\escape", "/escape", "C:/escape", "sub/../../escape" })
            {
                using var archive = Archive(name);
                Reject(() => SetupFiles.Extract(archive, Path.Combine(dir, "unpack")), "Installer rejects escaping archive path: " + name);
            }
            using var valid = Archive("docs/guide.txt");
            SetupFiles.Extract(valid, Path.Combine(dir, "unpack"));
            check(File.ReadAllText(Path.Combine(dir, "unpack/docs/guide.txt")) == "payload", "Installer extracts nested payload files");
        }
        finally { Directory.Delete(dir, true); }
    }
}
