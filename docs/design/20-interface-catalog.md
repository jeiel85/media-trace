# 20. Interface Catalog

## Host use cases

```csharp
public interface IAnalyzePageUseCase
{
    Task<AnalysisJobSnapshot> ExecuteAsync(AnalyzePageCommand command, IProgress<AnalysisEvent> progress, CancellationToken cancellationToken);
}

public interface ICreateDownloadPlanUseCase
{
    Task<DownloadPlan> ExecuteAsync(CreateDownloadPlanCommand command, CancellationToken cancellationToken);
}

public interface IQueueDownloadUseCase
{
    Task<DownloadJobSnapshot> ExecuteAsync(QueueDownloadCommand command, CancellationToken cancellationToken);
}
```

## Python bridge

```csharp
public interface IPythonWorkerSupervisor : IAsyncDisposable
{
    Task<WorkerHandshake> EnsureStartedAsync(CancellationToken cancellationToken);
    Task<TResponse> InvokeAsync<TRequest,TResponse>(string method, TRequest request, WorkerOperationOptions options, CancellationToken cancellationToken);
    IAsyncEnumerable<WorkerEvent> ReadEventsAsync(CancellationToken cancellationToken);
    Task CancelAsync(OperationId operationId, CancellationToken cancellationToken);
    Task RecycleAsync(WorkerRecycleReason reason, CancellationToken cancellationToken);
}
```

## Worker method contracts

| Method | Request | Result |
|---|---|---|
| worker.initialize | WorkerInitializeV1 | WorkerHandshakeV1 |
| worker.health | empty | WorkerHealthV1 |
| worker.selfTest | WorkerSelfTestRequestV1 | WorkerSelfTestResultV1 |
| analysis.start | WorkerAnalysisRequestV1 | accepted operation descriptor |
| browser.open/rescan/close | browser session contracts | browser state |
| download.start | WorkerDownloadRequestV1 | accepted operation descriptor |
| diagnostics.snapshot | diagnostic policy | redacted snapshot descriptor |

Long-running methods return acceptance, then events and one terminal result event.

## Secret store

```csharp
public interface ISecretStore
{
    Task<SecretReferenceId> StoreAsync(SecretPurpose purpose, ReadOnlyMemory<byte> plaintext, DateTimeOffset? expiresAtUtc, CancellationToken cancellationToken);
    Task<IAsyncDisposableSecretLease<ReadOnlyMemory<byte>>> AcquireAsync(SecretReferenceId id, CancellationToken cancellationToken);
    Task DeleteAsync(SecretReferenceId id, CancellationToken cancellationToken);
}
```

## Python plugin hooks

The canonical hooks are in `31-python-plugin-sdk.md`. Plugin models are versioned separately from internal worker classes.


## v4.0 security interfaces

```csharp
public interface INetworkTargetPolicy { Task<ValidatedTarget> ValidateAsync(Uri uri, CancellationToken ct); }
public interface IWorkerLeaseService { Task<WorkerLeaseDescriptor> CreateReadOnceAsync(...); Task<JobDirectoryLease> CreateJobDirectoryAsync(...); }
public interface IProcessTreeSupervisor { Task<SupervisedProcess> StartInJobAsync(...); }
public interface IDiagnosticRedactor { RedactedDiagnostic RedactAndVerify(object input, IReadOnlyCollection<string> canaries); }
```

The worker contract never includes the final output root. Engine and analyzer enums come from `contracts/enum-registry-v1.json`.
