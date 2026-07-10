using System.Text.Json;
using MediaTrace.App.Services;
using MediaTrace.App.ViewModels;
using MediaTrace.Contracts;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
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
    private static IDictionary<string, object?> ToPayload<T>(T value)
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
        new(new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"), new SecretStore());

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
    public async Task StartAnalysisAsync_UnreachableHost_EndsInFailedStateWithErrorMessage()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var connection = new WorkerConnection(supervisor, "MediaTrace.App.UiTests");
        var vm = new AnalyzeViewModel(connection, new SecretStore())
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
