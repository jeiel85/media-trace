using System.Collections.Concurrent;
using System.Text.Json;
using MediaTrace.Contracts;

namespace MediaTrace.PythonBridge;

/// <summary>Raised when the worker responds to a request with a non-null <c>error</c> payload.</summary>
public sealed class WorkerRpcException : Exception
{
    public WorkerRpcException(string code, string message, IDictionary<string, object?>? detail)
        : base(message)
    {
        Code = code;
        Detail = detail;
    }

    public string Code { get; }

    public IDictionary<string, object?>? Detail { get; }
}

/// <summary>
/// A framed request/response/event IPC client over a worker process's stdio pipes.
/// Owns a background read loop that correlates responses to pending requests by id
/// and republishes <c>event</c> frames via <see cref="EventReceived"/>. One instance
/// per worker process lifetime - construct after <see cref="IWorkerSupervisor.StartAsync"/>
/// returns, dispose (or let cancellation propagate) before/while shutting the worker down.
/// </summary>
public sealed class WorkerIpcClient : IAsyncDisposable
{
    private static readonly JsonSerializerOptions JsonOptions = CreateJsonOptions();

    private static JsonSerializerOptions CreateJsonOptions()
    {
        var options = new JsonSerializerOptions();
        options.Converters.Add(new ObjectToInferredTypesConverter());
        return options;
    }

    private readonly WorkerFrameReader _reader;
    private readonly WorkerFrameWriter _writer;
    private readonly ConcurrentDictionary<string, TaskCompletionSource<WorkerResponse>> _pending = new(StringComparer.Ordinal);
    private readonly CancellationTokenSource _readLoopCts = new();
    private Task? _readLoopTask;
    private string _protocol = "1.0";

    public WorkerIpcClient(Stream standardInput, Stream standardOutput)
    {
        _writer = new WorkerFrameWriter(standardInput);
        _reader = new WorkerFrameReader(standardOutput);
    }

    /// <summary>Raised for every <c>event</c> frame the worker sends (progress, evidence, completion).</summary>
    public event EventHandler<WorkerEvent>? EventReceived;

    /// <summary>
    /// Raised once if the read loop terminates unexpectedly (a framing error, or the
    /// worker closing stdout without a clean shutdown). Not raised on a normal,
    /// intentional <see cref="DisposeAsync"/>.
    /// </summary>
    public event EventHandler<Exception>? ReadLoopFaulted;

    /// <summary>The protocol version negotiated by the most recent successful <see cref="InitializeAsync"/> call.</summary>
    public string SelectedProtocol => _protocol;

    /// <summary>Starts the background frame-reading loop. Call once, after construction.</summary>
    public void Start()
    {
        _readLoopTask ??= Task.Run(() => ReadLoopAsync(_readLoopCts.Token));
    }

    public async Task<WorkerHandshakeV1> InitializeAsync(string hostVersion, string locale, CancellationToken ct)
    {
        var response = await SendRequestAsync(
            "worker.initialize",
            new Dictionary<string, object?>
            {
                ["supportedProtocolMin"] = "1.0",
                ["supportedProtocolMax"] = "1.0",
                ["hostVersion"] = hostVersion,
                ["locale"] = locale,
            },
            operationId: null,
            ct).ConfigureAwait(false);

        WorkerHandshakeV1 handshake = Deserialize<WorkerHandshakeV1>(response.Result);
        _protocol = handshake.SelectedProtocol;
        return handshake;
    }

    public async Task<IDictionary<string, object?>> SendAsync(
        string method, IDictionary<string, object?>? @params, string? operationId, CancellationToken ct)
    {
        WorkerResponse response = await SendRequestAsync(method, @params, operationId, ct).ConfigureAwait(false);
        return response.Result ?? new Dictionary<string, object?>();
    }

    public async Task CancelAsync(string operationId, string? reason, CancellationToken ct)
    {
        var cancel = new WorkerCancel { Protocol = _protocol, Kind = WorkerMessageKind.Cancel, OperationId = operationId, Reason = reason };
        byte[] payload = JsonSerializer.SerializeToUtf8Bytes<WorkerEnvelope>(cancel, JsonOptions);
        await _writer.WriteAsync(payload, ct).ConfigureAwait(false);
    }

    private async Task<WorkerResponse> SendRequestAsync(
        string method, IDictionary<string, object?>? @params, string? operationId, CancellationToken ct)
    {
        string id = Guid.NewGuid().ToString("D");
        var tcs = new TaskCompletionSource<WorkerResponse>(TaskCreationOptions.RunContinuationsAsynchronously);
        if (!_pending.TryAdd(id, tcs))
            throw new InvalidOperationException("Request id collision - this should never happen with GUIDs.");

        var request = new WorkerRequest
        {
            Protocol = _protocol,
            Kind = WorkerMessageKind.Request,
            Id = id,
            Method = method,
            OperationId = operationId,
            Params = @params ?? new Dictionary<string, object?>(),
        };

        await using CancellationTokenRegistration registration = ct.Register(static state =>
        {
            var (tcs, id, pending) = ((TaskCompletionSource<WorkerResponse>, string, ConcurrentDictionary<string, TaskCompletionSource<WorkerResponse>>))state!;
            pending.TryRemove(id, out _);
            tcs.TrySetCanceled();
        }, (tcs, id, _pending));

        try
        {
            byte[] payload = JsonSerializer.SerializeToUtf8Bytes<WorkerEnvelope>(request, JsonOptions);
            await _writer.WriteAsync(payload, ct).ConfigureAwait(false);
        }
        catch
        {
            _pending.TryRemove(id, out _);
            throw;
        }

        WorkerResponse response = await tcs.Task.ConfigureAwait(false);
        if (response.Error is { } error)
        {
            error.TryGetValue("code", out object? code);
            error.TryGetValue("message", out object? message);
            error.TryGetValue("detail", out object? detail);
            throw new WorkerRpcException(
                code as string ?? "RPC-000",
                message as string ?? "worker request failed",
                detail as IDictionary<string, object?>);
        }
        return response;
    }

    private async Task ReadLoopAsync(CancellationToken ct)
    {
        Exception? fault = null;
        try
        {
            while (!ct.IsCancellationRequested)
            {
                byte[]? frame = await _reader.ReadAsync(ct).ConfigureAwait(false);
                if (frame is null)
                {
                    // EOF on the worker's stdout. An OS pipe closing looks identical
                    // whether the worker exited cleanly or crashed/was killed - the one
                    // signal that distinguishes them is whether *this* class initiated
                    // shutdown (DisposeAsync cancels ct before awaiting this loop). If ct
                    // was never cancelled, nothing asked this connection to close, so an
                    // unexpected EOF is a crash, not a clean exit - fault instead of
                    // silently breaking, so ReadLoopFaulted actually fires and
                    // WorkerConnection recycles instead of handing out a dead client.
                    if (!ct.IsCancellationRequested)
                        fault = new IOException("the worker process closed its output stream unexpectedly");
                    break;
                }

                WorkerEnvelope? envelope;
                try
                {
                    envelope = JsonSerializer.Deserialize<WorkerEnvelope>(frame, JsonOptions);
                }
                catch (JsonException)
                {
                    continue; // malformed frame from an untrusted/faulty worker - skip, don't crash the loop
                }

                switch (envelope)
                {
                    case WorkerResponse response:
                        if (_pending.TryRemove(response.Id, out TaskCompletionSource<WorkerResponse>? tcs))
                            tcs.TrySetResult(response);
                        break;
                    case WorkerEvent evt:
                        EventReceived?.Invoke(this, evt);
                        break;
                }
            }
        }
        catch (OperationCanceledException)
        {
            // Intentional shutdown (DisposeAsync/CancellationToken) - not a fault.
        }
        catch (Exception ex)
        {
            fault = ex;
        }
        finally
        {
            foreach (KeyValuePair<string, TaskCompletionSource<WorkerResponse>> entry in _pending)
            {
                if (_pending.TryRemove(entry.Key, out TaskCompletionSource<WorkerResponse>? tcs))
                {
                    if (fault is not null)
                        tcs.TrySetException(fault);
                    else
                        tcs.TrySetCanceled(ct);
                }
            }
            if (fault is not null)
                ReadLoopFaulted?.Invoke(this, fault);
        }
    }

    /// <summary>
    /// Deserializes a loosely-typed envelope payload (e.g. a terminal
    /// <c>analysis.completed</c> event's <see cref="WorkerEvent.Payload"/>, which is
    /// shaped like <c>AnalysisResultV1</c>) into a strongly-typed contract DTO.
    /// Round-trips through JSON rather than casting because dictionary values are a
    /// mix of native CLR scalars and cloned <see cref="JsonElement"/>s for nested
    /// objects/arrays (see <see cref="ObjectToInferredTypesConverter"/>); both
    /// serialize back to equivalent JSON regardless of which one a given value is.
    /// </summary>
    public static T Deserialize<T>(IDictionary<string, object?>? dictionary)
    {
        byte[] json = JsonSerializer.SerializeToUtf8Bytes(dictionary ?? new Dictionary<string, object?>(), JsonOptions);
        return JsonSerializer.Deserialize<T>(json, JsonOptions)
            ?? throw new InvalidOperationException($"Worker response could not be parsed as {typeof(T).Name}.");
    }

    public async ValueTask DisposeAsync()
    {
        await _readLoopCts.CancelAsync().ConfigureAwait(false);
        if (_readLoopTask is not null)
        {
            try
            {
                await _readLoopTask.ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
            }
        }
        _readLoopCts.Dispose();
    }
}
