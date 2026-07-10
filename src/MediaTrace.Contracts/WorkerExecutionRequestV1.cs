using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record WorkerExecutionRequestV1
{
    [JsonPropertyName("schemaVersion")]
    [JsonRequired]
    public int SchemaVersion { get; init; } = 1;

    [JsonPropertyName("operationId")]
    [JsonRequired]
    public Guid OperationId { get; init; }

    [JsonPropertyName("planId")]
    [JsonRequired]
    public Guid PlanId { get; init; }

    [JsonPropertyName("engine")]
    [JsonRequired]
    public DownloadEngineKind Engine { get; init; }

    [JsonPropertyName("jobDirectoryLease")]
    [JsonRequired]
    public WorkerLease JobDirectoryLease { get; init; } = default!;

    [JsonPropertyName("temporaryRelativeFileName")]
    [JsonRequired]
    public string TemporaryRelativeFileName { get; init; } = default!;

    [JsonPropertyName("secretLeases")]
    [JsonRequired]
    public IReadOnlyList<WorkerLease> SecretLeases { get; init; } = [];

    [JsonPropertyName("limits")]
    [JsonRequired]
    public ExecutionLimits Limits { get; init; } = default!;
}

public sealed record WorkerLease
{
    [JsonPropertyName("leaseId")]
    [JsonRequired]
    public Guid LeaseId { get; init; }

    [JsonPropertyName("purpose")]
    [JsonRequired]
    public string Purpose { get; init; } = default!;

    [JsonPropertyName("expiresAtUtc")]
    [JsonRequired]
    public DateTimeOffset ExpiresAtUtc { get; init; }

    [JsonPropertyName("accessMode")]
    [JsonRequired]
    public LeaseAccessMode AccessMode { get; init; }

    [JsonPropertyName("expectedContentType")]
    [JsonRequired]
    public string ExpectedContentType { get; init; } = default!;
}

public sealed record ExecutionLimits
{
    [JsonPropertyName("timeoutSeconds")]
    [JsonRequired]
    public int TimeoutSeconds { get; init; }

    [JsonPropertyName("stdoutBytes")]
    [JsonRequired]
    public int StdoutBytes { get; init; }

    [JsonPropertyName("stderrBytes")]
    [JsonRequired]
    public int StderrBytes { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum LeaseAccessMode
{
    ReadOnce,
    WriteJobDirectory
}
