using System.Text.Json;
using MediaTrace.Downloads.Diagnostics;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests.Diagnostics;

[TestClass]
public sealed class RedactionCanaryScannerTests
{
    private static readonly JsonSerializerOptions IndentedJsonOptions = new() { WriteIndented = true };

    [TestMethod]
    public void Scan_DetectsSensitiveJsonKeyValuePair()
    {
        var files = new List<(string RelativePath, string Content)>
        {
            ("records/download-job.json", """{"outputPath":"D:\\Downloads\\video.mp4","authorization":"Bearer abc123"}"""),
        };

        CanaryScanResult result = RedactionCanaryScanner.Scan(files);

        Assert.AreEqual(1, result.MatchCount);
        StringAssert.Contains(result.SafeDescriptions[0], "authorization");
        StringAssert.Contains(result.SafeDescriptions[0], "records/download-job.json");
        Assert.IsFalse(result.SafeDescriptions.Any(d => d.Contains("abc123", StringComparison.Ordinal)),
            "the matched value must never appear in a safe description");
    }

    [TestMethod]
    public void Scan_DetectsJwtShapedUrlPathSegmentWithoutAQueryString()
    {
        // Regression: found via an adversarial audit of this scanner - a JWT
        // (header.payload.signature) embedded directly in a URL path, with no query
        // string at all, previously slipped past ScanUrlQueryParameters entirely (it
        // only looked at content after '?'). The matching source-side fix is
        // python/security/redaction.py's _JWT_LIKE_PATH_RE.
        const string jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLTEyMyJ9.SGVsbG9Xb3JsZFNpZ25hdHVyZQ";
        var files = new List<(string RelativePath, string Content)>
        {
            ("records/media-candidates.json", $$"""{"displayUrl":"https://stream.cdn.example/hls/{{jwt}}/master.m3u8"}"""),
        };

        CanaryScanResult result = RedactionCanaryScanner.Scan(files);

        Assert.IsTrue(result.MatchCount >= 1, "the JWT-shaped path segment must be caught even with no query string");
        Assert.IsTrue(result.SafeDescriptions.Any(d => d.Contains("path segment", StringComparison.Ordinal)));
        Assert.IsFalse(result.SafeDescriptions.Any(d => d.Contains(jwt, StringComparison.Ordinal)),
            "the matched value must never appear in a safe description");
    }

    [TestMethod]
    public void Scan_DetectsSensitiveUrlQueryParameter()
    {
        var files = new List<(string RelativePath, string Content)>
        {
            ("records/download-plans.json", """{"displayUrl":"https://cdn.example.com/video.mp4?X-Amz-Signature=deadbeef1234&plain=ok"}"""),
        };

        CanaryScanResult result = RedactionCanaryScanner.Scan(files);

        Assert.IsTrue(result.MatchCount >= 1);
        Assert.IsTrue(result.SafeDescriptions.Any(d => d.Contains("query key", StringComparison.Ordinal)));
        Assert.IsFalse(result.SafeDescriptions.Any(d => d.Contains("deadbeef1234", StringComparison.Ordinal)),
            "the matched value must never appear in a safe description");
    }

    [TestMethod]
    public void Scan_DetectsSecretNestedOneLevelInAnAlreadySerializedRedactedField()
    {
        // Mirrors how *_redacted columns really behave: MediaCandidateRow.CandidateJsonRedacted
        // already holds pre-serialized JSON text, so when the row itself is serialized again for
        // export, that inner text is escaped one more level.
        var candidate = new MediaCandidateRow
        {
            Id = Guid.NewGuid().ToString("D"),
            AnalysisJobId = Guid.NewGuid().ToString("D"),
            SourceType = "DirectFile",
            DisplayUrlRedacted = "https://example.com/video.mp4",
            RequiresSession = false,
            ProtectionStatus = "None",
            Score = 100,
            ScoreExplanationJson = "[]",
            CandidateJsonRedacted = """{"authorization":"Bearer leaked-token-value"}""",
            ObservedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
        };
        string content = JsonSerializer.Serialize(candidate);
        var files = new List<(string RelativePath, string Content)> { ("records/media-candidates.json", content) };

        CanaryScanResult result = RedactionCanaryScanner.Scan(files);

        Assert.IsTrue(result.MatchCount >= 1, "the nested/escaped secret must still be caught");
        Assert.IsTrue(result.SafeDescriptions.Any(d => d.Contains("authorization", StringComparison.Ordinal)));
    }

    [TestMethod]
    public void Scan_CleanRedactedShapedJson_HasNoMatches()
    {
        var plan = new DownloadPlanRow
        {
            Id = Guid.NewGuid().ToString("D"),
            AnalysisJobId = Guid.NewGuid().ToString("D"),
            CandidateId = Guid.NewGuid().ToString("D"),
            PlanVersion = 1,
            PlanHash = new string('0', 64),
            PlanJsonRedacted = JsonSerializer.Serialize(new
            {
                sourcePage = new { displayUrl = "https://example.com/watch", secretReferenceId = Guid.NewGuid() },
                requestContextReference = new { secretReferenceId = Guid.NewGuid() },
            }),
            CreatedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
        };
        string content = JsonSerializer.Serialize(plan, IndentedJsonOptions);
        var files = new List<(string RelativePath, string Content)> { ("records/download-plans.json", content) };

        CanaryScanResult result = RedactionCanaryScanner.Scan(files);

        Assert.AreEqual(0, result.MatchCount);
        Assert.AreEqual(0, result.SafeDescriptions.Count);
    }
}
