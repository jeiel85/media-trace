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

    [JsonPropertyName("cssExtractionRules")]
    public IReadOnlyList<CssExtractionRule>? CssExtractionRules { get; init; }

    [JsonPropertyName("jmesPathExtractionRules")]
    public IReadOnlyList<JmesPathExtractionRule>? JmesPathExtractionRules { get; init; }
}

/// <summary>
/// Reads one HTML attribute matched by a bounded CSS selector as a candidate field
/// (08-site-adapter-sdk.md's "declarative site rule" extension level - no code execution,
/// no arbitrary requests). Evaluated worker-side by the bounded CSS rule engine.
/// </summary>
public sealed record CssExtractionRule
{
    [JsonPropertyName("selector")]
    [JsonRequired]
    public string Selector { get; init; } = default!;

    [JsonPropertyName("attribute")]
    [JsonRequired]
    public string Attribute { get; init; } = default!;

    [JsonPropertyName("targetField")]
    [JsonRequired]
    public ExtractionTargetField TargetField { get; init; }
}

/// <summary>Reads one JMESPath match from a bounded JSON payload as a candidate field.</summary>
public sealed record JmesPathExtractionRule
{
    [JsonPropertyName("expression")]
    [JsonRequired]
    public string Expression { get; init; } = default!;

    [JsonPropertyName("targetField")]
    [JsonRequired]
    public ExtractionTargetField TargetField { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ExtractionTargetField
{
    SourceUrl,
    ManifestUrl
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
