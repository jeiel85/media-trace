namespace MediaTrace.PythonBridge;

public interface IWorkerSupervisor
{
    public Task<WorkerProcess> StartAsync(CancellationToken ct);

    public Task ShutdownAsync(CancellationToken ct);

    public WorkerState State { get; }
}
