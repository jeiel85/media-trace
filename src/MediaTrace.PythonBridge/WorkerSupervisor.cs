using System.Diagnostics;

namespace MediaTrace.PythonBridge;

public sealed class WorkerSupervisor : IWorkerSupervisor, IDisposable
{
    private readonly string _pythonProjectRoot;
    private Process? _process;
    private WorkerState _state = WorkerState.NotStarted;

    public WorkerSupervisor(string pythonProjectRoot)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonProjectRoot);
        _pythonProjectRoot = pythonProjectRoot;
    }

    public WorkerState State => _state;

    public static (string FileName, string? Arguments) LocateWorker(string pythonProjectRoot)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonProjectRoot);

        string distExe = Path.Combine(pythonProjectRoot, "dist", "mediatrace-worker", "MediaTrace.Worker.exe");
        if (File.Exists(distExe))
            return (distExe, null);

        string onedirExe = Path.Combine(pythonProjectRoot, "dist", "mediatrace-worker", "MediaTrace.Worker.exe");
        if (File.Exists(onedirExe))
            return (onedirExe, null);

        string venvExe = Path.Combine(pythonProjectRoot, ".venv", "Scripts", "mediatrace-worker.exe");
        if (File.Exists(venvExe))
            return (venvExe, null);

        string venvPython = Path.Combine(pythonProjectRoot, ".venv", "Scripts", "python.exe");
        if (File.Exists(venvPython))
            return (venvPython, "-m mediatrace_worker");

        string uvExe = Path.Combine(pythonProjectRoot, ".venv", "Scripts", "uv.exe");
        if (File.Exists(uvExe))
            return (uvExe, "run mediatrace-worker");

        return ("python", "-m mediatrace_worker");
    }

    public async Task<WorkerProcess> StartAsync(CancellationToken ct)
    {
        if (_state is not WorkerState.NotStarted and not WorkerState.Stopped and not WorkerState.Faulted)
            throw new InvalidOperationException($"Cannot start worker in state {_state}");

        TransitionTo(WorkerState.Starting);

        try
        {
            var (fileName, arguments) = LocateWorker(_pythonProjectRoot);

            var psi = new ProcessStartInfo
            {
                FileName = fileName,
                Arguments = arguments ?? string.Empty,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = _pythonProjectRoot,
            };

            _process = Process.Start(psi)
                ?? throw new InvalidOperationException("Process.Start returned null");

            TransitionTo(WorkerState.Running);

            _ = Task.Run(() => MonitorProcessAsync(_process), ct);

            return new WorkerProcess
            {
                ProcessId = _process.Id,
                ExecutablePath = fileName,
                Arguments = arguments,
            };
        }
        catch (Exception)
        {
            TransitionTo(WorkerState.Faulted);
            throw;
        }
    }

    public async Task ShutdownAsync(CancellationToken ct)
    {
        if (_process is null || _process.HasExited)
        {
            TransitionTo(WorkerState.Stopped);
            return;
        }

        TransitionTo(WorkerState.Stopping);

        try
        {
            _process.CloseMainWindow();

            using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            cts.CancelAfter(TimeSpan.FromSeconds(5));

            try
            {
                await _process.WaitForExitAsync(cts.Token).ConfigureAwait(false);
            }
            catch (OperationCanceledException) when (!ct.IsCancellationRequested)
            {
                _process.Kill(entireProcessTree: true);
            }
        }
        finally
        {
            TransitionTo(WorkerState.Stopped);
        }
    }

    private void TransitionTo(WorkerState newState)
    {
        _state = newState;
    }

    private async Task MonitorProcessAsync(Process process)
    {
        try
        {
            await process.WaitForExitAsync().ConfigureAwait(false);

            if (_state is WorkerState.Running)
                TransitionTo(WorkerState.Faulted);
        }
        catch (ObjectDisposedException)
        {
        }
    }

    public void Dispose()
    {
        _process?.Dispose();
    }
}
