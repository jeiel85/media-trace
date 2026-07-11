using System.Globalization;

namespace MediaTrace.PythonBridge;

/// <summary>
/// Owns the single Python worker process and its <see cref="WorkerIpcClient"/> for the
/// app's lifetime: lazily launches and initializes the worker on first use, and hands
/// out the same connected client to every caller afterward. Callers depend on this
/// rather than <see cref="IWorkerSupervisor"/> directly so they never have to reason
/// about launch/handshake sequencing themselves.
///
/// MT-122 crash recovery: if the worker process crashes or the framed read loop
/// desyncs, <see cref="WorkerIpcClient.ReadLoopFaulted"/> fires and this class marks
/// itself for recycle - the next <see cref="EnsureConnectedAsync"/> call tears down the
/// dead client/process and starts a fresh one, instead of forever handing out a client
/// whose read loop can never complete another request (NFR-022: a worker crash must
/// not terminate the WPF host). Any request already in flight against the dead client
/// fails immediately via WorkerIpcClient's own pending-request rejection - callers'
/// existing exception handling (AnalyzeViewModel/DownloadQueueScheduler's catch blocks)
/// surfaces that as a normal operation failure.
/// </summary>
public sealed class WorkerConnection(IWorkerSupervisor supervisor, string hostVersion) : IAsyncDisposable
{
    private readonly SemaphoreSlim _lock = new(1, 1);
    private WorkerIpcClient? _client;
    private volatile bool _faulted;

    public async Task<WorkerIpcClient> EnsureConnectedAsync(CancellationToken ct)
    {
        if (_client is not null && !_faulted)
            return _client;

        await _lock.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            if (_client is not null && !_faulted)
                return _client;

            if (_client is not null)
            {
                _client.ReadLoopFaulted -= OnReadLoopFaulted;
                await _client.DisposeAsync().ConfigureAwait(false);
                await supervisor.ShutdownAsync(CancellationToken.None).ConfigureAwait(false);
                _client = null;
                _faulted = false;
            }

            if (supervisor.State is not WorkerState.Running)
                await supervisor.StartAsync(ct).ConfigureAwait(false);

            var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
            client.ReadLoopFaulted += OnReadLoopFaulted;
            client.Start();
            await client.InitializeAsync(hostVersion, CultureInfo.CurrentUICulture.Name, ct).ConfigureAwait(false);
            _client = client;
            return client;
        }
        finally
        {
            _lock.Release();
        }
    }

    private void OnReadLoopFaulted(object? sender, Exception fault) => _faulted = true;

    public async ValueTask DisposeAsync()
    {
        if (_client is not null)
        {
            _client.ReadLoopFaulted -= OnReadLoopFaulted;
            await _client.DisposeAsync().ConfigureAwait(false);
        }
        await supervisor.ShutdownAsync(CancellationToken.None).ConfigureAwait(false);
        _lock.Dispose();
    }
}
