using MediaTrace.Contracts;
using MediaTrace.Security;

namespace MediaTrace.Downloads;

/// <summary>Everything a caller needs to send <see cref="Request"/> and later find/clean up the job's output.</summary>
public sealed record WorkerExecutionRequestPreparation
{
    /// <summary>The envelope to send as the <c>download.start</c> request's params.</summary>
    public required WorkerExecutionRequestV1 Request { get; init; }

    /// <summary>The job directory lease the worker was told to write into.</summary>
    public required JobDirectoryLease JobDirectory { get; init; }

    /// <summary>Every secret lease minted for this attempt, for best-effort revocation if the attempt never starts.</summary>
    public required IReadOnlyList<WorkerLease> SecretLeases { get; init; }

    /// <summary>Where the finished (temporary) output file will be once the worker completes successfully.</summary>
    public required string TemporaryOutputPath { get; init; }
}

/// <summary>
/// Turns a host-owned, persisted <see cref="DownloadPlanV1"/> into the leases and
/// <see cref="WorkerExecutionRequestV1"/> the worker actually receives for one execution
/// attempt (03-domain-model.md section 13). Leases are minted fresh per attempt - the
/// plan itself carries no lease ids, only what to fetch and how.
/// </summary>
public sealed class WorkerExecutionRequestBuilder(LeaseManager leaseManager)
{
    private const string TemporaryRelativeFileName = "output.part";

    /// <summary>Mints fresh leases for one execution attempt of <paramref name="plan"/> and builds its worker request.</summary>
    public WorkerExecutionRequestPreparation Prepare(
        DownloadPlanV1 plan,
        Guid operationId,
        string resolvedUrl,
        IReadOnlyDictionary<string, string>? requestHeaders,
        TimeSpan leaseLifetime,
        ExecutionLimits? limits = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(resolvedUrl);

        JobDirectoryLease jobLease = leaseManager.CreateJobDirectoryLease(leaseLifetime);
        var secretLeases = new List<WorkerLease>();

        bool reResolvesFromPage = plan.Engine is DownloadEngineKind.YtDlp or DownloadEngineKind.Streamlink;
        secretLeases.Add(leaseManager.CreateUrlLease(
            reResolvesFromPage ? "page-url" : "direct-url", resolvedUrl, leaseLifetime));

        if (reResolvesFromPage)
        {
            string formatSelector = string.Join('+', plan.Tracks.Select(t => t.FormatKey));
            secretLeases.Add(leaseManager.CreateFormatSelectionLease(formatSelector, leaseLifetime));
        }

        if (requestHeaders is { Count: > 0 })
            secretLeases.Add(leaseManager.CreateHeadersLease("request-headers", requestHeaders, leaseLifetime));

        var request = new WorkerExecutionRequestV1
        {
            OperationId = operationId,
            PlanId = plan.Id,
            Engine = plan.Engine,
            JobDirectoryLease = jobLease.Descriptor,
            TemporaryRelativeFileName = TemporaryRelativeFileName,
            SecretLeases = secretLeases,
            Limits = limits ?? DefaultLimits(),
        };

        return new WorkerExecutionRequestPreparation
        {
            Request = request,
            JobDirectory = jobLease,
            SecretLeases = secretLeases,
            TemporaryOutputPath = Path.Combine(jobLease.Path, TemporaryRelativeFileName),
        };
    }

    private static ExecutionLimits DefaultLimits() => new()
    {
        TimeoutSeconds = 3600,
        StdoutBytes = 8 * 1024 * 1024,
        StderrBytes = 8 * 1024 * 1024,
    };
}
