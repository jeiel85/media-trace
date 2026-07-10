using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record AnalysisResultV1
{
    [JsonPropertyName("contractVersion")]
    [JsonRequired]
    public int ContractVersion { get; init; } = 1;

    [JsonPropertyName("analysisJobId")]
    [JsonRequired]
    public Guid AnalysisJobId { get; init; }

    [JsonPropertyName("retryOfAnalysisJobId")]
    public Guid? RetryOfAnalysisJobId { get; init; }

    [JsonPropertyName("sourcePage")]
    [JsonRequired]
    public SensitivePage SourcePage { get; init; } = default!;

    [JsonPropertyName("finalPage")]
    public SensitivePage? FinalPage { get; init; }

    [JsonPropertyName("state")]
    [JsonRequired]
    public AnalysisState State { get; init; }

    [JsonPropertyName("protectionStatus")]
    [JsonRequired]
    public ProtectionStatus ProtectionStatus { get; init; }

    [JsonPropertyName("metadata")]
    public AnalysisMetadata? Metadata { get; init; }

    [JsonPropertyName("stageRuns")]
    [JsonRequired]
    public IReadOnlyList<StageRun> StageRuns { get; init; } = [];

    [JsonPropertyName("candidates")]
    [JsonRequired]
    public IReadOnlyList<AnalysisCandidate> Candidates { get; init; } = [];

    [JsonPropertyName("recommendedCandidateId")]
    public Guid? RecommendedCandidateId { get; init; }

    [JsonPropertyName("toolVersions")]
    [JsonRequired]
    public IReadOnlyDictionary<string, string> ToolVersions { get; init; } = new Dictionary<string, string>();

    [JsonPropertyName("configurationFingerprint")]
    [JsonRequired]
    public string ConfigurationFingerprint { get; init; } = default!;

    [JsonPropertyName("createdAtUtc")]
    [JsonRequired]
    public DateTimeOffset CreatedAtUtc { get; init; }

    [JsonPropertyName("completedAtUtc")]
    public DateTimeOffset? CompletedAtUtc { get; init; }

    [JsonPropertyName("error")]
    public AppErrorV1? Error { get; init; }
}

public sealed record SensitivePage
{
    [JsonPropertyName("displayUrl")]
    [JsonRequired]
    public string DisplayUrl { get; init; } = default!;

    [JsonPropertyName("secretReferenceId")]
    public Guid? SecretReferenceId { get; init; }
}

public sealed record AnalysisMetadata
{
    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("publisher")]
    public string? Publisher { get; init; }

    [JsonPropertyName("durationMs")]
    public long? DurationMs { get; init; }

    [JsonPropertyName("thumbnailDisplayUrl")]
    public string? ThumbnailDisplayUrl { get; init; }

    [JsonPropertyName("isLive")]
    public bool? IsLive { get; init; }
}

public sealed record StageRun
{
    [JsonPropertyName("analyzer")]
    [JsonRequired]
    public AnalyzerKind Analyzer { get; init; }

    [JsonPropertyName("outcome")]
    [JsonRequired]
    public StageOutcome Outcome { get; init; }

    [JsonPropertyName("startedAtUtc")]
    [JsonRequired]
    public DateTimeOffset StartedAtUtc { get; init; }

    [JsonPropertyName("elapsedMs")]
    [JsonRequired]
    public long ElapsedMs { get; init; }

    [JsonPropertyName("errorCode")]
    public string? ErrorCode { get; init; }
}

public sealed record AnalysisCandidate
{
    [JsonPropertyName("id")]
    [JsonRequired]
    public Guid Id { get; init; }

    [JsonPropertyName("sourceType")]
    [JsonRequired]
    public SourceType SourceType { get; init; }

    [JsonPropertyName("displayUrl")]
    [JsonRequired]
    public string DisplayUrl { get; init; } = default!;

    [JsonPropertyName("requestUrlSecretReferenceId")]
    public Guid? RequestUrlSecretReferenceId { get; init; }

    [JsonPropertyName("contentType")]
    public string? ContentType { get; init; }

    [JsonPropertyName("contentLength")]
    public long? ContentLength { get; init; }

    [JsonPropertyName("requiresSession")]
    [JsonRequired]
    public bool RequiresSession { get; init; }

    [JsonPropertyName("protectionStatus")]
    [JsonRequired]
    public ProtectionStatus ProtectionStatus { get; init; }

    [JsonPropertyName("score")]
    [JsonRequired]
    public int Score { get; init; }

    [JsonPropertyName("evidence")]
    [JsonRequired]
    public IReadOnlyList<EvidenceItem> Evidence { get; init; } = [];

    [JsonPropertyName("formats")]
    [JsonRequired]
    public IReadOnlyList<MediaFormat> Formats { get; init; } = [];

    [JsonPropertyName("subtitles")]
    [JsonRequired]
    public IReadOnlyList<SubtitleTrack> Subtitles { get; init; } = [];

    [JsonPropertyName("observedAtUtc")]
    [JsonRequired]
    public DateTimeOffset ObservedAtUtc { get; init; }
}

public sealed record EvidenceItem
{
    [JsonPropertyName("kind")]
    [JsonRequired]
    public string Kind { get; init; } = default!;

    [JsonPropertyName("summary")]
    [JsonRequired]
    public string Summary { get; init; } = default!;

    [JsonPropertyName("weight")]
    [JsonRequired]
    public int Weight { get; init; }

    [JsonPropertyName("safeDetail")]
    public string? SafeDetail { get; init; }

    [JsonPropertyName("observedAtUtc")]
    [JsonRequired]
    public DateTimeOffset ObservedAtUtc { get; init; }
}

public sealed record MediaFormat
{
    [JsonPropertyName("formatKey")]
    [JsonRequired]
    public string FormatKey { get; init; } = default!;

    [JsonPropertyName("trackKind")]
    [JsonRequired]
    public TrackKind TrackKind { get; init; }

    [JsonPropertyName("container")]
    public string? Container { get; init; }

    [JsonPropertyName("videoCodec")]
    public string? VideoCodec { get; init; }

    [JsonPropertyName("audioCodec")]
    public string? AudioCodec { get; init; }

    [JsonPropertyName("width")]
    public int? Width { get; init; }

    [JsonPropertyName("height")]
    public int? Height { get; init; }

    [JsonPropertyName("framesPerSecond")]
    public double? FramesPerSecond { get; init; }

    [JsonPropertyName("bitrate")]
    public long? Bitrate { get; init; }

    [JsonPropertyName("estimatedSizeBytes")]
    public long? EstimatedSizeBytes { get; init; }

    [JsonPropertyName("estimateBasis")]
    public string? EstimateBasis { get; init; }

    [JsonPropertyName("language")]
    public string? Language { get; init; }

    [JsonPropertyName("isDefault")]
    public bool IsDefault { get; init; }

    [JsonPropertyName("isForced")]
    public bool IsForced { get; init; }

    [JsonPropertyName("extractorFormatId")]
    public string? ExtractorFormatId { get; init; }
}

public sealed record SubtitleTrack
{
    [JsonPropertyName("key")]
    [JsonRequired]
    public string Key { get; init; } = default!;

    [JsonPropertyName("language")]
    [JsonRequired]
    public string Language { get; init; } = default!;

    [JsonPropertyName("format")]
    [JsonRequired]
    public string Format { get; init; } = default!;

    [JsonPropertyName("isAutomatic")]
    public bool IsAutomatic { get; init; }

    [JsonPropertyName("isForced")]
    public bool IsForced { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum AnalysisState
{
    Created,
    Validating,
    Probing,
    StaticInspecting,
    BrowserInspecting,
    Ranking,
    ManifestInspecting,
    Completed,
    Failed,
    Cancelled,
    ProtectedMediaDetected,
    Interrupted
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ProtectionStatus
{
    None,
    SuspectedEncrypted,
    HlsKeyDeclared,
    DashContentProtection,
    EmeApiObserved,
    EncryptedMediaEventObserved,
    LicenseRequestObserved,
    UnknownProtected
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum AnalyzerKind
{
    SiteAdapter,
    YtDlp,
    Streamlink,
    Static,
    Browser,
    Manifest
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum StageOutcome
{
    SucceededWithCandidates,
    SucceededNoCandidates,
    NotApplicable,
    RecoverableFailure,
    FatalFailure,
    ProtectedMedia,
    Cancelled
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum SourceType
{
    DirectFile,
    HlsMaster,
    HlsMedia,
    DashManifest,
    ApiPayload,
    BlobEvidence,
    Unknown
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum TrackKind
{
    Muxed,
    Video,
    Audio
}
