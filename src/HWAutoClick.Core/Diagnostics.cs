using System.Collections.Concurrent;
using System.Diagnostics;
namespace HWAutoClick.Core;
public sealed class Diagnostics
{
    private readonly ConcurrentQueue<string> entries = new();
    public bool Enabled { get; set; }
    private long sent, dropped;
    public long Sent => Interlocked.Read(ref sent);
    public long Dropped => Interlocked.Read(ref dropped);
    public string LastCommand { get; private set; } = "—";
    public void Write(string message)
    {
        entries.Enqueue($"{DateTimeOffset.Now:HH:mm:ss.fff} {message}");
        while (entries.Count > 300) entries.TryDequeue(out _);
    }
    public void Transmitted(Command c)
    {
        Interlocked.Increment(ref sent);
        LastCommand = $"{(char)c.Op} {c.Value}";
        if (Enabled)
        {
            long now = Stopwatch.GetTimestamp();
            Write($"TX {LastCommand}; key ticks={c.KeyTimestamp}, write-complete ticks={now}" +
                (c.KeyTimestamp != 0 ? $", app latency={Stopwatch.GetElapsedTime(c.KeyTimestamp, now).TotalMilliseconds:F3} ms" : ""));
        }
    }
    public void Drop() { Interlocked.Increment(ref dropped); Write("Host command queue full or disconnected: command dropped."); }
    public string Snapshot() => string.Join(Environment.NewLine, entries.ToArray());
}
