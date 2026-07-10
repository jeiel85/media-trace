using MediaTrace.Contracts;
using MediaTrace.Downloads;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests;

/// <summary>
/// Exercises GOAL 9's exit criterion end to end against the real Python worker
/// process: DownloadPlanBuilder -&gt; LeaseManager -&gt; WorkerExecutionRequestBuilder -&gt;
/// real download.start IPC round trip -&gt; real bytes on disk, FFprobe-validated.
/// NetworkTargetPolicy legitimately rejects loopback/private targets even in tests, so
/// this uses two small, stable, real public files: samplelib.com's 3-second sample MP3
/// as "synthetic media" (a genuinely valid, tiny audio file FFprobe accepts - random
/// bytes from a generic byte-echo endpoint fail FFprobe's mandatory validation gate, as
/// discovered empirically while writing this test) and httpbin.org's status endpoint to
/// deterministically trigger a real 403 for the failure-path test.
///
/// LeaseManager always uses its real default root (%LOCALAPPDATA%\MediaTrace\leases):
/// the worker process only ever computes its own lease root from its own inherited
/// LOCALAPPDATA (core/leases.py's leases_root()) with no override mechanism, so a
/// sandboxed/custom root the child process could never see would silently break lease
/// resolution - this was also caught empirically while writing this test (the worker
/// reported "job directory lease does not exist" against a custom root).
/// </summary>
[TestClass]
public sealed class DownloadExecutionServiceIntegrationTests
{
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

    private const string SampleMp3Url = "https://samplelib.com/mp3/sample-3s.mp3";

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

    private static DownloadPlanV1 MakePlan(AnalysisCandidate candidate) => DownloadPlanBuilder.Build(new CreateDownloadPlanRequest
    {
        AnalysisJobId = Guid.NewGuid(),
        Candidate = candidate,
        SourcePageDisplayUrl = "https://samplelib.com/",
        // Never read by DownloadExecutionService/the worker - only relevant to the
        // host's own final-move step (GOAL 10), so a placeholder is fine here.
        OutputRootDirectory = Path.GetTempPath(),
        OutputRelativeFileName = "fixture.mp3",
        SelectedFormatKeys = ["direct"],
        ToolVersions = new Dictionary<string, string> { ["app"] = "test" },
    });

    [TestMethod]
    public async Task ExecuteAsync_RealWorker_DownloadsSyntheticMediaSuccessfully()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        var leaseManager = new LeaseManager();
        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(60));
        await supervisor.StartAsync(cts.Token);
        string? jobDirectory = null;

        try
        {
            await using var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
            client.Start();
            await client.InitializeAsync("MediaTrace.Downloads.Tests", "ko-KR", cts.Token);

            AnalysisCandidate candidate = MakeCandidate(SampleMp3Url);
            DownloadPlanV1 plan = MakePlan(candidate);
            Assert.AreEqual(DownloadEngineKind.Httpx, plan.Engine);

            var progressEvents = new List<IDictionary<string, object?>>();
            var service = new DownloadExecutionService(leaseManager);
            DownloadExecutionResult result = await service.ExecuteAsync(
                client,
                plan,
                resolvedUrl: SampleMp3Url,
                requestHeaders: null,
                onProgress: evt => progressEvents.Add(evt),
                cts.Token);
            jobDirectory = result.JobDirectoryPath;

            Assert.AreEqual("Completed", result.State, $"code={result.ErrorCode} message={result.ErrorMessage}");
            Assert.IsNotNull(result.OutputPath);
            Assert.IsTrue(File.Exists(result.OutputPath), $"expected output at {result.OutputPath}");

            byte[] bytes = await File.ReadAllBytesAsync(result.OutputPath!, cts.Token);
            // A real, small MP3 (~50 KB) - not asserting an exact byte count since the
            // fixture is externally hosted, just that a plausible amount of real audio
            // data arrived (FFprobe's own MEDIA-002 gate already proved it is valid
            // media, so this is a sanity bound, not the primary validity check).
            Assert.IsTrue(bytes.Length is > 10_000 and < 500_000, $"unexpected file size: {bytes.Length}");
            Assert.IsTrue(progressEvents.Count > 0, "expected at least one download.evidence progress event");
        }
        finally
        {
            await supervisor.ShutdownAsync(CancellationToken.None);
            if (jobDirectory is not null && Directory.Exists(jobDirectory))
                Directory.Delete(jobDirectory, recursive: true);
        }
    }

    [TestMethod]
    public async Task ExecuteAsync_RealWorker_FailureNeverLeaksSecretUrlToken()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        var leaseManager = new LeaseManager();
        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(60));
        await supervisor.StartAsync(cts.Token);
        string? jobDirectory = null;

        // httpbin.org/status/403 always returns a plain 403 - exercises the real
        // DL-003 (signed resource expired/unauthorized) path against a real server,
        // with a fabricated "secret" token in the query string that must never
        // surface anywhere in the terminal error payload.
        const string secretToken = "super-secret-signed-token-should-never-leak";
        string sourceUrl = $"https://httpbin.org/status/403?token={secretToken}";

        try
        {
            await using var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
            client.Start();
            await client.InitializeAsync("MediaTrace.Downloads.Tests", "ko-KR", cts.Token);

            AnalysisCandidate candidate = MakeCandidate(sourceUrl);
            DownloadPlanV1 plan = MakePlan(candidate);

            var service = new DownloadExecutionService(leaseManager);
            DownloadExecutionResult result = await service.ExecuteAsync(
                client, plan, resolvedUrl: sourceUrl, requestHeaders: null, onProgress: null, cts.Token);
            jobDirectory = result.JobDirectoryPath;

            Assert.AreEqual("Failed", result.State);
            Assert.AreEqual("DL-003", result.ErrorCode);
            Assert.IsNotNull(result.ErrorMessage);
            Assert.IsFalse(result.ErrorMessage!.Contains(secretToken, StringComparison.Ordinal));
            Assert.IsFalse(result.ErrorMessage!.Contains(sourceUrl, StringComparison.Ordinal));
        }
        finally
        {
            await supervisor.ShutdownAsync(CancellationToken.None);
            if (jobDirectory is not null && Directory.Exists(jobDirectory))
                Directory.Delete(jobDirectory, recursive: true);
        }
    }
}
