using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record SiteRuleV1
{
    [JsonPropertyName("schemaVersion")]
    [JsonRequired]
    public int SchemaVersion { get; init; } = 1;

    [JsonPropertyName("id")]
    [JsonRequired]
    public string Id { get; init; } = default!;

    [JsonPropertyName("version")]
    [JsonRequired]
    public string Version { get; init; } = default!;

    [JsonPropertyName("priority")]
    [JsonRequired]
    public int Priority { get; init; }

    [JsonPropertyName("hostPatterns")]
    [JsonRequired]
    public IReadOnlyList<string> HostPatterns { get; init; } = [];

    [JsonPropertyName("enabled")]
    [JsonRequired]
    public bool Enabled { get; init; }

    [JsonPropertyName("pageUrlPatterns")]
    public IReadOnlyList<string>? PageUrlPatterns { get; init; }

    [JsonPropertyName("iframeSelectors")]
    public IReadOnlyList<string>? IframeSelectors { get; init; }

    [JsonPropertyName("playButtonSelectors")]
    public IReadOnlyList<string>? PlayButtonSelectors { get; init; }

    [JsonPropertyName("waitForSelectors")]
    public IReadOnlyList<string>? WaitForSelectors { get; init; }

    [JsonPropertyName("mediaHostHints")]
    public IReadOnlyList<string>? MediaHostHints { get; init; }

    [JsonPropertyName("negativeHostHints")]
    public IReadOnlyList<string>? NegativeHostHints { get; init; }

    [JsonPropertyName("jsonKeyHints")]
    public IReadOnlyList<string>? JsonKeyHints { get; init; }

    [JsonPropertyName("scoreAdjustments")]
    public IReadOnlyList<ScoreAdjustment>? ScoreAdjustments { get; init; }

    [JsonPropertyName("protectionMarkers")]
    public IReadOnlyList<string>? ProtectionMarkers { get; init; }
}

public sealed record ScoreAdjustment
{
    [JsonPropertyName("matchType")]
    [JsonRequired]
    public ScoreAdjustmentMatchType MatchType { get; init; }

    [JsonPropertyName("pattern")]
    [JsonRequired]
    public string Pattern { get; init; } = default!;

    [JsonPropertyName("weight")]
    [JsonRequired]
    public int Weight { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ScoreAdjustmentMatchType
{
    Host,
    Path,
    ContentType
}
