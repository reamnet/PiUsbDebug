namespace HWAutoClick.Windows;

internal sealed class TriggerRecorder
{
    private sealed record Request(long Id, bool HidOnly, int ArmedAt);
    private Request? pending;

    public bool IsActive => Volatile.Read(ref pending) is not null;

    public void Start(long id, bool hidOnly, int armedAt) => Volatile.Write(ref pending, new Request(id, hidOnly, armedAt));

    public void Cancel() => Volatile.Write(ref pending, null);

    public bool TryRecord(bool down, bool isHid, int eventTime, out long id)
    {
        var request = Volatile.Read(ref pending);
        id = 0;
        // WM_INPUT and keyboard hook timestamps share the Windows tick clock. A queued click that
        // opened the recorder can arrive on the hook thread after the UI has armed the request.
        if (request is null || !down || (request.HidOnly && !isHid) || unchecked(eventTime - request.ArmedAt) <= 0)
            return false;
        if (Interlocked.CompareExchange(ref pending, null, request) != request) return false;
        id = request.Id;
        return true;
    }
}
