using System.Globalization;
using MediaTrace.PythonBridge;

namespace MediaTrace.App.Services;

/// <summary>
/// Owns the single Python worker process and its <see cref="WorkerIpcClient"/> for the
/// app's lifetime: lazily launches and initializes the worker on first use, and hands
/// out the same connected client to every caller afterward. ViewModels depend on this
/// rather than <see cref="IWorkerSupervisor"/> directly so they never have to reason
/// about launch/handshake sequencing themselves.
/// </summary>
public sealed class WorkerConnection(IWorkerSupervisor supervisor, string hostVersion) : IAsyncDisposable
{
    private readonly SemaphoreSlim _lock = new(1, 1);
    private WorkerIpcClient? _client;

    public async Task<WorkerIpcClient> EnsureConnectedAsync(CancellationToken ct)
    {
        if (_client is not null)
            return _client;

        await _lock.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            if (_client is not null)
                return _client;

            if (supervisor.State is not WorkerState.Running)
                await supervisor.StartAsync(ct).ConfigureAwait(false);

            var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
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

    public async ValueTask DisposeAsync()
    {
        if (_client is not null)
            await _client.DisposeAsync().ConfigureAwait(false);
        await supervisor.ShutdownAsync(CancellationToken.None).ConfigureAwait(false);
        _lock.Dispose();
    }
}
