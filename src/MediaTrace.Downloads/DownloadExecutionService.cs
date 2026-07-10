using System.Text.Json;
using MediaTrace.Contracts;
using MediaTrace.PythonBridge;
using MediaTrace.Security;

namespace MediaTrace.Downloads;

/// <summary>The outcome of one <see cref="DownloadExecutionService.ExecuteAsync"/> attempt.</summary>
public sealed record DownloadExecutionResult
{
    /// <summary>"Completed", "Failed" or "Cancelled".</summary>
    public required string State { get; init; }

    /// <summary>The typed error code (e.g. "DL-003") when <see cref="State"/> is "Failed".</summary>
    public string? ErrorCode { get; init; }

    /// <summary>A safe, redacted description of the failure, when present.</summary>
    public string? ErrorMessage { get; init; }

    /// <summary>Whether the same plan is worth reattempting versus needing a fresh analysis.</summary>
    public bool IsRetryable { get; init; }

    /// <summary>Where the finished output ended up (the job directory's temporary file), on success.</summary>
    public string? OutputPath { get; init; }

    /// <summary>
    /// The job directory minted for this attempt - always set once the request was sent,
    /// regardless of outcome, so a caller can clean it up (via
    /// <see cref="MediaTrace.Security.LeaseManager.RevokeJobDirectory"/>) even on failure.
    /// </summary>
    public required string JobDirectoryPath { get; init; }
}

/// <summary>
/// Drives one <c>download.start</c> attempt end to end: mints leases via
/// <see cref="WorkerExecutionRequestBuilder"/>, sends the request, and awaits the
/// worker's terminal <c>download.completed</c>/<c>download.failed</c>/<c>download.cancelled</c>
/// event. This service does not itself own any queue/persistence state (that is
/// GOAL 10's scheduler).
/// </summary>
public sealed class DownloadExecutionService(LeaseManager leaseManager)
{
    private static readonly JsonSerializerOptions JsonOptions = CreateJsonOptions();

    private static JsonSerializerOptions CreateJsonOptions()
    {
        var options = new JsonSerializerOptions();
        options.Converters.Add(new ObjectToInferredTypesConverter());
        return options;
    }

    private readonly WorkerExecutionRequestBuilder _requestBuilder = new(leaseManager);

    /// <summary>
    /// Sends <c>download.start</c> for <paramref name="plan"/> and awaits its terminal
    /// event. <paramref name="onProgress"/>, if given, is invoked for every
    /// <c>download.evidence</c> event a caller wants to show as progress.
    /// </summary>
    public async Task<DownloadExecutionResult> ExecuteAsync(
        WorkerIpcClient client,
        DownloadPlanV1 plan,
        string resolvedUrl,
        IReadOnlyDictionary<string, string>? requestHeaders,
        Action<IDictionary<string, object?>>? onProgress,
        CancellationToken ct)
    {
        // WorkerExecutionRequestV1.OperationId (a Guid) always serializes as the default
        // "D" format (with dashes); using that exact same string for the envelope's own
        // operationId argument is what lets the worker's download.evidence/terminal
        // events - correlated on params.operationId, not the envelope id - reach the
        // right waiter here (see protocol/server.py's _download_start/_run_download,
        // which key everything off params.operationId exactly like _analysis_start does).
        Guid operationId = Guid.NewGuid();
        WorkerExecutionRequestPreparation prep = _requestBuilder.Prepare(
            plan, operationId, resolvedUrl, requestHeaders, TimeSpan.FromHours(4));

        var completion = new TaskCompletionSource<DownloadExecutionResult>(
            TaskCreationOptions.RunContinuationsAsynchronously);

        void OnEvent(object? sender, WorkerEvent evt)
        {
            if (evt.OperationId != operationId.ToString())
                return;
            switch (evt.Event)
            {
                case "download.evidence":
                    onProgress?.Invoke(evt.Payload);
                    break;
                case "download.completed":
                    completion.TrySetResult(
                        BuildResult("Completed", evt.Payload, prep.TemporaryOutputPath, prep.JobDirectory.Path));
                    break;
                case "download.failed":
                    completion.TrySetResult(BuildResult("Failed", evt.Payload, null, prep.JobDirectory.Path));
                    break;
                case "download.cancelled":
                    completion.TrySetResult(BuildResult("Cancelled", evt.Payload, null, prep.JobDirectory.Path));
                    break;
            }
        }

        client.EventReceived += OnEvent;
        try
        {
            IDictionary<string, object?> requestParams = ToParams(prep.Request);
            await client.SendAsync("download.start", requestParams, operationId.ToString(), ct)
                .ConfigureAwait(false);

            using (ct.Register(() => completion.TrySetCanceled(ct)))
            {
                return await completion.Task.ConfigureAwait(false);
            }
        }
        finally
        {
            client.EventReceived -= OnEvent;
        }
    }

    private static Dictionary<string, object?> ToParams(WorkerExecutionRequestV1 request)
    {
        byte[] json = JsonSerializer.SerializeToUtf8Bytes(request, JsonOptions);
        return JsonSerializer.Deserialize<Dictionary<string, object?>>(json, JsonOptions)!;
    }

    private static DownloadExecutionResult BuildResult(
        string state, IDictionary<string, object?> payload, string? outputPath, string jobDirectoryPath)
    {
        if (!payload.TryGetValue("error", out object? errorValue) || errorValue is not JsonElement errorElement)
        {
            return new DownloadExecutionResult
            {
                State = state,
                OutputPath = outputPath,
                JobDirectoryPath = jobDirectoryPath,
            };
        }

        string? code = errorElement.TryGetProperty("code", out JsonElement codeElement) ? codeElement.GetString() : null;
        string? message = errorElement.TryGetProperty("safeTechnicalMessage", out JsonElement messageElement)
            ? messageElement.GetString()
            : null;
        bool isRetryable = errorElement.TryGetProperty("isRetryable", out JsonElement retryElement)
            && retryElement.ValueKind == JsonValueKind.True;

        return new DownloadExecutionResult
        {
            State = state,
            ErrorCode = code,
            ErrorMessage = message,
            IsRetryable = isRetryable,
            OutputPath = outputPath,
            JobDirectoryPath = jobDirectoryPath,
        };
    }
}
