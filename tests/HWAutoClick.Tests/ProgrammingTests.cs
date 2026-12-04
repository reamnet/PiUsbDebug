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
        check(BoardProgramming.FindBootloader(new("COM4", null), [selected], [boot]) is null, "Automatic reset requires a known application USB identity");
        check(BoardProgramming.FindBootloader(selected, [selected], [new("COM8", "VID_1B4F&PID_9203")]) is null, "Automatic reset does not select a 3.3V Pro Micro bootloader");
        bool ambiguous = false;
        try { BoardProgramming.FindBootloader(selected, [selected], [boot, new("COM9", boot.UsbIdentity)]); } catch (IOException) { ambiguous = true; }
        check(ambiguous, "Multiple new matching bootloaders stop automatic programming");
        var unknownApplication = new ProgrammingPort("COM4", null);
        check(BoardProgramming.FindBootloader(unknownApplication, [unknownApplication], [boot], manualReset: true) == "COM8",
            "Double-reset watch follows a newly appeared known bootloader for a generic application port");
        check(BoardProgramming.FindBootloader(unknownApplication, [unknownApplication], [unknownApplication, boot], manualReset: true) is null,
            "Double-reset watch waits for the selected generic application port to leave");
        check(BoardProgramming.FindBootloader(null, [boot], [boot], manualReset: true) is null,
            "Double-reset watch never uses a bootloader that was already on an unrelated port");
        var reused = new ProgrammingPort("com4", boot.UsbIdentity);
        check(BoardProgramming.FindBootloader(unknownApplication, [unknownApplication], [reused], manualReset: true) is null &&
            BoardProgramming.FindBootloader(unknownApplication, [unknownApplication], [reused], manualReset: true,
                selectedPortDisappeared: true) == "com4",
            "A generic COM number is reused only after the watcher sees the application port disappear");
        check(BoardProgramming.FindBootloader(null, [], [new("COM8", "VID_1B4F&PID_9203")], manualReset: true) is null &&
            BoardProgramming.IsUnsupportedProMicro("vid_1b4f&pid_9204"),
            "Double-reset watch and explicit selection reject known 3.3V/8MHz Pro Micro identities");
        ambiguous = false;
        try { BoardProgramming.FindBootloader(null, [], [boot, new("COM9", boot.UsbIdentity)], manualReset: true); }
        catch (IOException) { ambiguous = true; }
        check(ambiguous, "Manual reset watch stops when two matching bootloaders appear");

        const string socket = "PCIROOT(0)#PCI(1400)#USBROOT(0)#USB(3)#USB(2)";
        var application = new ProgrammingPort("COM8", "VID_1B4F&PID_9206", socket);
        var cloneLoader = new ProgrammingPort("COM11", "VID_2341&PID_0036", socket);
        var otherSocket = cloneLoader with { UsbLocation = socket + "#USB(1)" };
        check(BoardProgramming.PhysicalUsbLocation(socket + "#USBMI(0)\0") == socket &&
            BoardProgramming.PhysicalUsbLocation(socket) == socket &&
            BoardProgramming.PhysicalUsbLocation("PCIROOT(0)#PCI(1400)#USBROOT(0)") is null,
            "Composite application and bootloader resolve to the physical USB socket, excluding hub-only paths");
        check(BoardProgramming.FindBootloader(application, [application], [cloneLoader]) == "COM11",
            "SparkFun sketch on COM8 can lead to a Leonardo factory bootloader at the same USB socket");
        var reportedLoader = cloneLoader with { Port = "COM4" };
        check(BoardProgramming.FindBootloader(application, [application], [reportedLoader]) == "COM4" &&
            BoardProgramming.IsRecognizedBootloaderFor(application, reportedLoader),
            "The reported COM8-to-COM4 transition goes directly to AVRDUDE without opening a signature probe");
        check(!BoardProgramming.IsRecognizedBootloaderFor(application, otherSocket) &&
            !BoardProgramming.IsRecognizedBootloaderFor(application, reportedLoader with { UsbLocation = null }),
            "A different bootloader USB ID requires the original physical socket for direct upload");
        check(!BoardProgramming.IsRecognizedBootloaderFor(application, reportedLoader with { UsbIdentity = "VID_1234&PID_5678" }) &&
            !BoardProgramming.IsRecognizedBootloaderFor(application, application),
            "Unknown USB IDs and the application port still require a read-only probe");
        check(BoardProgramming.FindBootloader(application, [application], [otherSocket]) is null &&
            BoardProgramming.FindBootloader(application, [application], [otherSocket with { UsbIdentity = boot.UsbIdentity }]) is null,
            "Another physical socket cannot match even with the expected bootloader VID/PID");
        check(BoardProgramming.FindBootloader(application, [application], [cloneLoader with { UsbIdentity = "VID_1234&PID_5678" }]) == "COM11" &&
            BoardProgramming.FindBootloader(application, [application], [cloneLoader with { UsbIdentity = "VID_1B4F&PID_9203" }]) is null,
            "An alternate USB ID can be probed at the same socket while a known 8 MHz board remains excluded");
        check(BoardProgramming.FindBootloader(application, [application], [application]) is null &&
            BoardProgramming.FindBootloader(application, [application], [application], selectedPortDisappeared: true) == "COM8",
            "An unchanged application port is eligible for a signature probe only after re-enumeration");
        check(BoardProgramming.FindBootloader(application, [application], [application], probeSelectedInPlace: true) == "COM8" &&
            BoardProgramming.FindBootloader(application, [application], [application, cloneLoader], probeSelectedInPlace: true) == "COM11",
            "After a software reset the selected COM can be probed in place while a new matching USB endpoint takes priority");
        check(BoardProgramming.IsAtmega32U4BootSignature([0x87, 0x95, 0x1e]) &&
            !BoardProgramming.IsAtmega32U4BootSignature([0x0f, 0x95, 0x1e]) &&
            !BoardProgramming.IsAtmega32U4BootSignature([0x87, 0x95]),
            "The read-only AVR109 probe requires the complete ATmega32U4 signature");
        const string transportFailure = "Error: unable to write: sorry no info avail\nError: butterfly_send(pgm, L, 1) failed";
        check(BoardProgramming.DescribeUploadFailure("COM8", 1, transportFailure).Contains("Wait for double-reset"),
            "The captured AVRDUDE transport error suggests watching for the bootloader before resetting");
        check(BoardProgramming.DescribeUploadFailure("COM8", 1, "Device signature = 0x1e950f\n" + transportFailure).Contains("0x1e950f"),
            "A real signature mismatch takes precedence over bootloader cleanup errors");
        check(BoardProgramming.DescribeUploadFailure("COM8", 1, "Verification error\n" + transportFailure).Contains("Read-back verification failed"),
            "A post-write verification error takes precedence over bootloader cleanup errors");
        check(BoardProgramming.FailedToOpenUploadPort("Error: cannot open port COM4: A device attached to the system is not functioning.") &&
            BoardProgramming.FailedToOpenUploadPort("Error: cannot set com-state for COM4") &&
            !BoardProgramming.FailedToOpenUploadPort("Verification error\n" + transportFailure),
            "Only pre-programming serial setup failures qualify for retrying the same bootloader port");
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
