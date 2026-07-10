namespace MediaTrace.PythonBridge;

public interface IWorkerSupervisor
{
    public Task<WorkerProcess> StartAsync(CancellationToken ct);

    public Task ShutdownAsync(CancellationToken ct);

    public WorkerState State { get; }

    /// <summary>The worker's raw stdin pipe. Valid only while <see cref="State"/> is Running.</summary>
    public Stream StandardInput { get; }

    /// <summary>The worker's raw stdout pipe. Valid only while <see cref="State"/> is Running.</summary>
    public Stream StandardOutput { get; }
}
