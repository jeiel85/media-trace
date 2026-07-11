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

    /// <summary>
    /// The worker process's raw stdin pipe, for a framed IPC client to write requests
    /// to. This is the process's actual base stream (bypassing StreamWriter's text
    /// encoding), safe to use directly as long as nothing else writes to
    /// <see cref="Process.StandardInput"/> concurrently.
    /// </summary>
    public Stream StandardInput =>
        (_process ?? throw new InvalidOperationException("Worker process has not been started")).StandardInput.BaseStream;

    /// <summary>
    /// The worker process's raw stdout pipe, for a framed IPC client to read
    /// responses/events from. Must be accessed before any code reads through
    /// <see cref="Process.StandardOutput"/>'s own StreamReader (e.g. ReadLine()),
    /// which buffers internally and would silently consume bytes this stream would
    /// otherwise see.
    /// </summary>
    public Stream StandardOutput =>
        (_process ?? throw new InvalidOperationException("Worker process has not been started")).StandardOutput.BaseStream;

    public static (string FileName, string? Arguments) LocateWorker(string pythonProjectRoot)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(pythonProjectRoot);

        // Packaged release layout: build-portable-package.ps1 stages the PyInstaller onedir worker
        // at <app>/worker/MediaTrace.Worker.exe, and App.ResolvePythonProjectRoot passes the app
        // base directory as pythonProjectRoot there. Probe that first; without it the packaged app
        // never finds its worker and falls through to a system "python" that portable users lack.
        string packagedExe = Path.Combine(pythonProjectRoot, "worker", "MediaTrace.Worker.exe");
        if (File.Exists(packagedExe))
            return (packagedExe, null);

        // MediaTrace.Worker.spec's COLLECT step names its onedir output "MediaTrace.Worker"
        // (see python/MediaTrace.Worker.spec and scripts/build-python-worker.ps1's
        // $workerDirectory), so PyInstaller writes to dist/MediaTrace.Worker/, not
        // dist/mediatrace-worker/ - this previously checked the same wrong,
        // lowercase-hyphenated path twice and would never find a real onedir build.
        string distExe = Path.Combine(pythonProjectRoot, "dist", "MediaTrace.Worker", "MediaTrace.Worker.exe");
        if (File.Exists(distExe))
            return (distExe, null);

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

    /// <summary>
    /// Builds the worker's <see cref="ProcessStartInfo"/> with the framed-stdio pipes
    /// redirected and the child's <c>LOCALAPPDATA</c> pinned to the host's resolved
    /// known-folder path. The worker derives its lease root from that env var
    /// (python/src/mediatrace_worker/core/leases.py's <c>leases_root()</c>), while the
    /// host's LeaseManager default root uses the same
    /// <c>Environment.GetFolderPath(SpecialFolder.LocalApplicationData)</c>; pinning makes
    /// both resolve %LOCALAPPDATA%\MediaTrace\leases from one value even when the ambient
    /// env var and the known-folder API would otherwise diverge (redirected/overridden
    /// profile), which fails the job-directory lease with SEC-001 ("resolved job directory
    /// escapes the lease root").
    /// </summary>
    public static ProcessStartInfo BuildStartInfo(string fileName, string? arguments, string workingDirectory)
    {
        var psi = new ProcessStartInfo
        {
            FileName = fileName,
            Arguments = arguments ?? string.Empty,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            WorkingDirectory = workingDirectory,
        };
        psi.EnvironmentVariables["LOCALAPPDATA"] =
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        return psi;
    }

    public async Task<WorkerProcess> StartAsync(CancellationToken ct)
    {
        if (_state is not WorkerState.NotStarted and not WorkerState.Stopped and not WorkerState.Faulted)
            throw new InvalidOperationException($"Cannot start worker in state {_state}");

        TransitionTo(WorkerState.Starting);

        try
        {
            var (fileName, arguments) = LocateWorker(_pythonProjectRoot);

            var psi = BuildStartInfo(fileName, arguments, _pythonProjectRoot);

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
