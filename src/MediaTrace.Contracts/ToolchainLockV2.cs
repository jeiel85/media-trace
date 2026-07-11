using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record ToolchainLockV2
{
    [JsonPropertyName("schemaVersion")]
    [JsonRequired]
    public int SchemaVersion { get; init; } = 2;

    [JsonPropertyName("mode")]
    [JsonRequired]
    public string Mode { get; init; } = default!;

    [JsonPropertyName("generatedAtUtc")]
    [JsonRequired]
    public DateTimeOffset GeneratedAtUtc { get; init; }

    [JsonPropertyName("tools")]
    [JsonRequired]
    public IReadOnlyList<ToolchainLockEntry> Tools { get; init; } = [];
}

public sealed record ToolchainLockEntry
{
    [JsonPropertyName("id")]
    [JsonRequired]
    public string Id { get; init; } = default!;

    [JsonPropertyName("kind")]
    [JsonRequired]
    public string Kind { get; init; } = default!;

    [JsonPropertyName("required")]
    [JsonRequired]
    public bool Required { get; init; }

    [JsonPropertyName("version")]
    [JsonRequired]
    public string Version { get; init; } = default!;

    [JsonPropertyName("executableRelativePath")]
    [JsonRequired]
    public string ExecutableRelativePath { get; init; } = default!;

    [JsonPropertyName("source")]
    [JsonRequired]
    public ToolchainLockSource Source { get; init; } = default!;

    [JsonPropertyName("integrity")]
    [JsonRequired]
    public ToolchainLockIntegrity Integrity { get; init; } = default!;

    [JsonPropertyName("license")]
    [JsonRequired]
    public ToolchainLockLicense License { get; init; } = default!;
}

public sealed record ToolchainLockSource
{
    [JsonPropertyName("distribution")]
    [JsonRequired]
    public string Distribution { get; init; } = default!;

    [JsonPropertyName("url")]
    public string? Url { get; init; }
}

public sealed record ToolchainLockIntegrity
{
    [JsonPropertyName("algorithm")]
    [JsonRequired]
    public string Algorithm { get; init; } = default!;

    [JsonPropertyName("scope")]
    [JsonRequired]
    public string Scope { get; init; } = default!;

    [JsonPropertyName("sha256")]
    [JsonRequired]
    public string Sha256 { get; init; } = default!;
}

public sealed record ToolchainLockLicense
{
    [JsonPropertyName("spdxExpression")]
    [JsonRequired]
    public string SpdxExpression { get; init; } = default!;

    [JsonPropertyName("noticePath")]
    [JsonRequired]
    public string NoticePath { get; init; } = default!;
}
