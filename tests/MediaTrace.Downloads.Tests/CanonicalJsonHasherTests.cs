using System.Globalization;
using System.Text.RegularExpressions;
using MediaTrace.Contracts;
using MediaTrace.Downloads;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests;

[TestClass]
public sealed class CanonicalJsonHasherTests
{
    private static DownloadPlanV1 MakePlan(
        string planHash = "0000000000000000000000000000000000000000000000000000000000000000",
        DownloadEngineKind engine = DownloadEngineKind.YtDlp,
        IReadOnlyDictionary<string, string>? toolVersions = null) => new()
        {
            Id = Guid.Parse("33333333-3333-4333-8333-333333333333"),
            AnalysisJobId = Guid.Parse("11111111-1111-4111-8111-111111111111"),
            CandidateId = Guid.Parse("22222222-2222-4222-8222-222222222222"),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.test/watch/123" },
            Engine = engine,
            Tracks = [new SelectedTrack { FormatKey = "direct-mp4", TrackKind = DownloadTrackKind.Muxed }],
            Output = new OutputPlan
            {
                RootDirectory = "D:\\Downloads",
                RelativeFileName = "Fixture video [720p].mp4",
                Container = "mp4",
                CollisionPolicy = CollisionPolicy.Rename,
            },
            PostProcess = new PostProcessPlan
            {
                Mux = false,
                EmbedMetadata = false,
                EmbedThumbnail = false,
                SubtitleMode = SubtitleMode.None,
                AudioOnly = false,
                Transcode = false,
            },
            ToolVersions = toolVersions ?? new Dictionary<string, string> { ["app"] = "0.1.0", ["ffprobe"] = "8.1.2" },
            FreshSourcePolicy = new FreshSourcePolicy { ResolveBeforeAttempt = false, RefreshWhenExpiresWithinSeconds = 120 },
            CreatedAtUtc = DateTimeOffset.Parse("2026-07-10T00:00:02Z", CultureInfo.InvariantCulture),
            PlanHash = planHash,
        };

    [TestMethod]
    public void ComputePlanHash_IsDeterministic()
    {
        DownloadPlanV1 plan = MakePlan();

        string first = CanonicalJsonHasher.ComputePlanHash(plan);
        string second = CanonicalJsonHasher.ComputePlanHash(plan);

        Assert.AreEqual(first, second);
    }

    [TestMethod]
    public void ComputePlanHash_ReturnsLowercaseHex64Chars()
    {
        string hash = CanonicalJsonHasher.ComputePlanHash(MakePlan());

        Assert.IsTrue(Regex.IsMatch(hash, "^[a-f0-9]{64}$"), $"unexpected hash shape: {hash}");
    }

    [TestMethod]
    public void ComputePlanHash_IgnoresExistingPlanHashValue()
    {
        string hashA = CanonicalJsonHasher.ComputePlanHash(MakePlan(planHash: new string('0', 68)));
        string hashB = CanonicalJsonHasher.ComputePlanHash(MakePlan(planHash: new string('f', 64)));

        Assert.AreEqual(hashA, hashB);
    }

    [TestMethod]
    public void ComputePlanHash_DifferentEngine_DifferentHash()
    {
        string hashA = CanonicalJsonHasher.ComputePlanHash(MakePlan(engine: DownloadEngineKind.YtDlp));
        string hashB = CanonicalJsonHasher.ComputePlanHash(MakePlan(engine: DownloadEngineKind.Httpx));

        Assert.AreNotEqual(hashA, hashB);
    }

    [TestMethod]
    public void ComputePlanHash_DictionaryKeyOrderDoesNotAffectHash()
    {
        string hashA = CanonicalJsonHasher.ComputePlanHash(MakePlan(
            toolVersions: new Dictionary<string, string> { ["app"] = "0.1.0", ["ffprobe"] = "8.1.2" }));
        string hashB = CanonicalJsonHasher.ComputePlanHash(MakePlan(
            toolVersions: new Dictionary<string, string> { ["ffprobe"] = "8.1.2", ["app"] = "0.1.0" }));

        Assert.AreEqual(hashA, hashB);
    }
}
