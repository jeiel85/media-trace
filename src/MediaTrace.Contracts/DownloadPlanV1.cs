using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record DownloadPlanV1
{
    [JsonPropertyName("planVersion")]
    [JsonRequired]
    public int PlanVersion { get; init; } = 1;

    [JsonPropertyName("id")]
    [JsonRequired]
    public Guid Id { get; init; }

    [JsonPropertyName("analysisJobId")]
    [JsonRequired]
    public Guid AnalysisJobId { get; init; }

    [JsonPropertyName("candidateId")]
    [JsonRequired]
    public Guid CandidateId { get; init; }

    [JsonPropertyName("sourcePage")]
    [JsonRequired]
    public SensitivePage SourcePage { get; init; } = default!;

    [JsonPropertyName("engine")]
    [JsonRequired]
    public DownloadEngineKind Engine { get; init; }

    [JsonPropertyName("tracks")]
    [JsonRequired]
    public IReadOnlyList<SelectedTrack> Tracks { get; init; } = [];

    [JsonPropertyName("output")]
    [JsonRequired]
    public OutputPlan Output { get; init; } = default!;

    [JsonPropertyName("postProcess")]
    [JsonRequired]
    public PostProcessPlan PostProcess { get; init; } = default!;

    [JsonPropertyName("requestContextReference")]
    public RequestContextReference? RequestContextReference { get; init; }

    [JsonPropertyName("toolVersions")]
    [JsonRequired]
    public IReadOnlyDictionary<string, string> ToolVersions { get; init; } = new Dictionary<string, string>();

    [JsonPropertyName("freshSourcePolicy")]
    [JsonRequired]
    public FreshSourcePolicy FreshSourcePolicy { get; init; } = default!;

    [JsonPropertyName("createdAtUtc")]
    [JsonRequired]
    public DateTimeOffset CreatedAtUtc { get; init; }

    [JsonPropertyName("planHash")]
    [JsonRequired]
    public string PlanHash { get; init; } = default!;
}

public sealed record SelectedTrack
{
    [JsonPropertyName("formatKey")]
    [JsonRequired]
    public string FormatKey { get; init; } = default!;

    [JsonPropertyName("trackKind")]
    [JsonRequired]
    public DownloadTrackKind TrackKind { get; init; }

    [JsonPropertyName("language")]
    public string? Language { get; init; }
}

public sealed record OutputPlan
{
    [JsonPropertyName("rootDirectory")]
    [JsonRequired]
    public string RootDirectory { get; init; } = default!;

    [JsonPropertyName("relativeFileName")]
    [JsonRequired]
    public string RelativeFileName { get; init; } = default!;

    [JsonPropertyName("container")]
    [JsonRequired]
    public string Container { get; init; } = default!;

    [JsonPropertyName("collisionPolicy")]
    [JsonRequired]
    public CollisionPolicy CollisionPolicy { get; init; }
}

public sealed record PostProcessPlan
{
    [JsonPropertyName("mux")]
    [JsonRequired]
    public bool Mux { get; init; }

    [JsonPropertyName("embedMetadata")]
    [JsonRequired]
    public bool EmbedMetadata { get; init; }

    [JsonPropertyName("embedThumbnail")]
    [JsonRequired]
    public bool EmbedThumbnail { get; init; }

    [JsonPropertyName("subtitleMode")]
    [JsonRequired]
    public SubtitleMode SubtitleMode { get; init; }

    [JsonPropertyName("audioOnly")]
    [JsonRequired]
    public bool AudioOnly { get; init; }

    [JsonPropertyName("transcode")]
    [JsonRequired]
    public bool Transcode { get; init; }
}

public sealed record RequestContextReference
{
    [JsonPropertyName("secretReferenceId")]
    [JsonRequired]
    public Guid SecretReferenceId { get; init; }

    [JsonPropertyName("requiredHeaderNames")]
    [JsonRequired]
    public IReadOnlyList<string> RequiredHeaderNames { get; init; } = [];

    [JsonPropertyName("browserProfileId")]
    public Guid? BrowserProfileId { get; init; }

    [JsonPropertyName("expiresAtUtc")]
    public DateTimeOffset? ExpiresAtUtc { get; init; }
}

public sealed record FreshSourcePolicy
{
    [JsonPropertyName("resolveBeforeAttempt")]
    [JsonRequired]
    public bool ResolveBeforeAttempt { get; init; }

    [JsonPropertyName("refreshWhenExpiresWithinSeconds")]
    [JsonRequired]
    public int RefreshWhenExpiresWithinSeconds { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum DownloadEngineKind
{
    Httpx,
    YtDlp,
    Streamlink,
    Ffmpeg
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum DownloadTrackKind
{
    Muxed,
    Video,
    Audio,
    Subtitle
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum SubtitleMode
{
    None,
    Separate,
    Embed
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum CollisionPolicy
{
    Rename,
    Skip,
    OverwriteAfterConfirmation
}
