using System.Text.Json;
using MediaTrace.Contracts;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.StateMachines;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;
using MediaTrace.Security;

namespace MediaTrace.Downloads;

/// <summary>Everything the scheduler needs to admit one new download job to the persisted queue.</summary>
public sealed record EnqueueDownloadRequest
{
    /// <summary>The immutable, hashed plan to execute (see <see cref="DownloadPlanBuilder"/>).</summary>
    public required DownloadPlanV1 Plan { get; init; }

    /// <summary>
    /// The candidate <see cref="Plan"/> was built from. Nothing yet persists
    /// AnalysisResultV1/candidates to analysis_jobs/media_candidates (a separate,
    /// larger gap - see the class remarks), but download_plans has a foreign key on
    /// both tables, so EnqueueAsync writes a minimal shadow row for each from this
    /// value the first time a plan referencing them is enqueued.
    /// </summary>
    public required AnalysisCandidate Candidate { get; init; }

    /// <summary>
    /// The <see cref="SecretStore"/> reference holding the candidate's raw resolvable URL
    /// (captured from the candidate.sourceUrl evidence event during analysis - see
    /// AnalyzeViewModel). Held only in memory for this job's lifetime in this process;
    /// a job dequeued after a restart has no such mapping and fails closed with DL-003
    /// (see <see cref="DownloadQueueScheduler"/>'s class remarks).
    /// </summary>
    public required Guid ResolvedUrlSecretReferenceId { get; init; }

    /// <summary>Resolved request headers (auth/cookies) needed to fetch the source, if any.</summary>
    public IReadOnlyDictionary<string, string>? RequestHeaders { get; init; }

    /// <summary>The final destination path the completed file should be moved to.</summary>
    public required string FinalOutputPath { get; init; }

    /// <summary>Higher values are dequeued first (ties broken by creation order).</summary>
    public int Priority { get; init; }

    /// <summary>Display title recorded on the resulting library item.</summary>
    public required string Title { get; init; }

    /// <summary>Source host recorded on the resulting library item.</summary>
    public required string SourceHost { get; init; }

    /// <summary>Redacted source page URL recorded on the resulting library item.</summary>
    public required string SourcePageDisplayUrl { get; init; }
}

/// <summary>
/// Drives the persisted download queue (<c>download_jobs</c>): admits new jobs, runs up to
/// a bounded number concurrently through <see cref="DownloadExecutionService"/>, records
/// attempts, and moves completed output into the library.
///
/// Secret-resolution boundary: a queued job's raw source URL exists only in the in-memory
/// <see cref="SecretStore"/> for the process that enqueued it (ADR 0007 - secrets never
/// touch disk unredacted). A job dequeued in the SAME process that enqueued it resolves
/// normally; a job that survives a process restart (persisted as Queued, or recovered from
/// an interrupted active state via <see cref="RecoverInterruptedJobsAsync"/>) has no such
/// mapping and is failed closed with code DL-003 ("signed resource expired") and
/// RecommendedAction.Reanalyze - the same remediation a live engine reports when a signed
/// URL expires mid-download, since the practical remedy is identical: re-run analysis for
/// this candidate to get a fresh resolvable source, then re-plan and re-enqueue.
/// </summary>
public sealed class DownloadQueueScheduler : IAsyncDisposable
{
    private readonly IDownloadJobRepository _jobRepository;
    private readonly IDownloadPlanRepository _planRepository;
    private readonly IDownloadAttemptRepository _attemptRepository;
    private readonly ILibraryItemRepository _libraryRepository;
    private readonly IAnalysisJobRepository _analysisJobRepository;
    private readonly IMediaCandidateRepository _candidateRepository;
    private readonly WorkerConnection _workerConnection;
    private readonly DownloadExecutionService _executionService;
    private readonly SecretStore _secretStore;
    private readonly SemaphoreSlim _slots;
    private readonly Dictionary<Guid, PendingJobContext> _pendingContexts = [];
    private readonly object _pendingContextsLock = new();
    private readonly CancellationTokenSource _shutdownCts = new();
    private readonly List<Task> _runningJobs = [];
    private readonly object _runningJobsLock = new();

    /// <summary>Constructs a scheduler bounded to at most <paramref name="maxConcurrency"/> simultaneous downloads.</summary>
    public DownloadQueueScheduler(
        IDownloadJobRepository jobRepository,
        IDownloadPlanRepository planRepository,
        IDownloadAttemptRepository attemptRepository,
        ILibraryItemRepository libraryRepository,
        IAnalysisJobRepository analysisJobRepository,
        IMediaCandidateRepository candidateRepository,
        WorkerConnection workerConnection,
        LeaseManager leaseManager,
        SecretStore secretStore,
        int maxConcurrency = 2)
    {
        ArgumentOutOfRangeException.ThrowIfLessThan(maxConcurrency, 1);
        _jobRepository = jobRepository;
        _planRepository = planRepository;
        _attemptRepository = attemptRepository;
        _libraryRepository = libraryRepository;
        _analysisJobRepository = analysisJobRepository;
        _candidateRepository = candidateRepository;
        _workerConnection = workerConnection;
        _secretStore = secretStore;
        _executionService = new DownloadExecutionService(leaseManager);
        _slots = new SemaphoreSlim(maxConcurrency, maxConcurrency);
    }

    /// <summary>Persists a new job in the Queued state and immediately tries to start it if a slot is free.</summary>
    public async Task<DownloadJobId> EnqueueAsync(EnqueueDownloadRequest request, CancellationToken ct)
    {
        DownloadJobId jobId = DownloadJobId.New();
        string now = DateTimeOffset.UtcNow.ToString("O");

        await EnsureAnalysisJobAndCandidateExistAsync(request, now, ct).ConfigureAwait(false);

        var planRow = new DownloadPlanRow
        {
            Id = request.Plan.Id.ToString("D"),
            AnalysisJobId = request.Plan.AnalysisJobId.ToString("D"),
            CandidateId = request.Plan.CandidateId.ToString("D"),
            PlanVersion = request.Plan.PlanVersion,
            PlanHash = request.Plan.PlanHash,
            PlanJsonRedacted = JsonSerializer.Serialize(request.Plan),
            CreatedAtUtc = now,
        };
        await _planRepository.InsertAsync(planRow, ct).ConfigureAwait(false);

        var jobRow = new DownloadJobRow
        {
            Id = jobId.ToString(),
            PlanId = planRow.Id,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Queued),
            Priority = request.Priority,
            OutputPath = request.FinalOutputPath,
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            RowVersion = 0,
        };
        await _jobRepository.InsertAsync(jobRow, ct).ConfigureAwait(false);

        lock (_pendingContextsLock)
        {
            _pendingContexts[jobId.Value] = new PendingJobContext(request);
        }

        PumpNoWait();
        return jobId;
    }

    private async Task EnsureAnalysisJobAndCandidateExistAsync(EnqueueDownloadRequest request, string now, CancellationToken ct)
    {
        var analysisJobId = new AnalysisJobId(request.Plan.AnalysisJobId);
        if (await _analysisJobRepository.GetByIdAsync(analysisJobId, ct).ConfigureAwait(false) is null)
        {
            await _analysisJobRepository.InsertAsync(new AnalysisJobRow
            {
                Id = analysisJobId.ToString(),
                CorrelationId = Guid.NewGuid().ToString("D"),
                OriginalUrlRedacted = request.SourcePageDisplayUrl,
                State = nameof(MediaTrace.Domain.StateMachines.AnalysisState.Completed),
                ProtectionStatus = request.Candidate.ProtectionStatus.ToString(),
                CreatedAtUtc = now,
                UpdatedAtUtc = now,
                AppVersion = System.Reflection.Assembly.GetExecutingAssembly().GetName().Version?.ToString() ?? "0.0.0-dev",
                ContractVersion = 1,
                RowVersion = 0,
            }, ct).ConfigureAwait(false);
        }

        var candidateId = new CandidateId(request.Candidate.Id);
        if (await _candidateRepository.GetByIdAsync(candidateId, ct).ConfigureAwait(false) is null)
        {
            await _candidateRepository.InsertAsync(new MediaCandidateRow
            {
                Id = candidateId.ToString(),
                AnalysisJobId = analysisJobId.ToString(),
                SourceType = request.Candidate.SourceType.ToString(),
                DisplayUrlRedacted = request.Candidate.DisplayUrl,
                RequiresSession = request.Candidate.RequiresSession,
                ProtectionStatus = request.Candidate.ProtectionStatus.ToString(),
                Score = request.Candidate.Score,
                ScoreExplanationJson = JsonSerializer.Serialize(request.Candidate.Evidence),
                CandidateJsonRedacted = JsonSerializer.Serialize(request.Candidate),
                ObservedAtUtc = request.Candidate.ObservedAtUtc.ToString("O"),
            }, ct).ConfigureAwait(false);
        }
    }

    /// <summary>
    /// Startup recovery (MT-101): any job left in an active (non-terminal, non-Queued)
    /// state by a previous process that never reached a terminal state - most likely
    /// because the app crashed or was killed mid-download - is marked Interrupted. It is
    /// never silently resumed; per 03-domain-model.md's state machine, resuming from
    /// Interrupted is always an explicit user action (which, per this scheduler's secret-
    /// resolution boundary above, ultimately means re-analysis, not a blind resume).
    /// Returns the number of jobs recovered.
    /// </summary>
    public async Task<int> RecoverInterruptedJobsAsync(CancellationToken ct)
    {
        string[] activeStates =
        [
            nameof(DownloadState.Preparing),
            nameof(DownloadState.ResolvingFreshSource),
            nameof(DownloadState.Downloading),
            nameof(DownloadState.PostProcessing),
            nameof(DownloadState.Validating),
        ];

        int recovered = 0;
        foreach (string state in activeStates)
        {
            IReadOnlyList<DownloadJobRow> stuck = await _jobRepository
                .GetByStateAsync(state, limit: 1000, ct).ConfigureAwait(false);
            foreach (DownloadJobRow job in stuck)
            {
                await _jobRepository.UpdateAsync(
                    WithState(job, nameof(DownloadState.Interrupted)), ct).ConfigureAwait(false);
                recovered++;
            }
        }
        return recovered;
    }

    /// <summary>Tries to start as many Queued jobs as there are free concurrency slots.</summary>
    public async Task PumpAsync(CancellationToken ct)
    {
        while (await _slots.WaitAsync(0, ct).ConfigureAwait(false))
        {
            DownloadJobRow? next = await DequeueNextAsync(ct).ConfigureAwait(false);
            if (next is null)
            {
                _slots.Release();
                return;
            }

            Task jobTask = ExecuteJobAsync(next, ct)
                .ContinueWith(_ => { _slots.Release(); PumpNoWait(); }, TaskScheduler.Default);
            lock (_runningJobsLock)
            {
                _runningJobs.RemoveAll(t => t.IsCompleted);
                _runningJobs.Add(jobTask);
            }
        }
    }

    private void PumpNoWait() => _ = PumpAsync(_shutdownCts.Token);

    private async Task<DownloadJobRow?> DequeueNextAsync(CancellationToken ct)
    {
        IReadOnlyList<DownloadJobRow> candidates = await _jobRepository
            .GetByStateAsync(nameof(DownloadState.Queued), limit: 1, ct).ConfigureAwait(false);
        if (candidates.Count == 0)
            return null;

        DownloadJobRow job = candidates[0];
        DownloadJobRow preparing = WithState(job, nameof(DownloadState.Preparing), startedAtUtc: job.StartedAtUtc ?? DateTimeOffset.UtcNow.ToString("O"));
        await _jobRepository.UpdateAsync(preparing, ct).ConfigureAwait(false);
        return preparing;
    }

    private async Task ExecuteJobAsync(DownloadJobRow job, CancellationToken ct)
    {
        var jobId = new DownloadJobId(Guid.Parse(job.Id));
        PendingJobContext? context;
        lock (_pendingContextsLock)
        {
            _pendingContexts.Remove(jobId.Value, out context);
        }

        if (context is null)
        {
            // No in-memory record of this job's resolved URL - either recovered after a
            // restart or (defensively) some other loss of session state. Same remedy
            // either way: fail closed and point at re-analysis, never guess.
            await FailJobAsync(job, code: "DL-003", message:
                "the resolved source for this job is no longer available in this session; re-analyze the page",
                isRetryable: true, ct).ConfigureAwait(false);
            return;
        }

        byte[]? secretBytes = _secretStore.RetrieveSecret(context.Request.ResolvedUrlSecretReferenceId.ToString("N"));
        if (secretBytes is null)
        {
            await FailJobAsync(job, code: "DL-003", message:
                "the resolved source secret for this job has expired; re-analyze the page",
                isRetryable: true, ct).ConfigureAwait(false);
            return;
        }
        string resolvedUrl = System.Text.Encoding.UTF8.GetString(secretBytes);

        int attemptNumber = await _attemptRepository.CountByDownloadJobIdAsync(jobId, ct).ConfigureAwait(false) + 1;
        long attemptId = await _attemptRepository.InsertAsync(new DownloadAttemptRow
        {
            DownloadJobId = job.Id,
            AttemptNumber = attemptNumber,
            Engine = context.Request.Plan.Engine.ToString(),
            PlanHash = context.Request.Plan.PlanHash,
            ToolVersionsJson = JsonSerializer.Serialize(context.Request.Plan.ToolVersions),
            StartedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
        }, ct).ConfigureAwait(false);

        // job's RowVersion is already stale here: DequeueNextAsync's own Queued->Preparing
        // write bumped the persisted row_version but returned the pre-write value (see
        // WithState remarks). Refetch so this write's optimistic-concurrency WHERE clause
        // matches, instead of silently no-op'ing and leaving the row stuck in Preparing.
        DownloadJobRow current = await GetFreshAsync(job, ct).ConfigureAwait(false);
        DownloadJobRow downloading = WithState(current, nameof(DownloadState.Downloading));
        await _jobRepository.UpdateAsync(downloading, ct).ConfigureAwait(false);

        DownloadExecutionResult result;
        try
        {
            WorkerIpcClient client = await _workerConnection.EnsureConnectedAsync(ct).ConfigureAwait(false);
            result = await _executionService.ExecuteAsync(
                client,
                context.Request.Plan,
                resolvedUrl,
                context.Request.RequestHeaders,
                onProgress: evt => ReportProgress(downloading, evt, ct),
                ct).ConfigureAwait(false);
        }
        catch (Exception exc)
        {
            await CompleteAttemptAsync(attemptId, "Failed", exc.GetType().Name, ct).ConfigureAwait(false);
            await FailJobAsync(downloading, code: "DL-001",
                message: $"the download failed unexpectedly ({exc.GetType().Name})", isRetryable: false, ct)
                .ConfigureAwait(false);
            return;
        }

        await CompleteAttemptAsync(attemptId, result.State, BuildAttemptError(result), ct).ConfigureAwait(false);

        switch (result.State)
        {
            case "Completed":
                await CompleteJobAsync(downloading, result, context.Request, ct).ConfigureAwait(false);
                break;
            case "Cancelled":
                DownloadJobRow freshForCancel = await GetFreshAsync(downloading, ct).ConfigureAwait(false);
                await _jobRepository.UpdateAsync(WithState(freshForCancel, nameof(DownloadState.Cancelled)), ct).ConfigureAwait(false);
                break;
            default:
                await FailJobAsync(
                    downloading,
                    code: result.ErrorCode ?? "DL-001",
                    message: result.ErrorMessage ?? "the download failed",
                    isRetryable: result.IsRetryable,
                    ct).ConfigureAwait(false);
                break;
        }

        if (!string.IsNullOrEmpty(result.JobDirectoryPath) && result.State != "Completed")
            TryDeleteDirectory(result.JobDirectoryPath);
    }

    private void ReportProgress(DownloadJobRow job, IDictionary<string, object?> evidence, CancellationToken ct)
    {
        if (evidence.TryGetValue("fields", out object? fieldsValue) && fieldsValue is JsonElement fields)
        {
            long? bytesDownloaded = fields.TryGetProperty("bytesDownloaded", out JsonElement b) && b.TryGetInt64(out long bv) ? bv : null;
            long? totalBytes = fields.TryGetProperty("totalBytes", out JsonElement t) && t.TryGetInt64(out long tv) ? tv : null;
            if (bytesDownloaded is null)
                return;

            DownloadJobRow progressRow = new()
            {
                Id = job.Id,
                PlanId = job.PlanId,
                CorrelationId = job.CorrelationId,
                State = job.State,
                Phase = "Downloading",
                Priority = job.Priority,
                OutputPath = job.OutputPath,
                BytesDownloaded = bytesDownloaded,
                TotalBytes = totalBytes,
                CreatedAtUtc = job.CreatedAtUtc,
                StartedAtUtc = job.StartedAtUtc,
                CompletedAtUtc = job.CompletedAtUtc,
                UpdatedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
                ErrorJsonRedacted = job.ErrorJsonRedacted,
                RowVersion = job.RowVersion,
            };
            _ = _jobRepository.UpdateAsync(progressRow, ct);
        }
    }

    private async Task CompleteJobAsync(DownloadJobRow job, DownloadExecutionResult result, EnqueueDownloadRequest request, CancellationToken ct)
    {
        DownloadJobRow current = await GetFreshAsync(job, ct).ConfigureAwait(false);
        string finalPath = MoveToFinalDestination(result.OutputPath!, request.FinalOutputPath);
        long fileSize = new FileInfo(finalPath).Length;
        string now = DateTimeOffset.UtcNow.ToString("O");

        DownloadJobRow completed = new()
        {
            Id = current.Id,
            PlanId = current.PlanId,
            CorrelationId = current.CorrelationId,
            State = nameof(DownloadState.Completed),
            Phase = null,
            Priority = current.Priority,
            OutputPath = finalPath,
            BytesDownloaded = fileSize,
            TotalBytes = fileSize,
            CreatedAtUtc = current.CreatedAtUtc,
            StartedAtUtc = current.StartedAtUtc,
            CompletedAtUtc = now,
            UpdatedAtUtc = now,
            ErrorJsonRedacted = null,
            RowVersion = current.RowVersion,
        };
        await _jobRepository.UpdateAsync(completed, ct).ConfigureAwait(false);

        await _libraryRepository.InsertAsync(new LibraryItemRow
        {
            Id = LibraryItemId.New().ToString(),
            DownloadJobId = job.Id,
            Title = request.Title,
            SourceHost = request.SourceHost,
            SourcePageRedacted = request.SourcePageDisplayUrl,
            OutputPath = finalPath,
            FileSize = fileSize,
            MediaSummaryJson = JsonSerializer.Serialize(new { engine = request.Plan.Engine.ToString() }),
            CompletedAtUtc = now,
        }, ct).ConfigureAwait(false);

        if (!string.IsNullOrEmpty(result.JobDirectoryPath))
            TryDeleteDirectory(result.JobDirectoryPath);
    }

    private async Task FailJobAsync(DownloadJobRow job, string code, string message, bool isRetryable, CancellationToken ct)
    {
        DownloadJobRow current = await GetFreshAsync(job, ct).ConfigureAwait(false);
        string errorJson = JsonSerializer.Serialize(new { code, message, isRetryable });
        DownloadJobRow failed = new()
        {
            Id = current.Id,
            PlanId = current.PlanId,
            CorrelationId = current.CorrelationId,
            State = nameof(DownloadState.Failed),
            Phase = null,
            Priority = current.Priority,
            OutputPath = current.OutputPath,
            BytesDownloaded = current.BytesDownloaded,
            TotalBytes = current.TotalBytes,
            CreatedAtUtc = current.CreatedAtUtc,
            StartedAtUtc = current.StartedAtUtc,
            CompletedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
            UpdatedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
            ErrorJsonRedacted = errorJson,
            RowVersion = current.RowVersion,
        };
        await _jobRepository.UpdateAsync(failed, ct).ConfigureAwait(false);
    }

    /// <summary>
    /// Refetches the current persisted row for <paramref name="job"/>'s id. Every state
    /// transition after the first (Queued to Preparing, made by <see cref="DequeueNextAsync"/>)
    /// must write against the row_version the database actually has - the in-memory copy
    /// handed down the call chain is stale the instant an earlier transition commits, since
    /// UpdateAsync bumps row_version server-side without returning the new value. Writing
    /// with a stale row_version silently affects zero rows (optimistic concurrency), which
    /// would otherwise leave the job stuck in its previous state forever.
    /// </summary>
    private async Task<DownloadJobRow> GetFreshAsync(DownloadJobRow job, CancellationToken ct)
    {
        DownloadJobRow? fresh = await _jobRepository
            .GetByIdAsync(new DownloadJobId(Guid.Parse(job.Id)), ct).ConfigureAwait(false);
        return fresh ?? job;
    }

    private async Task CompleteAttemptAsync(long attemptId, string outcome, string? errorJson, CancellationToken ct)
    {
        await _attemptRepository.UpdateAsync(new DownloadAttemptRow
        {
            Id = attemptId,
            DownloadJobId = string.Empty,
            AttemptNumber = 0,
            Engine = string.Empty,
            PlanHash = string.Empty,
            ToolVersionsJson = string.Empty,
            StartedAtUtc = string.Empty,
            CompletedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
            Outcome = outcome,
            ErrorJsonRedacted = errorJson,
        }, ct).ConfigureAwait(false);
    }

    private static string? BuildAttemptError(DownloadExecutionResult result) =>
        result.ErrorCode is null ? null : JsonSerializer.Serialize(new { result.ErrorCode, result.ErrorMessage, result.IsRetryable });

    private static string MoveToFinalDestination(string tempPath, string desiredFinalPath)
    {
        // Resolve once, upfront: without this, a desiredFinalPath containing ".."
        // segments (found during a GOAL 12 security audit - see AnalyzeViewModel's
        // caller-controlled candidate title flowing into this path) could be
        // interpreted differently by Directory.CreateDirectory below (which creates
        // the containing directory) than by File.Move (which creates the actual file)
        // if either Windows API resolves relative segments independently. Resolving
        // once here guarantees both operate on the identical, already-canonical
        // absolute path, so the file can never land somewhere other than where its own
        // directory was created.
        string resolvedFinalPath = Path.GetFullPath(desiredFinalPath);
        string? directory = Path.GetDirectoryName(resolvedFinalPath);
        if (!string.IsNullOrEmpty(directory))
            Directory.CreateDirectory(directory);

        string candidate = resolvedFinalPath;
        int suffix = 1;
        string extension = Path.GetExtension(resolvedFinalPath);
        string withoutExtension = resolvedFinalPath[..^extension.Length];
        while (File.Exists(candidate))
        {
            candidate = $"{withoutExtension} ({suffix}){extension}";
            suffix++;
        }

        File.Move(tempPath, candidate);
        return candidate;
    }

    private static void TryDeleteDirectory(string path)
    {
        try
        {
            if (Directory.Exists(path))
                Directory.Delete(path, recursive: true);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private static DownloadJobRow WithState(DownloadJobRow job, string state, string? startedAtUtc = null) => new()
    {
        Id = job.Id,
        PlanId = job.PlanId,
        CorrelationId = job.CorrelationId,
        State = state,
        Phase = job.Phase,
        Priority = job.Priority,
        OutputPath = job.OutputPath,
        BytesDownloaded = job.BytesDownloaded,
        TotalBytes = job.TotalBytes,
        CreatedAtUtc = job.CreatedAtUtc,
        StartedAtUtc = startedAtUtc ?? job.StartedAtUtc,
        CompletedAtUtc = job.CompletedAtUtc,
        UpdatedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
        ErrorJsonRedacted = job.ErrorJsonRedacted,
        RowVersion = job.RowVersion,
    };

    /// <summary>Signals shutdown and awaits any in-flight job executions before releasing resources.</summary>
    public async ValueTask DisposeAsync()
    {
        await _shutdownCts.CancelAsync().ConfigureAwait(false);
        Task[] pending;
        lock (_runningJobsLock)
        {
            pending = [.. _runningJobs];
        }
        try
        {
            await Task.WhenAll(pending).ConfigureAwait(false);
        }
        catch (OperationCanceledException)
        {
        }
        _shutdownCts.Dispose();
        _slots.Dispose();
    }

    private sealed record PendingJobContext(EnqueueDownloadRequest Request);
}
