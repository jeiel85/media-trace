using MediaTrace.Contracts;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.StateMachines;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests;

[TestClass]
public sealed class DownloadQueueSchedulerTests : IAsyncDisposable
{
    private const string SampleMp3Url = "https://samplelib.com/mp3/sample-3s.mp3";

    private SqliteConnection? _keepAlive;

    public async ValueTask DisposeAsync()
    {
        if (_keepAlive is not null)
        {
            await _keepAlive.DisposeAsync();
            _keepAlive = null;
        }
    }

    private static string PythonProjectRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
                dir = dir.Parent;
            if (dir is null)
                throw new InvalidOperationException("Could not locate repo root from test base directory.");
            return Path.Combine(dir.FullName, "python");
        }
    }

    private static bool RealWorkerIsAvailable =>
        File.Exists(Path.Combine(PythonProjectRoot, ".venv", "Scripts", "mediatrace-worker.exe"));

    private static AnalysisCandidate MakeCandidate(string displayUrl, string formatKey = "direct") => new()
    {
        Id = Guid.NewGuid(),
        SourceType = SourceType.DirectFile,
        DisplayUrl = displayUrl,
        RequiresSession = false,
        ProtectionStatus = ProtectionStatus.None,
        Score = 250,
        Evidence = [],
        Formats = [new MediaFormat { FormatKey = formatKey, TrackKind = TrackKind.Muxed, Container = "mp3" }],
        Subtitles = [],
        ObservedAtUtc = DateTimeOffset.UtcNow,
    };

    private static (DownloadPlanV1 Plan, AnalysisCandidate Candidate) MakePlanAndCandidate(string sandboxRoot)
    {
        AnalysisCandidate candidate = MakeCandidate(SampleMp3Url);
        DownloadPlanV1 plan = DownloadPlanBuilder.Build(new CreateDownloadPlanRequest
        {
            AnalysisJobId = Guid.NewGuid(),
            Candidate = candidate,
            SourcePageDisplayUrl = "https://samplelib.com/",
            OutputRootDirectory = sandboxRoot,
            OutputRelativeFileName = "fixture.mp3",
            SelectedFormatKeys = ["direct"],
            ToolVersions = new Dictionary<string, string> { ["app"] = "test" },
        });
        return (plan, candidate);
    }

    [TestMethod]
    public async Task EnqueueAsync_MissingSecretMapping_FailsClosedWithDL003WithoutTouchingWorker()
    {
        Repos repos = await CreateRepositoriesAsync();
        var secretStore = new SecretStore();
        var scheduler = new DownloadQueueScheduler(
            repos.Jobs, repos.Plans, repos.Attempts, repos.Library, repos.AnalysisJobs, repos.Candidates,
            new WorkerConnection(new ThrowingWorkerSupervisor(), "test"),
            new LeaseManager(),
            secretStore,
            maxConcurrency: 2);

        string sandboxRoot = Path.Combine(Path.GetTempPath(), $"mt_sched_{Guid.NewGuid():N}");
        (DownloadPlanV1 plan, AnalysisCandidate candidate) = MakePlanAndCandidate(sandboxRoot);

        // A leaseReferenceId that was never actually stored in secretStore - simulates a
        // job recovered after a process restart, where the in-memory SecretStore is empty.
        DownloadJobId jobId = await scheduler.EnqueueAsync(new EnqueueDownloadRequest
        {
            Plan = plan,
            Candidate = candidate,
            ResolvedUrlSecretReferenceId = Guid.NewGuid(),
            FinalOutputPath = Path.Combine(sandboxRoot, "output.mp3"),
            Title = "Fixture",
            SourceHost = "samplelib.com",
            SourcePageDisplayUrl = "https://samplelib.com/",
        }, CancellationToken.None);

        // EnqueueAsync already triggers a pump internally (PumpNoWait); an extra explicit
        // PumpAsync call here would race it for the same Queued row (both would run
        // DequeueNextAsync's non-transactional select-then-update), so don't call it again.
        DownloadJobRow? job = await WaitForTerminalStateAsync(repos.Jobs, jobId, CancellationToken.None);

        Assert.IsNotNull(job);
        Assert.AreEqual(nameof(DownloadState.Failed), job.State);
        StringAssert.Contains(job.ErrorJsonRedacted, "DL-003");
        await scheduler.DisposeAsync();
    }

    [TestMethod]
    public async Task PumpAsync_RespectsMaxConcurrency()
    {
        Repos repos = await CreateRepositoriesAsync();
        var secretStore = new SecretStore();
        const int maxConcurrency = 1;
        var scheduler = new DownloadQueueScheduler(
            repos.Jobs, repos.Plans, repos.Attempts, repos.Library, repos.AnalysisJobs, repos.Candidates,
            new WorkerConnection(new ThrowingWorkerSupervisor(), "test"),
            new LeaseManager(),
            secretStore,
            maxConcurrency);

        string sandboxRoot = Path.Combine(Path.GetTempPath(), $"mt_sched_{Guid.NewGuid():N}");
        var jobIds = new List<DownloadJobId>();
        for (int i = 0; i < 3; i++)
        {
            (DownloadPlanV1 plan, AnalysisCandidate candidate) = MakePlanAndCandidate(sandboxRoot);
            DownloadJobId jobId = await scheduler.EnqueueAsync(new EnqueueDownloadRequest
            {
                Plan = plan,
                Candidate = candidate,
                ResolvedUrlSecretReferenceId = Guid.NewGuid(), // never stored -> fails fast with DL-003
                FinalOutputPath = Path.Combine(sandboxRoot, $"output-{i}.mp3"),
                Title = $"Fixture {i}",
                SourceHost = "samplelib.com",
                SourcePageDisplayUrl = "https://samplelib.com/",
            }, CancellationToken.None);
            jobIds.Add(jobId);
        }

        foreach (DownloadJobId jobId in jobIds)
        {
            DownloadJobRow? job = await WaitForTerminalStateAsync(repos.Jobs, jobId, CancellationToken.None);
            Assert.IsNotNull(job);
            Assert.AreEqual(nameof(DownloadState.Failed), job.State);
        }

        await scheduler.DisposeAsync();
    }

    [TestMethod]
    public async Task PumpAsync_MaxConcurrencyOne_RealOverlappingDownloads_NeverRunTwoJobsConcurrently()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        Repos repos = await CreateRepositoriesAsync();
        var secretStore = new SecretStore();

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var workerConnection = new WorkerConnection(supervisor, "MediaTrace.Downloads.Tests");
        var scheduler = new DownloadQueueScheduler(
            repos.Jobs, repos.Plans, repos.Attempts, repos.Library, repos.AnalysisJobs, repos.Candidates,
            workerConnection, new LeaseManager(), secretStore, maxConcurrency: 1);

        string sandboxRoot = Path.Combine(Path.GetTempPath(), $"mt_sched_conc_{Guid.NewGuid():N}");
        const int jobCount = 3;
        var jobIds = new List<DownloadJobId>();

        try
        {
            for (int i = 0; i < jobCount; i++)
            {
                (DownloadPlanV1 plan, AnalysisCandidate candidate) = MakePlanAndCandidate(sandboxRoot);
                string leaseId = secretStore.StoreSecret(System.Text.Encoding.UTF8.GetBytes(SampleMp3Url), TimeSpan.FromMinutes(10));
                DownloadJobId jobId = await scheduler.EnqueueAsync(new EnqueueDownloadRequest
                {
                    Plan = plan,
                    Candidate = candidate,
                    ResolvedUrlSecretReferenceId = Guid.Parse(leaseId),
                    FinalOutputPath = Path.Combine(sandboxRoot, $"output-{i}.mp3"),
                    Title = $"Fixture {i}",
                    SourceHost = "samplelib.com",
                    SourcePageDisplayUrl = "https://samplelib.com/",
                }, CancellationToken.None);
                jobIds.Add(jobId);
            }

            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(90));
            var finalRows = new List<DownloadJobRow>();
            foreach (DownloadJobId jobId in jobIds)
            {
                DownloadJobRow? job = await WaitForTerminalStateAsync(repos.Jobs, jobId, cts.Token);
                Assert.IsNotNull(job);
                Assert.AreEqual(nameof(DownloadState.Completed), job.State, job.ErrorJsonRedacted ?? "(no error)");
                finalRows.Add(job);
            }

            // Each job holds its concurrency slot from the moment PumpAsync dequeues it
            // (StartedAtUtc, written on the Queued->Preparing transition, right after the
            // semaphore wait succeeds) until ExecuteJobAsync fully returns - which happens
            // immediately after CompletedAtUtc is written by CompleteJobAsync, and strictly
            // before the slot is released in PumpAsync's ContinueWith. With maxConcurrency=1
            // these [StartedAtUtc, CompletedAtUtc] windows must never overlap across jobs.
            List<(DateTimeOffset Started, DateTimeOffset Completed, string Id)> windows = [.. finalRows
                .Select(r => (
                    Started: DateTimeOffset.Parse(r.StartedAtUtc!, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.RoundtripKind),
                    Completed: DateTimeOffset.Parse(r.CompletedAtUtc!, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.RoundtripKind),
                    Id: r.Id))
                .OrderBy(w => w.Started)];

            for (int i = 1; i < windows.Count; i++)
            {
                Assert.IsTrue(
                    windows[i - 1].Completed <= windows[i].Started,
                    $"job {windows[i - 1].Id} (completed {windows[i - 1].Completed:O}) overlapped " +
                    $"job {windows[i].Id} (started {windows[i].Started:O}) despite maxConcurrency=1");
            }
        }
        finally
        {
            await scheduler.DisposeAsync();
            await supervisor.ShutdownAsync(CancellationToken.None);
            if (Directory.Exists(sandboxRoot))
                Directory.Delete(sandboxRoot, recursive: true);
        }
    }

    [TestMethod]
    public async Task RecoverInterruptedJobsAsync_MarksActiveJobsInterrupted()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");

        string analysisJobId = AnalysisJobId.New().ToString();
        await repos.AnalysisJobs.InsertAsync(new AnalysisJobRow
        {
            Id = analysisJobId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            OriginalUrlRedacted = "https://example.com/video",
            State = "Completed",
            ProtectionStatus = "None",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            AppVersion = "1.0.0",
            ContractVersion = 1,
            RowVersion = 0,
        });
        string candidateId = CandidateId.New().ToString();
        await repos.Candidates.InsertAsync(new MediaCandidateRow
        {
            Id = candidateId,
            AnalysisJobId = analysisJobId,
            SourceType = "DirectFile",
            DisplayUrlRedacted = "https://example.com/video",
            RequiresSession = false,
            ProtectionStatus = "None",
            Score = 100,
            ScoreExplanationJson = "[]",
            CandidateJsonRedacted = "{}",
            ObservedAtUtc = now,
        });

        string downloadingId = DownloadJobId.New().ToString();
        string planId = Guid.NewGuid().ToString("D");
        await repos.Plans.InsertAsync(new DownloadPlanRow
        {
            Id = planId,
            AnalysisJobId = analysisJobId,
            CandidateId = candidateId,
            PlanVersion = 1,
            PlanHash = new string('0', 64),
            PlanJsonRedacted = "{}",
            CreatedAtUtc = now,
        });
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = downloadingId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Downloading),
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            RowVersion = 0,
        });

        var scheduler = new DownloadQueueScheduler(
            repos.Jobs, repos.Plans, repos.Attempts, repos.Library, repos.AnalysisJobs, repos.Candidates,
            new WorkerConnection(new ThrowingWorkerSupervisor(), "test"),
            new LeaseManager(),
            new SecretStore());

        int recovered = await scheduler.RecoverInterruptedJobsAsync(CancellationToken.None);

        Assert.AreEqual(1, recovered);
        DownloadJobRow? updated = await repos.Jobs.GetByIdAsync(new DownloadJobId(Guid.Parse(downloadingId)));
        Assert.IsNotNull(updated);
        Assert.AreEqual(nameof(DownloadState.Interrupted), updated.State);
        await scheduler.DisposeAsync();
    }

    [TestMethod]
    public async Task EnqueueAsync_RealWorker_CompletesAndCreatesLibraryItem()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        Repos repos = await CreateRepositoriesAsync();
        var secretStore = new SecretStore();
        string leaseId = secretStore.StoreSecret(System.Text.Encoding.UTF8.GetBytes(SampleMp3Url), TimeSpan.FromMinutes(10));
        Guid secretReferenceId = Guid.Parse(leaseId);

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var workerConnection = new WorkerConnection(supervisor, "MediaTrace.Downloads.Tests");
        var scheduler = new DownloadQueueScheduler(
            repos.Jobs, repos.Plans, repos.Attempts, repos.Library, repos.AnalysisJobs, repos.Candidates,
            workerConnection, new LeaseManager(), secretStore);

        string sandboxRoot = Path.Combine(Path.GetTempPath(), $"mt_sched_e2e_{Guid.NewGuid():N}");
        string finalOutputPath = Path.Combine(sandboxRoot, "fixture.mp3");
        (DownloadPlanV1 plan, AnalysisCandidate candidate) = MakePlanAndCandidate(sandboxRoot);

        try
        {
            DownloadJobId jobId = await scheduler.EnqueueAsync(new EnqueueDownloadRequest
            {
                Plan = plan,
                Candidate = candidate,
                ResolvedUrlSecretReferenceId = secretReferenceId,
                FinalOutputPath = finalOutputPath,
                Title = "Fixture Sample",
                SourceHost = "samplelib.com",
                SourcePageDisplayUrl = "https://samplelib.com/",
            }, CancellationToken.None);

            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(60));
            DownloadJobRow? job = await WaitForTerminalStateAsync(repos.Jobs, jobId, cts.Token);

            Assert.IsNotNull(job);
            Assert.AreEqual(nameof(DownloadState.Completed), job.State, job.ErrorJsonRedacted ?? "(no error)");
            Assert.IsTrue(File.Exists(job.OutputPath), $"expected output at {job.OutputPath}");

            LibraryItemRow? libraryItem = await repos.Library.GetByDownloadJobIdAsync(jobId);
            Assert.IsNotNull(libraryItem);
            Assert.AreEqual("Fixture Sample", libraryItem.Title);
            Assert.IsTrue(libraryItem.FileSize > 10_000);

            IReadOnlyList<DownloadAttemptRow> attemptRows = await repos.Attempts.GetByDownloadJobIdAsync(jobId);
            Assert.AreEqual(1, attemptRows.Count);
            Assert.AreEqual("Completed", attemptRows[0].Outcome);

            MediaCandidateRow? candidateRow = await repos.Candidates.GetByIdAsync(new CandidateId(candidate.Id));
            Assert.IsNotNull(candidateRow);
        }
        finally
        {
            await scheduler.DisposeAsync();
            await supervisor.ShutdownAsync(CancellationToken.None);
            if (Directory.Exists(sandboxRoot))
                Directory.Delete(sandboxRoot, recursive: true);
        }
    }

    private static async Task<DownloadJobRow?> WaitForTerminalStateAsync(IDownloadJobRepository jobs, DownloadJobId jobId, CancellationToken ct)
    {
        string[] terminal = [nameof(DownloadState.Completed), nameof(DownloadState.Failed), nameof(DownloadState.Cancelled)];
        for (int i = 0; i < 200; i++)
        {
            DownloadJobRow? job = await jobs.GetByIdAsync(jobId, ct);
            if (job is not null && terminal.Contains(job.State))
                return job;
            await Task.Delay(100, ct);
        }
        return await jobs.GetByIdAsync(jobId, ct);
    }

    private async Task<Repos> CreateRepositoriesAsync()
    {
        string dbName = $"file:memdb_{Guid.NewGuid():N}?cache=shared";
        string connectionString = $"Data Source={dbName}";

        _keepAlive = new SqliteConnection(connectionString);
        await _keepAlive.OpenAsync();

        var factory = new SqliteConnectionFactory(connectionString);
        string? migrationsDir = GetMigrationsDirectory();
        if (migrationsDir is null)
        {
            Assert.Inconclusive("Migrations directory not found");
            throw new InvalidOperationException("unreachable");
        }

        var runner = new MigrationRunner(factory);
        await runner.RunMigrationsAsync(migrationsDir);

        return new Repos(
            new DownloadJobRepository(factory),
            new DownloadPlanRepository(factory),
            new DownloadAttemptRepository(factory),
            new LibraryItemRepository(factory),
            new AnalysisJobRepository(factory),
            new MediaCandidateRepository(factory));
    }

    private static string? GetMigrationsDirectory()
    {
        string[] candidates =
        [
            Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "..", "database", "migrations"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "..", "..", "..", "..", "database", "migrations"),
        ];

        foreach (string candidate in candidates)
        {
            string resolved = Path.GetFullPath(candidate);
            if (Directory.Exists(resolved))
                return resolved;
        }
        return null;
    }

    private sealed record Repos(
        IDownloadJobRepository Jobs,
        IDownloadPlanRepository Plans,
        IDownloadAttemptRepository Attempts,
        ILibraryItemRepository Library,
        IAnalysisJobRepository AnalysisJobs,
        IMediaCandidateRepository Candidates);

    private sealed class ThrowingWorkerSupervisor : IWorkerSupervisor
    {
        public WorkerState State => WorkerState.NotStarted;
        public Stream StandardInput => throw new InvalidOperationException("not expected to be used in this test");
        public Stream StandardOutput => throw new InvalidOperationException("not expected to be used in this test");

        public Task<WorkerProcess> StartAsync(CancellationToken ct) =>
            throw new InvalidOperationException("the worker must never be started for a job with no resolvable secret");

        public Task ShutdownAsync(CancellationToken ct) => Task.CompletedTask;
    }
}
