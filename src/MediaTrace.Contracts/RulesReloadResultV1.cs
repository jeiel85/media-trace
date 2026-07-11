using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

/// <summary>Result of a "rules.reload" request - the worker's freshly reloaded site rule set.</summary>
public sealed record RulesReloadResultV1
{
    [JsonPropertyName("rules")]
    [JsonRequired]
    public IReadOnlyList<SiteRuleSummaryV1> Rules { get; init; } = [];
}

/// <summary>
/// One rule file the worker's SiteRuleLoader read, mirroring
/// mediatrace_worker.protocol.server._site_rule_summary's flat dict 1:1 (a broken file
/// still reports a placeholder id/version/priority/hostPatterns alongside its
/// ValidationError, rather than nulling out the C# host's non-nullable columns).
/// </summary>
public sealed record SiteRuleSummaryV1
{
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

    [JsonPropertyName("sourcePath")]
    [JsonRequired]
    public string SourcePath { get; init; } = default!;

    [JsonPropertyName("validationError")]
    public string? ValidationError { get; init; }

    [JsonPropertyName("loadedAtUtc")]
    [JsonRequired]
    public string LoadedAtUtc { get; init; } = default!;
}
