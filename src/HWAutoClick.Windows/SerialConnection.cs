using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO.Ports;
using System.Security.Cryptography;
using HWAutoClick.Core;

namespace HWAutoClick.Windows;

internal sealed class SerialConnection : ICommandSink, IMotionSink, IDisposable
{
    private const int HeartbeatIntervalMs = 250;
    private const int BoardLeaseMs = 1000;
    private readonly ConcurrentQueue<(Command Command, int Generation)> queue = new();
    private readonly AutoResetEvent wake = new(false);
    private readonly CancellationTokenSource cancellation = new();
    private readonly Diagnostics log;
    private readonly Task worker;
    private SerialPort? serial;
    private int queued, generation, stopRequested, scanRequested = 1;
    private TaskCompletionSource? disconnectRequested;
    private readonly MotionMailbox motionMailbox = new();
    private volatile bool connected;
    private volatile bool autoConnect;
    private volatile bool manualDisconnect;
    private string? connectPort;
    private uint? rememberedId;
    private readonly object settingsGate = new();
    private volatile SerialDevice[] devices = [];
    private DeviceIdentity? identity;
    private BoardLedSettings? ledSettings;
    private BoardUsbName? usbName;
    private string status = "Finding boards…";
    private string? activePort;
    private long lastReply, lastHeartbeat, lastQuery;
    private string input = "";
    private readonly byte[] outputFrame = new byte[Protocol.FrameSize];
    public event Action? ConnectionLost;
    public event Action<uint, string>? Paired;
    public bool Connected => connected;
    public bool MotionReady => connected && Identity?.SupportsMotion == true &&
        devices.Any(d => d.Port == ActivePort && d.UsbIdentity is not null);
    public bool IsBoardMouse(string path) => devices.Any(d => d.UsbIdentity is not null &&
        (d.LikelyBoard || d.Port == ActivePort) && path.Contains(d.UsbIdentity, StringComparison.OrdinalIgnoreCase));
    public SerialDevice[] Devices => devices;
    public DeviceIdentity? Identity => Volatile.Read(ref identity);
    public BoardLedSettings? LedSettings => Volatile.Read(ref ledSettings);
    public BoardUsbName? UsbName => Volatile.Read(ref usbName);
    public string Status => Volatile.Read(ref status);
    public string? ActivePort => Volatile.Read(ref activePort);
    public SerialConnection(Diagnostics diagnostics)
    {
        log = diagnostics;
        worker = Task.Factory.StartNew(Run, CancellationToken.None, TaskCreationOptions.LongRunning, TaskScheduler.Default);
    }
    public void Settings(bool automatic, uint? id)
    {
        lock (settingsGate) { autoConnect = automatic; rememberedId = id; }
        wake.Set();
    }
    public void Refresh() { Interlocked.Exchange(ref scanRequested, 1); manualDisconnect = false; wake.Set(); }
    public void Connect(string port)
    {
        manualDisconnect = false;
        Volatile.Write(ref connectPort, port);
        EmergencyStop();
    }

    public void Disconnect() => _ = DisconnectAsync();

    public Task DisconnectAsync()
    {
        manualDisconnect = true;
        Interlocked.Exchange(ref connectPort, null);
        var request = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var pending = Interlocked.CompareExchange(ref disconnectRequested, request, null);
        EmergencyStop();
        return (pending ?? request).Task;
    }
    public bool TrySend(Command command)
    {
        int epoch = Volatile.Read(ref generation);
        if (!connected) { log.Drop(); return false; }
        if (command.Op == 'F' && Identity?.SupportsF24 != true)
        { log.Drop(); log.Write("F24 board output needs firmware 1.2.0 or newer. Use software F24 or update firmware."); return false; }
        if (command.Op == 'L' && Identity?.SupportsLeds != true) return false;
        if (command.Op == 'N' && (Identity is not { SupportsUsbName: true } board ||
            command.Value > (ushort)(board.SupportsUsbMouse ? BoardUsbMode.Mouse : BoardUsbMode.Input))) return false;
        if (Interlocked.Increment(ref queued) > 128) { Interlocked.Decrement(ref queued); log.Drop(); EmergencyStop(); return false; }
        queue.Enqueue((command, epoch)); wake.Set(); return true;
    }
    public void EmergencyStop()
    {
        StopMotion();
        Interlocked.Increment(ref generation); Interlocked.Exchange(ref stopRequested, 1); wake.Set();
    }
    public bool TryMove(sbyte x, sbyte y)
    {
        if (!MotionReady) return false;
        // Latest value only: motion must never build a backlog and replay after button release.
        motionMailbox.Offer(x, y);
        wake.Set(); return true;
    }
    public void StopMotion() => motionMailbox.Clear();
    private void Write(Command command)
    {
        if (command.CursorWiggle && Identity?.SupportsCursorWiggle != true)
            command = command with { CursorWiggle = false };
        Protocol.Encode(command, outputFrame);
        serial!.Write(outputFrame, 0, outputFrame.Length);
        log.Transmitted(command);
    }
    private static SerialPort Open(string port)
    {
        var s = new SerialPort(port, 115200, Parity.None, 8, StopBits.One)
        { DtrEnable = true, RtsEnable = false, Handshake = System.IO.Ports.Handshake.None, ReadTimeout = 120, WriteTimeout = 100, NewLine = "\n" };
        try { s.Open(); return s; } catch { s.Dispose(); throw; }
    }
    private DeviceIdentity? Handshake(SerialPort port, bool requireArmed = false)
    {
        // Only identity requests, never mouse commands, until firmware is verified.
        var frame = new byte[Protocol.FrameSize]; Protocol.Encode(Command.Identify, frame);
        var until = Stopwatch.StartNew();
        string buffer = "";
        while (until.ElapsedMilliseconds < 1500 && !cancellation.IsCancellationRequested)
        {
            port.Write(frame, 0, frame.Length);
            try
            {
                buffer += port.ReadLine();
                if (Protocol.TryIdentity(buffer, out var found) && found is not null && (!requireArmed || found.Armed)) return found;
                buffer = "";
            }
            catch (TimeoutException) { buffer = ""; }
        }
        return null;
    }
    private void Attach(string port, bool explicitlySelected)
    {
        Close();
        serial = Open(port);
        var found = Handshake(serial) ?? throw new IOException("No compatible HWAC/1 firmware response. See firmware setup guide.");
        uint? wanted; lock (settingsGate) wanted = rememberedId;
        if (!explicitlySelected && wanted.HasValue && found.Id != wanted.Value) throw new IOException("Board identity does not match the remembered board.");
        if (!found.Paired)
        {
            if (!explicitlySelected) throw new IOException("Unpaired firmware found. Select its port and click Connect to pair it.");
            uint id;
            do { id = BitConverter.ToUInt32(RandomNumberGenerator.GetBytes(4)); } while (id is 0 or uint.MaxValue);
            Write(new((byte)'P', (ushort)id)); Write(new((byte)'Q', (ushort)(id >> 16)));
            found = Handshake(serial) ?? throw new IOException("Pairing did not complete; reconnect and retry.");
            if (found.Id != id) throw new IOException("Board pairing response did not match.");
        }
        if (!explicitlySelected && wanted.HasValue && found.Id != wanted.Value) throw new IOException("Unexpected board identity.");
        Arm(found.Id, port);
        lock (settingsGate) rememberedId = found.Id;
        Paired?.Invoke(found.Id, port);
    }

    private void Arm(uint expectedId, string port)
    {
        serial!.DiscardInBuffer();
        Write(Command.ReleaseAll); // Clear prior output before accepting fresh input.
        var armed = Handshake(serial, requireArmed: true);
        if (armed is null || armed.Id != expectedId) throw new IOException("Board did not arm with the expected identity.");
        Volatile.Write(ref identity, armed);
        Volatile.Write(ref activePort, port);
        input = "";
        lastReply = lastHeartbeat = lastQuery = Stopwatch.GetTimestamp();
        connected = true;
        if (armed.SupportsLeds) Write(Command.ReadLeds);
        if (armed.SupportsUsbName) Write(BoardUsbName.Read);
        SetStatus($"Connected: {port} · firmware {armed.Firmware} · board {armed.IdText}");
    }

    private void Recover()
    {
        string port = ActivePort!;
        uint expectedId = Identity!.Id;
        PauseBoardOutput();
        SetStatus($"Restoring board connection on {port}…");
        serial!.DiscardInBuffer();
        var found = Handshake(serial);
        if (found is null || found.Id != expectedId)
            throw new IOException("The current port did not respond with the expected board identity.");
        Arm(expectedId, port);
    }

    private void PauseBoardOutput()
    {
        bool wasConnected = connected;
        connected = false;
        Volatile.Write(ref ledSettings, null);
        Volatile.Write(ref usbName, null);
        Interlocked.Increment(ref generation);
        StopMotion();
        while (queue.TryDequeue(out _)) Interlocked.Decrement(ref queued);
        if (wasConnected) ConnectionLost?.Invoke();
    }

    private void Close()
    {
        bool wasConnected = connected;
        PauseBoardOutput();
        if (serial is not null)
        {
            try { if (wasConnected && serial.IsOpen) Write(Command.ReleaseAll); } catch (Exception e) { log.Write($"Release on disconnect failed: {e.Message}; firmware lease will release buttons."); }
            try { serial.Dispose(); } catch (Exception e) { log.Write($"Serial close failed: {e.Message}"); }
            serial = null;
        }
        Volatile.Write(ref activePort, null);
    }
    private void Scan()
    {
        devices = SerialDevices.Enumerate();
        if (connected || manualDisconnect || !autoConnect) return;
        uint? wanted; lock (settingsGate) wanted = rememberedId;
        var matches = new List<string>();
        foreach (var candidate in devices.Where(d => d.LikelyBoard))
        {
            if (cancellation.IsCancellationRequested || manualDisconnect) return;
            try
            {
                using var p = Open(candidate.Port);
                var id = Handshake(p);
                if (id is null) continue;
                if (id.Paired && (!wanted.HasValue || id.Id == wanted)) matches.Add(candidate.Port);
                else if (!id.Paired) SetStatus($"Unpaired board on {candidate.Port}. Select it and click Connect to pair.");
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException or TimeoutException)
            { log.Write($"Probe {candidate.Port}: {e.Message}"); }
        }
        if (manualDisconnect) return;
        if (matches.Count == 1) Attach(matches[0], false);
        else if (matches.Count > 1) SetStatus("Multiple matching boards. Select the intended COM port and Connect.");
        else if (wanted.HasValue) SetStatus($"Waiting for paired board {wanted.Value:X8}. No other board will be selected automatically.");
        else if (devices.Length == 0) SetStatus("No serial devices. Plug in the Pro Micro; see Firmware setup.");
    }
    private bool ReadHealth()
    {
        if (serial!.BytesToRead == 0) return true;
        bool armed = true;
        input += serial.ReadExisting();
        if (input.Length > 2048) throw new IOException("Oversized device response.");
        int end;
        while ((end = input.IndexOf('\n')) >= 0)
        {
            string line = input[..end]; input = input[(end + 1)..];
            if (Identity?.SupportsLeds == true && BoardLedSettings.TryParse(line, out var leds))
            {
                Volatile.Write(ref ledSettings, leds);
                continue;
            }
            if (Identity is { SupportsUsbName: true } board && BoardUsbName.Parse(line, board.SupportsUsbMouse) is { } name)
            {
                Volatile.Write(ref usbName, name);
                continue;
            }
            if (!Protocol.TryIdentity(line, out var found) || found is null) continue;
            if (found.Id != Identity?.Id)
            {
                PauseBoardOutput(); // The new identity must not receive a release/arm command on close.
                throw new IOException("Board identity changed; reconnecting safely.");
            }
            armed &= found.Armed;
            Volatile.Write(ref identity, found);
            lastReply = Stopwatch.GetTimestamp();
        }
        return armed;
    }
    private void Run()
    {
        var nextScan = DateTime.MinValue;
        try
        {
            while (!cancellation.IsCancellationRequested)
            {
                try
                {
                    if (Interlocked.Exchange(ref disconnectRequested, null) is { } disconnect)
                    {
                        try { Close(); SetStatus("Disconnected by user."); }
                        finally { disconnect.TrySetResult(); }
                    }
                    var port = Interlocked.Exchange(ref connectPort, null);
                    if (port is not null) Attach(port, true);
                    if (Interlocked.Exchange(ref scanRequested, 0) != 0 || (!connected && DateTime.UtcNow >= nextScan))
                    { Scan(); nextScan = DateTime.UtcNow.AddSeconds(3); }
                    if (connected)
                    {
                        bool armed = ReadHealth();
                        long now = Stopwatch.GetTimestamp();
                        if (!armed || Stopwatch.GetElapsedTime(lastHeartbeat, now).TotalMilliseconds >= BoardLeaseMs ||
                            Stopwatch.GetElapsedTime(lastReply, now).TotalSeconds > 3)
                        {
                            Recover();
                            continue;
                        }
                        if (Interlocked.Exchange(ref stopRequested, 0) != 0) Write(Command.ReleaseAll);
                        if (Stopwatch.GetElapsedTime(lastHeartbeat, now).TotalMilliseconds >= HeartbeatIntervalMs)
                        {
                            Write(Command.Heartbeat);
                            lastHeartbeat = now;
                        }
                        if (Stopwatch.GetElapsedTime(lastQuery, now).TotalMilliseconds >= 1000)
                        {
                            Write(Command.Identify);
                            if (LedSettings is null && Identity?.SupportsLeds == true) Write(Command.ReadLeds);
                            if (UsbName is null && Identity?.SupportsUsbName == true) Write(BoardUsbName.Read);
                            lastQuery = now;
                        }
                        for (int batch = 0; batch < 32 && queue.TryDequeue(out var item); batch++)
                        {
                            Interlocked.Decrement(ref queued);
                            if (item.Generation == Volatile.Read(ref generation) && !item.Command.Cancellation.IsCancellationRequested) Write(item.Command);
                            if (Volatile.Read(ref stopRequested) != 0) break;
                        }
                        if (motionMailbox.TryTake(out var motion) && Volatile.Read(ref stopRequested) == 0 && MotionReady)
                            Write(motion);
                        if (!queue.IsEmpty) wake.Set();
                    }
                    else while (queue.TryDequeue(out _)) Interlocked.Decrement(ref queued);
                }
                catch (Exception e)
                { Close(); SetStatus($"Disconnected: {e.Message}"); nextScan = DateTime.UtcNow.AddSeconds(3); }
                wake.WaitOne(connected ? 10 : 250); // Wake is signaled immediately for input; this is idle/health polling only.
            }
        }
        finally
        {
            Close();
            Interlocked.Exchange(ref disconnectRequested, null)?.TrySetCanceled();
        }
    }
    private void SetStatus(string text) { Volatile.Write(ref status, text); log.Write(text); }
    public void Dispose()
    {
        cancellation.Cancel(); wake.Set();
        // Discovery and serial writes have bounded timeouts. Keep the UI responsive during ordinary operation.
        worker.GetAwaiter().GetResult();
        wake.Dispose(); cancellation.Dispose();
    }
}
