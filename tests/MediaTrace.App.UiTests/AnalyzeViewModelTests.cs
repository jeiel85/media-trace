using System.Diagnostics;
using System.Reflection;
using System.Text.Json;
using MediaTrace.App.ViewModels;
using MediaTrace.Contracts;
using MediaTrace.Downloads;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class AnalyzeViewModelTests
{
    private static readonly JsonSerializerOptions PayloadJsonOptions = CreatePayloadJsonOptions();

    private static JsonSerializerOptions CreatePayloadJsonOptions()
    {
        var options = new JsonSerializerOptions();
        options.Converters.Add(new ObjectToInferredTypesConverter());
        return options;
    }

    /// <summary>
    /// Converts a strongly-typed value into the exact loosely-typed
    /// IDictionary&lt;string, object?&gt; shape WorkerEvent.Payload carries on the real
    /// wire path (native scalars, JsonElement for nested objects/arrays) - the same
    /// round-trip WorkerIpcClient.Deserialize relies on, just built from a compiler-
    /// checked object instead of hand-written JSON so a missing/misspelled required
    /// field fails to compile instead of failing at test-run time.
    /// </summary>
    private static Dictionary<string, object?> ToPayload<T>(T value)
    {
        byte[] json = JsonSerializer.SerializeToUtf8Bytes(value, PayloadJsonOptions);
        return JsonSerializer.Deserialize<Dictionary<string, object?>>(json, PayloadJsonOptions)!;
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

    private static AnalyzeViewModel MakeViewModel() =>
        new(
            new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"),
            new SecretStore(),
            MakeScheduler());

    /// <summary>
    /// A real DownloadQueueScheduler backed by an in-memory (unmigrated) SQLite database -
    /// safe for tests that only exercise DownloadCommand.CanExecute, which never touches
    /// the database. Tests that actually enqueue a job build their own migrated instance.
    /// </summary>
    private static DownloadQueueScheduler MakeScheduler()
    {
        var factory = new SqliteConnectionFactory($"Data Source=file:memdb_{Guid.NewGuid():N}?cache=shared");
        return new DownloadQueueScheduler(
            new DownloadJobRepository(factory),
            new DownloadPlanRepository(factory),
            new DownloadAttemptRepository(factory),
            new LibraryItemRepository(factory),
            new AnalysisJobRepository(factory),
            new MediaCandidateRepository(factory),
            new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"),
            new LeaseManager(),
            new SecretStore());
    }

    [TestMethod]
    public void StartAnalysisCommand_BlankPageUrl_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Assert.IsFalse(vm.StartAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public void StartAnalysisCommand_NonBlankPageUrl_CanExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        vm.PageUrl = "https://example.invalid/watch";
        Assert.IsTrue(vm.StartAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public void CancelAnalysisCommand_NotAnalyzing_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Assert.IsFalse(vm.CancelAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public void CandidateSourceUrlEvidence_ThenFinalResult_EnrichesCandidateWithSecretReference()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Guid candidateId = Guid.NewGuid();
        const string rawSourceUrl = "https://cdn.example.com/a.mp4?token=super-secret-signed-value";

        var progressPayload = new
        {
            engine = "orchestrator",
            kind = "candidate.sourceUrl",
            safeUrl = (string?)null,
            fields = new { candidateId = candidateId.ToString(), sourceUrl = rawSourceUrl },
        };
        vm.ApplyProgressEvidence(ToPayload(progressPayload));

        var result = new AnalysisResultV1
        {
            AnalysisJobId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.invalid/watch" },
            State = AnalysisState.Completed,
            ProtectionStatus = ProtectionStatus.None,
            StageRuns = [],
            Candidates =
            [
                new AnalysisCandidate
                {
                    Id = candidateId,
                    SourceType = SourceType.DirectFile,
                    DisplayUrl = "https://cdn.example.com/a.mp4",
                    RequiresSession = false,
                    ProtectionStatus = ProtectionStatus.None,
                    Score = 250,
                    Evidence = [],
                    Formats = [],
                    Subtitles = [],
                    ObservedAtUtc = DateTimeOffset.UtcNow,
                },
            ],
            RecommendedCandidateId = candidateId,
            ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0" },
            ConfigurationFingerprint = new string('0', 64),
            CreatedAtUtc = DateTimeOffset.UtcNow,
        };
        vm.ApplyFinalResult(ToPayload(result));

        Assert.AreEqual(1, vm.Candidates.Count);
        Guid? secretReferenceId = vm.Candidates[0].Candidate.RequestUrlSecretReferenceId;
        Assert.IsNotNull(secretReferenceId);
        Assert.IsTrue(vm.Candidates[0].IsRecommended);
    }

    [TestMethod]
    public void ApplyProgressEvidence_RapidBurst_DoesNotBlockCallingThread()
    {
        AnalyzeViewModel vm = MakeViewModel();
        const int eventCount = 200;

        var payloads = new IDictionary<string, object?>[eventCount];
        for (int i = 0; i < eventCount; i++)
        {
            payloads[i] = ToPayload(new { engine = "orchestrator", kind = $"probe-{i}" });
        }

        // AnalyzeViewModel.OnEvent calls ApplyProgressEvidence synchronously, on whatever
        // thread WorkerIpcClient.EventReceived fires on (in production, the WPF UI thread,
        // since AnalyzeViewModel's callers await with ConfigureAwait(true)) - a burst of
        // analysis.evidence events, like a fast HLS/DASH probe emitting one per manifest
        // variant, must not block that thread for an unreasonable duration. The 2s bound
        // for 200 events is deliberately loose: this guards against unbounded/quadratic
        // blowup, not a micro-benchmark.
        var stopwatch = Stopwatch.StartNew();
        foreach (IDictionary<string, object?> payload in payloads)
            vm.ApplyProgressEvidence(payload);
        stopwatch.Stop();

        Assert.IsTrue(stopwatch.ElapsedMilliseconds < 2000,
            $"processing {eventCount} evidence events took {stopwatch.ElapsedMilliseconds}ms, expected < 2000ms");
        Assert.AreEqual($"orchestrator: probe-{eventCount - 1}", vm.StatusMessage);
    }

    [TestMethod]
    public void ApplyFinalResult_NoMatchingSourceUrlEvidence_LeavesSecretReferenceNull()
    {
        AnalyzeViewModel vm = MakeViewModel();
        var result = new AnalysisResultV1
        {
            AnalysisJobId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.invalid/watch" },
            State = AnalysisState.Completed,
            ProtectionStatus = ProtectionStatus.None,
            StageRuns = [],
            Candidates =
            [
                new AnalysisCandidate
                {
                    Id = Guid.NewGuid(),
                    SourceType = SourceType.DirectFile,
                    DisplayUrl = "https://cdn.example.com/a.mp4",
                    RequiresSession = false,
                    ProtectionStatus = ProtectionStatus.None,
                    Score = 250,
                    Evidence = [],
                    Formats = [],
                    Subtitles = [],
                    ObservedAtUtc = DateTimeOffset.UtcNow,
                },
            ],
            ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0" },
            ConfigurationFingerprint = new string('0', 64),
            CreatedAtUtc = DateTimeOffset.UtcNow,
        };

        vm.ApplyFinalResult(ToPayload(result));

        Assert.AreEqual(1, vm.Candidates.Count);
        Assert.IsNull(vm.Candidates[0].Candidate.RequestUrlSecretReferenceId);
    }

    [TestMethod]
    public void DownloadCommand_ProtectedCandidate_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        var result = MakeAnalysisResult(protectionStatus: ProtectionStatus.HlsKeyDeclared, out Guid candidateId);
        vm.ApplyFinalResult(ToPayload(result));

        CandidateViewModel candidateViewModel = vm.Candidates.Single(c => c.Candidate.Id == candidateId);
        Assert.IsFalse(vm.DownloadCommand.CanExecute(candidateViewModel));
    }

    [TestMethod]
    public void DownloadCommand_NoCandidateSelected_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Assert.IsFalse(vm.DownloadCommand.CanExecute(null));
    }

    [TestMethod]
    public void DownloadCommand_UnprotectedCandidateAfterAnalysis_CanExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        var result = MakeAnalysisResult(protectionStatus: ProtectionStatus.None, out Guid candidateId);
        vm.ApplyFinalResult(ToPayload(result));

        CandidateViewModel candidateViewModel = vm.Candidates.Single(c => c.Candidate.Id == candidateId);
        Assert.IsTrue(vm.DownloadCommand.CanExecute(candidateViewModel));
    }

    /// <summary>
    /// title (<see cref="AnalysisMetadata.Title"/>) is untrusted page metadata (09-storage-
    /// security-privacy.md section 9: "Never derive a directory from page metadata") that
    /// DownloadAsync feeds straight into the real FinalOutputPath the scheduler later
    /// File.Moves the completed download to (see DownloadQueueScheduler.
    /// MoveToFinalDestination). This drives AnalyzeViewModel's actual private
    /// SanitizeFileName by reflection - the same call DownloadAsync makes - rather than
    /// re-implementing it, so the assertion exercises the real shipped code path.
    /// </summary>
    [TestMethod]
    [DataRow("../../../../../../etc/passwd", DisplayName = "repeated-parent-traversal")]
    [DataRow(@"..\..\..\..\Windows\System32\evil", DisplayName = "backslash-traversal")]
    [DataRow(@"C:\Windows\System32\evil", DisplayName = "absolute-path-override")]
    [DataRow(@"\\attacker-share\payload\evil", DisplayName = "unc-path")]
    [DataRow("video.mp4:hidden-stream", DisplayName = "alternate-data-stream")]
    [DataRow("..", DisplayName = "dot-dot-only")]
    public void SanitizeFileName_HostileTitle_FinalOutputPathStaysUnderDownloadsDirectory(string hostileTitle)
    {
        string outputDirectory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "MediaTrace");

        MethodInfo sanitizeFileName = typeof(AnalyzeViewModel).GetMethod(
            "SanitizeFileName", BindingFlags.NonPublic | BindingFlags.Static)
            ?? throw new InvalidOperationException(
                "AnalyzeViewModel.SanitizeFileName was not found - has it been renamed?");

        var sanitizedTitle = (string)sanitizeFileName.Invoke(null, [hostileTitle])!;
        string fileName = $"{sanitizedTitle}.mp4";
        string finalOutputPath = Path.GetFullPath(Path.Combine(outputDirectory, fileName));

        Assert.IsTrue(
            PathSanitizer.IsSubPath(finalOutputPath, outputDirectory),
            $"hostile title '{hostileTitle}' sanitized to '{sanitizedTitle}', " +
            $"producing FinalOutputPath '{finalOutputPath}' which escapes '{outputDirectory}'");
    }

    [TestMethod]
    public async Task DownloadAsync_RealSchedulerWithCapturedSourceUrl_EnqueuesAndCompletesRealDownload()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        const string sampleMp3Url = "https://samplelib.com/mp3/sample-3s.mp3";
        var factory = new SqliteConnectionFactory($"Data Source=file:memdb_{Guid.NewGuid():N}?cache=shared");
        await using var keepAlive = new SqliteConnection(factory.ConnectionString);
        await keepAlive.OpenAsync();
        var migrationRunner = new MigrationRunner(factory);
        await migrationRunner.RunMigrationsAsync(MigrationsDirectory);

        var jobRepository = new DownloadJobRepository(factory);
        var libraryRepository = new LibraryItemRepository(factory);

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var connection = new WorkerConnection(supervisor, "MediaTrace.App.UiTests");
        // A single shared SecretStore, matching production DI (App.xaml.cs registers it as
        // one singleton both AnalyzeViewModel and DownloadQueueScheduler resolve) - the
        // candidate's resolved URL is only visible to the scheduler if both sides use the
        // same in-memory store.
        var sharedSecretStore = new SecretStore();
        var scheduler = new DownloadQueueScheduler(
            jobRepository,
            new DownloadPlanRepository(factory),
            new DownloadAttemptRepository(factory),
            libraryRepository,
            new AnalysisJobRepository(factory),
            new MediaCandidateRepository(factory),
            connection,
            new LeaseManager(),
            sharedSecretStore);

        var vm = new AnalyzeViewModel(connection, sharedSecretStore, scheduler);
        Guid candidateId = Guid.NewGuid();

        var sourceUrlEvidence = new
        {
            engine = "orchestrator",
            kind = "candidate.sourceUrl",
            safeUrl = (string?)null,
            fields = new { candidateId = candidateId.ToString(), sourceUrl = sampleMp3Url },
        };
        vm.ApplyProgressEvidence(ToPayload(sourceUrlEvidence));

        var result = new AnalysisResultV1
        {
            AnalysisJobId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://samplelib.com/" },
            State = AnalysisState.Completed,
            ProtectionStatus = ProtectionStatus.None,
            StageRuns = [],
            Metadata = new AnalysisMetadata { Title = $"ui-test-download-{candidateId:N}" },
            Candidates =
            [
                new AnalysisCandidate
                {
                    Id = candidateId,
                    SourceType = SourceType.DirectFile,
                    DisplayUrl = sampleMp3Url,
                    RequiresSession = false,
                    ProtectionStatus = ProtectionStatus.None,
                    Score = 250,
                    Evidence = [],
                    Formats = [new MediaFormat { FormatKey = "direct", TrackKind = TrackKind.Muxed, Container = "mp3" }],
                    Subtitles = [],
                    ObservedAtUtc = DateTimeOffset.UtcNow,
                },
            ],
            ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0-test" },
            ConfigurationFingerprint = new string('0', 64),
            CreatedAtUtc = DateTimeOffset.UtcNow,
        };
        vm.ApplyFinalResult(ToPayload(result));

        CandidateViewModel candidateViewModel = vm.Candidates.Single();
        try
        {
            await vm.DownloadCommand.ExecuteAsync(candidateViewModel);

            Assert.IsTrue(string.IsNullOrEmpty(vm.DownloadStatusMessage) || vm.DownloadStatusMessage!.StartsWith("Queued", StringComparison.Ordinal),
                $"unexpected download status: {vm.DownloadStatusMessage}");

            DownloadJobRow? job = null;
            for (int i = 0; i < 200; i++)
            {
                IReadOnlyList<DownloadJobRow> jobs = await jobRepository.GetAllAsync(limit: 10, offset: 0, CancellationToken.None);
                job = jobs.Count > 0 ? jobs[0] : null;
                if (job is { State: "Completed" or "Failed" or "Cancelled" })
                    break;
                await Task.Delay(100);
            }

            Assert.IsNotNull(job);
            Assert.AreEqual("Completed", job.State, job.ErrorJsonRedacted ?? "(no error)");
            Assert.IsTrue(File.Exists(job.OutputPath));

            LibraryItemRow? libraryItem = await libraryRepository.GetByDownloadJobIdAsync(new MediaTrace.Domain.Ids.DownloadJobId(Guid.Parse(job.Id)));
            Assert.IsNotNull(libraryItem);
            Assert.AreEqual($"ui-test-download-{candidateId:N}", libraryItem.Title);
        }
        finally
        {
            await scheduler.DisposeAsync();
            string outputDirectory = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "MediaTrace");
            foreach (string file in Directory.EnumerateFiles(outputDirectory, $"ui-test-download-{candidateId:N}*"))
                File.Delete(file);
        }
    }

    private static AnalysisResultV1 MakeAnalysisResult(ProtectionStatus protectionStatus, out Guid candidateId)
    {
        candidateId = Guid.NewGuid();
        return new AnalysisResultV1
        {
            AnalysisJobId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.invalid/watch" },
            State = protectionStatus == ProtectionStatus.None ? AnalysisState.Completed : AnalysisState.ProtectedMediaDetected,
            ProtectionStatus = protectionStatus,
            StageRuns = [],
            Candidates =
            [
                new AnalysisCandidate
                {
                    Id = candidateId,
                    SourceType = SourceType.DirectFile,
                    DisplayUrl = "https://cdn.example.com/a.mp4",
                    RequiresSession = false,
                    ProtectionStatus = protectionStatus,
                    Score = 250,
                    Evidence = [],
                    Formats = [new MediaFormat { FormatKey = "direct", TrackKind = TrackKind.Muxed, Container = "mp4" }],
                    Subtitles = [],
                    ObservedAtUtc = DateTimeOffset.UtcNow,
                },
            ],
            ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0" },
            ConfigurationFingerprint = new string('0', 64),
            CreatedAtUtc = DateTimeOffset.UtcNow,
        };
    }

    private static string MigrationsDirectory
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
                dir = dir.Parent;
            if (dir is null)
                throw new InvalidOperationException("Could not locate repo root from test base directory.");
            return Path.Combine(dir.FullName, "database", "migrations");
        }
    }

    [TestMethod]
    public async Task StartAnalysisAsync_UnreachableHost_EndsInFailedStateWithErrorMessage()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var connection = new WorkerConnection(supervisor, "MediaTrace.App.UiTests");
        var vm = new AnalyzeViewModel(connection, new SecretStore(), MakeScheduler())
        {
            // Same unresolvable host the PythonBridge integration tests use - proven to
            // drive a full start -> stream -> terminal-event pipeline without depending
            // on real network reachability from the test environment.
            PageUrl = "https://mediatrace-integration-test.invalid/watch",
        };

        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await vm.StartAnalysisCommand.ExecuteAsync(null).WaitAsync(cts.Token);

        Assert.IsFalse(vm.IsAnalyzing);
        Assert.AreEqual(0, vm.Candidates.Count);
        Assert.IsFalse(string.IsNullOrWhiteSpace(vm.ErrorMessage));
    }

    private sealed class NeverStartedWorkerSupervisor : IWorkerSupervisor
    {
        public WorkerState State => WorkerState.NotStarted;

        public Stream StandardInput => throw new InvalidOperationException("not started");

        public Stream StandardOutput => throw new InvalidOperationException("not started");

        public Task<WorkerProcess> StartAsync(CancellationToken ct) =>
            throw new InvalidOperationException("not expected to be started by this test");

        public Task ShutdownAsync(CancellationToken ct) => Task.CompletedTask;
    }
}
