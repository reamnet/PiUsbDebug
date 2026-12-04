namespace HWAutoClick.Windows;

internal sealed class TriggerRecorder
{
    private sealed record Request(long Id, bool HidOnly);
    private Request? pending;

    public bool IsActive => Volatile.Read(ref pending) is not null;

    public void Start(long id, bool hidOnly) => Volatile.Write(ref pending, new Request(id, hidOnly));

    public void Cancel() => Volatile.Write(ref pending, null);

    public bool TryRecord(bool down, bool isHid, out long id)
    {
        var request = Volatile.Read(ref pending);
        id = 0;
        if (request is null || !down || (request.HidOnly && !isHid)) return false;
        if (Interlocked.CompareExchange(ref pending, null, request) != request) return false;
        id = request.Id;
        return true;
    }
}
