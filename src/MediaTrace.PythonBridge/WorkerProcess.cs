namespace MediaTrace.PythonBridge;

public sealed record WorkerProcess
{
    required public int ProcessId { get; init; }

    required public string ExecutablePath { get; init; }

    public string? Arguments { get; init; }
}
