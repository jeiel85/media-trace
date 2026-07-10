using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record DiagnosticPackageManifestV1
{
    [JsonPropertyName("contractVersion")]
    [JsonRequired]
    public int ContractVersion { get; init; } = 1;

    [JsonPropertyName("packageId")]
    [JsonRequired]
    public Guid PackageId { get; init; }

    [JsonPropertyName("createdAtUtc")]
    [JsonRequired]
    public DateTimeOffset CreatedAtUtc { get; init; }

    [JsonPropertyName("appVersion")]
    [JsonRequired]
    public string AppVersion { get; init; } = default!;

    [JsonPropertyName("analysisJobId")]
    public Guid? AnalysisJobId { get; init; }

    [JsonPropertyName("downloadJobId")]
    public Guid? DownloadJobId { get; init; }

    [JsonPropertyName("files")]
    [JsonRequired]
    public IReadOnlyList<DiagnosticFileEntry> Files { get; init; } = [];

    [JsonPropertyName("redaction")]
    [JsonRequired]
    public RedactionInfo Redaction { get; init; } = default!;
}

public sealed record DiagnosticFileEntry
{
    [JsonPropertyName("path")]
    [JsonRequired]
    public string Path { get; init; } = default!;

    [JsonPropertyName("sha256")]
    [JsonRequired]
    public string Sha256 { get; init; } = default!;

    [JsonPropertyName("sizeBytes")]
    [JsonRequired]
    public long SizeBytes { get; init; }

    [JsonPropertyName("classification")]
    [JsonRequired]
    public FileClassification Classification { get; init; }
}

public sealed record RedactionInfo
{
    [JsonPropertyName("scannerVersion")]
    [JsonRequired]
    public string ScannerVersion { get; init; } = default!;

    [JsonPropertyName("canaryMatches")]
    [JsonRequired]
    public int CanaryMatches { get; init; }

    [JsonPropertyName("blockedSecretFields")]
    [JsonRequired]
    public int BlockedSecretFields { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum FileClassification
{
    Public,
    PersonalRedacted
}
