using System.Diagnostics;
using System.Runtime.Versioning;
using MediaTrace.Security;

namespace MediaTrace.PythonBridge;

[SupportedOSPlatform("windows")]
public sealed class WorkerSupervisor : IWorkerSupervisor, IDisposable
{
    private readonly string _pythonProjectRoot;
    private readonly ProcessTreeGuard _processTreeGuard;
    private Process? _process;
    private WorkerState _state = WorkerState.NotStarted;
    private CancellationTokenSource? _monitorCts;

    public WorkerSupervisor(string pythonProjectRoot)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonProjectRoot);
        _pythonProjectRoot = pythonProjectRoot;
        _processTreeGuard = new ProcessTreeGuard("MediaTrace.Worker");
    }

    public WorkerSupervisor(string pythonProjectRoot, ProcessTreeGuard processTreeGuard)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonProjectRoot);
        ArgumentNullException.ThrowIfNull(processTreeGuard);
        _pythonProjectRoot = pythonProjectRoot;
        _processTreeGuard = processTreeGuard;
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

            _processTreeGuard.AssignProcess(_process.Handle);

            TransitionTo(WorkerState.Running);

            _monitorCts?.Dispose();
            _monitorCts = new CancellationTokenSource();
            _ = Task.Run(() => MonitorProcessAsync(_process, _monitorCts.Token), _monitorCts.Token);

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
            _monitorCts?.Cancel();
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

    public async Task CancelAsync(CancellationToken ct)
    {
        if (_state is not WorkerState.Running and not WorkerState.Starting)
            return;

        await ShutdownAsync(ct).ConfigureAwait(false);
    }

    private void TransitionTo(WorkerState newState)
    {
        _state = newState;
    }

    private async Task MonitorProcessAsync(Process process, CancellationToken ct)
    {
        try
        {
            await process.WaitForExitAsync(ct).ConfigureAwait(false);

            if (_state is WorkerState.Running)
                TransitionTo(WorkerState.Faulted);
        }
        catch (OperationCanceledException)
        {
        }
        catch (ObjectDisposedException)
        {
        }
    }

    public void Dispose()
    {
        _monitorCts?.Dispose();
        _process?.Dispose();
        _processTreeGuard.Dispose();
    }
}
