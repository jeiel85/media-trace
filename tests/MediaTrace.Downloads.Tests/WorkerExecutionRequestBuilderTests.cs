using MediaTrace.Contracts;
using MediaTrace.Downloads;
using MediaTrace.Security;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests;

[TestClass]
public sealed class WorkerExecutionRequestBuilderTests
{
    private string _root = default!;
    private LeaseManager _leaseManager = default!;
    private WorkerExecutionRequestBuilder _builder = default!;

    [TestInitialize]
    public void Setup()
    {
        _root = Path.Combine(Path.GetTempPath(), $"mt_werb_test_{Guid.NewGuid():N}");
        _leaseManager = new LeaseManager(_root);
        _builder = new WorkerExecutionRequestBuilder(_leaseManager);
    }

    [TestCleanup]
    public void Cleanup()
    {
        if (Directory.Exists(_root))
            Directory.Delete(_root, recursive: true);
    }

    private static DownloadPlanV1 MakePlan(DownloadEngineKind engine, params string[] formatKeys) => new()
    {
        Id = Guid.NewGuid(),
        AnalysisJobId = Guid.NewGuid(),
        CandidateId = Guid.NewGuid(),
        SourcePage = new SensitivePage { DisplayUrl = "https://example.invalid/watch" },
        Engine = engine,
        Tracks = [.. formatKeys.Select(k => new SelectedTrack { FormatKey = k, TrackKind = DownloadTrackKind.Muxed })],
        Output = new OutputPlan
        {
            RootDirectory = "D:\\Downloads",
            RelativeFileName = "video.mp4",
            Container = "mp4",
            CollisionPolicy = CollisionPolicy.Rename,
        },
        PostProcess = new PostProcessPlan
        {
            Mux = formatKeys.Length > 1,
            EmbedMetadata = false,
            EmbedThumbnail = false,
            SubtitleMode = SubtitleMode.None,
            AudioOnly = false,
            Transcode = false,
        },
        ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0" },
        FreshSourcePolicy = new FreshSourcePolicy { ResolveBeforeAttempt = false, RefreshWhenExpiresWithinSeconds = 120 },
        CreatedAtUtc = DateTimeOffset.UtcNow,
        PlanHash = new string('0', 64),
    };

    [TestMethod]
    public void Prepare_HttpxPlan_MintsOneDirectUrlLeaseNoFormatSelection()
    {
        DownloadPlanV1 plan = MakePlan(DownloadEngineKind.Httpx, "direct-mp4");
        Guid operationId = Guid.NewGuid();

        WorkerExecutionRequestPreparation prep = _builder.Prepare(
            plan, operationId, "https://cdn.example.com/a.mp4?token=abc", null, TimeSpan.FromMinutes(10));

        Assert.AreEqual(operationId, prep.Request.OperationId);
        Assert.AreEqual(plan.Id, prep.Request.PlanId);
        Assert.AreEqual(DownloadEngineKind.Httpx, prep.Request.Engine);
        Assert.AreEqual(LeaseAccessMode.WriteJobDirectory, prep.Request.JobDirectoryLease.AccessMode);
        Assert.AreEqual(1, prep.SecretLeases.Count);
        Assert.AreEqual("direct-url", prep.SecretLeases[0].Purpose);
        Assert.IsTrue(Directory.Exists(prep.JobDirectory.Path));
        Assert.AreEqual(Path.Combine(prep.JobDirectory.Path, "output.part"), prep.TemporaryOutputPath);
    }

    [TestMethod]
    public void Prepare_YtDlpPlan_MintsPageUrlAndFormatSelectionLeases()
    {
        DownloadPlanV1 plan = MakePlan(DownloadEngineKind.YtDlp, "137", "140");

        WorkerExecutionRequestPreparation prep = _builder.Prepare(
            plan, Guid.NewGuid(), "https://example.invalid/watch?v=abc", null, TimeSpan.FromMinutes(10));

        Assert.AreEqual(2, prep.SecretLeases.Count);
        Assert.IsTrue(prep.SecretLeases.Any(l => l.Purpose == "page-url"));
        Assert.IsTrue(prep.SecretLeases.Any(l => l.Purpose == "format-selection"));
    }

    [TestMethod]
    public void Prepare_WithHeaders_MintsAdditionalHeadersLease()
    {
        DownloadPlanV1 plan = MakePlan(DownloadEngineKind.Httpx, "direct-mp4");
        var headers = new Dictionary<string, string> { ["Cookie"] = "session=abc" };

        WorkerExecutionRequestPreparation prep = _builder.Prepare(
            plan, Guid.NewGuid(), "https://cdn.example.com/a.mp4", headers, TimeSpan.FromMinutes(10));

        Assert.AreEqual(2, prep.SecretLeases.Count);
        Assert.IsTrue(prep.SecretLeases.Any(l => l.Purpose == "request-headers"));
    }

    [TestMethod]
    public void Prepare_AllLeasesShareSameExpiry() // sanity: no lease silently uses a different lifetime
    {
        DownloadPlanV1 plan = MakePlan(DownloadEngineKind.Httpx, "direct-mp4");
        TimeSpan lifetime = TimeSpan.FromMinutes(30);
        DateTimeOffset before = DateTimeOffset.UtcNow + lifetime;

        WorkerExecutionRequestPreparation prep = _builder.Prepare(
            plan, Guid.NewGuid(), "https://cdn.example.com/a.mp4", null, lifetime);

        DateTimeOffset after = DateTimeOffset.UtcNow + lifetime;
        Assert.IsTrue(prep.JobDirectory.Descriptor.ExpiresAtUtc >= before && prep.JobDirectory.Descriptor.ExpiresAtUtc <= after);
        foreach (WorkerLease lease in prep.SecretLeases)
            Assert.IsTrue(lease.ExpiresAtUtc >= before && lease.ExpiresAtUtc <= after);
    }
}
