using System.Text.Json;
using MediaTrace.Contracts;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Contracts.Tests;

[TestClass]
public sealed class BootstrapSmokeTests
{
    private static readonly JsonSerializerOptions CompactJsonOptions = new() { WriteIndented = false };

    [TestMethod]
    public void ProjectLoads() => Assert.IsNotNull(GetType());

    [TestMethod]
    public void AllContractTypesAreLoadable()
    {
        var contractTypes = new[]
        {
            typeof(AnalysisResultV1),
            typeof(DownloadPlanV1),
            typeof(SiteRuleV1),
            typeof(WorkerHandshakeV1),
            typeof(WorkerExecutionRequestV1),
            typeof(AppErrorV1),
            typeof(DiagnosticPackageManifestV1),
            typeof(WorkerRequest),
            typeof(WorkerResponse),
            typeof(WorkerEvent),
            typeof(WorkerCancel)
        };

        foreach (var t in contractTypes)
            Assert.IsNotNull(t, $"{t?.Name} should be loadable");
    }

    [TestMethod]
    public void AnalysisResultV1_RoundTrips()
    {
        var result = new AnalysisResultV1
        {
            AnalysisJobId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.com/video" },
            State = AnalysisState.Completed,
            ProtectionStatus = ProtectionStatus.None,
            StageRuns = [],
            Candidates = [],
            ToolVersions = new Dictionary<string, string> { ["app"] = "1.0.0" },
            ConfigurationFingerprint = new string('a', 64),
            CreatedAtUtc = DateTimeOffset.UtcNow
        };

        var json = JsonSerializer.Serialize(result);
        var deserialized = JsonSerializer.Deserialize<AnalysisResultV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual(result.AnalysisJobId, deserialized.AnalysisJobId);
        Assert.AreEqual(AnalysisState.Completed, deserialized.State);
    }

    [TestMethod]
    public void DownloadPlanV1_RoundTrips()
    {
        var plan = new DownloadPlanV1
        {
            Id = Guid.NewGuid(),
            AnalysisJobId = Guid.NewGuid(),
            CandidateId = Guid.NewGuid(),
            SourcePage = new SensitivePage { DisplayUrl = "https://example.com/video" },
            Engine = DownloadEngineKind.YtDlp,
            Tracks =
            [
                new SelectedTrack { FormatKey = "v1", TrackKind = DownloadTrackKind.Video }
            ],
            Output = new OutputPlan
            {
                RootDirectory = "/tmp/out",
                RelativeFileName = "video.mp4",
                Container = "mp4",
                CollisionPolicy = CollisionPolicy.Rename
            },
            PostProcess = new PostProcessPlan
            {
                Mux = true,
                EmbedMetadata = true,
                EmbedThumbnail = false,
                SubtitleMode = SubtitleMode.None,
                AudioOnly = false,
                Transcode = false
            },
            ToolVersions = new Dictionary<string, string> { ["app"] = "1.0.0" },
            FreshSourcePolicy = new FreshSourcePolicy
            {
                ResolveBeforeAttempt = true,
                RefreshWhenExpiresWithinSeconds = 300
            },
            CreatedAtUtc = DateTimeOffset.UtcNow,
            PlanHash = new string('b', 64)
        };

        var json = JsonSerializer.Serialize(plan);
        var deserialized = JsonSerializer.Deserialize<DownloadPlanV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual(plan.Id, deserialized.Id);
        Assert.AreEqual(DownloadEngineKind.YtDlp, deserialized.Engine);
    }

    [TestMethod]
    public void SiteRuleV1_RoundTrips()
    {
        var rule = new SiteRuleV1
        {
            Id = "example.com",
            Version = "1.0.0",
            Priority = 10,
            HostPatterns = ["example.com"],
            Enabled = true
        };

        var json = JsonSerializer.Serialize(rule);
        var deserialized = JsonSerializer.Deserialize<SiteRuleV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual("example.com", deserialized.Id);
        Assert.IsTrue(deserialized.Enabled);
    }

    [TestMethod]
    public void AppErrorV1_RoundTrips()
    {
        var error = new AppErrorV1
        {
            Code = "NET-001",
            Severity = ErrorSeverity.Error,
            UserMessageKey = "network.failed",
            SafeTechnicalMessage = "Connection refused",
            IsRetryable = true,
            RecommendedAction = RecommendedAction.Retry,
            SafeContext = new Dictionary<string, string> { ["host"] = "example.com" }
        };

        var json = JsonSerializer.Serialize(error);
        var deserialized = JsonSerializer.Deserialize<AppErrorV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual("NET-001", deserialized.Code);
        Assert.AreEqual(ErrorSeverity.Error, deserialized.Severity);
    }

    [TestMethod]
    public void WorkerHandshakeV1_RoundTrips()
    {
        var handshake = new WorkerHandshakeV1
        {
            SelectedProtocol = "1.0",
            WorkerVersion = "0.1.0",
            PythonVersion = "3.12.0",
            PackageMetadataSha256 = new string('c', 64),
            Capabilities = ["download"],
            Adapters = ["yt-dlp"],
            Tools = []
        };

        var json = JsonSerializer.Serialize(handshake);
        var deserialized = JsonSerializer.Deserialize<WorkerHandshakeV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual("1.0", deserialized.SelectedProtocol);
    }

    [TestMethod]
    public void DiagnosticPackageManifestV1_RoundTrips()
    {
        var manifest = new DiagnosticPackageManifestV1
        {
            PackageId = Guid.NewGuid(),
            CreatedAtUtc = DateTimeOffset.UtcNow,
            AppVersion = "1.0.0",
            Files =
            [
                new DiagnosticFileEntry
                {
                    Path = "logs/app.log",
                    Sha256 = new string('d', 64),
                    SizeBytes = 1024,
                    Classification = FileClassification.Public
                }
            ],
            Redaction = new RedactionInfo
            {
                ScannerVersion = "1.0.0",
                CanaryMatches = 0,
                BlockedSecretFields = 0
            }
        };

        var json = JsonSerializer.Serialize(manifest);
        var deserialized = JsonSerializer.Deserialize<DiagnosticPackageManifestV1>(json);

        Assert.IsNotNull(deserialized);
        Assert.AreEqual(manifest.PackageId, deserialized.PackageId);
        Assert.AreEqual(1, deserialized.Files.Count);
    }

    [TestMethod]
    public void WorkerEnvelope_Request_Serializes()
    {
        var request = new WorkerRequest
        {
            Protocol = "1.0",
            Kind = WorkerMessageKind.Request,
            Id = "req-1",
            Method = "download.execute",
            Params = new Dictionary<string, object?> { ["url"] = "https://example.com" }
        };

        var json = JsonSerializer.Serialize(request, CompactJsonOptions);
        Assert.IsTrue(json.Contains("\"kind\":\"request\""));
    }

    [TestMethod]
    public void UnknownJsonFields_AreIgnored()
    {
        var json = """
        {
            "contractVersion": 1,
            "analysisJobId": "00000000-0000-0000-0000-000000000001",
            "sourcePage": { "displayUrl": "https://example.com" },
            "state": "Completed",
            "protectionStatus": "None",
            "stageRuns": [],
            "candidates": [],
            "toolVersions": { "app": "1.0.0" },
            "configurationFingerprint": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "createdAtUtc": "2025-01-01T00:00:00Z",
            "futureField": "ignored"
        }
        """;

        var result = JsonSerializer.Deserialize<AnalysisResultV1>(json);
        Assert.IsNotNull(result);
        Assert.AreEqual(AnalysisState.Completed, result.State);
    }
}
