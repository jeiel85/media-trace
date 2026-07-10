using MediaTrace.Contracts;
using MediaTrace.Downloads;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests;

[TestClass]
public sealed class DownloadPlanBuilderTests
{
    private static MediaFormat MakeFormat(
        string key = "direct-mp4", TrackKind kind = TrackKind.Muxed, string? container = "mp4") => new()
        {
            FormatKey = key,
            TrackKind = kind,
            Container = container,
        };

    private static AnalysisCandidate MakeCandidate(
        SourceType sourceType = SourceType.DirectFile,
        ProtectionStatus protection = ProtectionStatus.None,
        IReadOnlyList<MediaFormat>? formats = null) => new()
        {
            Id = Guid.NewGuid(),
            SourceType = sourceType,
            DisplayUrl = "https://example.invalid/video",
            RequiresSession = false,
            ProtectionStatus = protection,
            Score = 250,
            Evidence = [],
            Formats = formats ?? [MakeFormat()],
            Subtitles = [],
            ObservedAtUtc = DateTimeOffset.UtcNow,
        };

    private static CreateDownloadPlanRequest MakeRequest(
        AnalysisCandidate? candidate = null,
        bool? isLive = null,
        IReadOnlyList<string>? selectedFormatKeys = null) => new()
        {
            AnalysisJobId = Guid.NewGuid(),
            Candidate = candidate ?? MakeCandidate(),
            SourcePageDisplayUrl = "https://example.invalid/watch",
            IsLive = isLive,
            OutputRootDirectory = "D:\\Downloads",
            OutputRelativeFileName = "video.mp4",
            SelectedFormatKeys = selectedFormatKeys ?? ["direct-mp4"],
            ToolVersions = new Dictionary<string, string> { ["app"] = "0.1.0" },
        };

    [TestMethod]
    public void Build_ProtectedCandidate_Throws()
    {
        CreateDownloadPlanRequest request = MakeRequest(
            candidate: MakeCandidate(protection: ProtectionStatus.EmeApiObserved));

        Assert.ThrowsExactly<ProtectedMediaException>(() => DownloadPlanBuilder.Build(request));
    }

    [TestMethod]
    public void Build_NoFormatsSelected_Throws()
    {
        CreateDownloadPlanRequest request = MakeRequest(selectedFormatKeys: []);

        Assert.ThrowsExactly<ArgumentException>(() => DownloadPlanBuilder.Build(request));
    }

    [TestMethod]
    public void Build_UnknownFormatKey_Throws()
    {
        CreateDownloadPlanRequest request = MakeRequest(selectedFormatKeys: ["does-not-exist"]);

        Assert.ThrowsExactly<ArgumentException>(() => DownloadPlanBuilder.Build(request));
    }

    [TestMethod]
    public void Build_HappyPath_ProducesPlanWithHash()
    {
        CreateDownloadPlanRequest request = MakeRequest();

        DownloadPlanV1 plan = DownloadPlanBuilder.Build(request);

        Assert.AreNotEqual(Guid.Empty, plan.Id);
        Assert.AreEqual(request.AnalysisJobId, plan.AnalysisJobId);
        Assert.AreEqual(request.Candidate.Id, plan.CandidateId);
        Assert.AreEqual(DownloadEngineKind.Httpx, plan.Engine);
        Assert.AreEqual(1, plan.Tracks.Count);
        Assert.AreEqual("direct-mp4", plan.Tracks[0].FormatKey);
        Assert.IsFalse(string.IsNullOrEmpty(plan.PlanHash));
        Assert.AreEqual(plan.PlanHash, CanonicalJsonHasher.ComputePlanHash(plan));
    }

    [TestMethod]
    public void Build_MultipleTracks_SetsMuxTrue()
    {
        MediaFormat[] formats =
        [
            MakeFormat("video-137", TrackKind.Video),
            MakeFormat("audio-140", TrackKind.Audio),
        ];
        CreateDownloadPlanRequest request = MakeRequest(
            candidate: MakeCandidate(sourceType: SourceType.ApiPayload, formats: formats),
            selectedFormatKeys: ["video-137", "audio-140"]);

        DownloadPlanV1 plan = DownloadPlanBuilder.Build(request);

        Assert.IsTrue(plan.PostProcess.Mux);
        Assert.AreEqual(2, plan.Tracks.Count);
    }

    [TestMethod]
    [DataRow(SourceType.DirectFile, null, DownloadEngineKind.Httpx)]
    [DataRow(SourceType.HlsMaster, null, DownloadEngineKind.Ffmpeg)]
    [DataRow(SourceType.HlsMedia, null, DownloadEngineKind.Ffmpeg)]
    [DataRow(SourceType.DashManifest, null, DownloadEngineKind.Ffmpeg)]
    [DataRow(SourceType.ApiPayload, null, DownloadEngineKind.YtDlp)]
    [DataRow(SourceType.BlobEvidence, null, DownloadEngineKind.YtDlp)]
    [DataRow(SourceType.Unknown, null, DownloadEngineKind.YtDlp)]
    [DataRow(SourceType.DirectFile, true, DownloadEngineKind.Streamlink)]
    [DataRow(SourceType.HlsMaster, true, DownloadEngineKind.Ffmpeg)]
    public void DecideEngine_MapsSourceTypeAndLiveness(SourceType sourceType, bool? isLive, DownloadEngineKind expected)
    {
        AnalysisCandidate candidate = MakeCandidate(sourceType: sourceType);

        DownloadEngineKind actual = DownloadPlanBuilder.DecideEngine(candidate, isLive);

        Assert.AreEqual(expected, actual);
    }
}
