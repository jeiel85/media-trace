namespace MediaTrace.Persistence.PersistenceModels;

public sealed class AnalysisJobRow
{
    public required string Id { get; init; }
    public string? RetryOfId { get; init; }
    public required string CorrelationId { get; init; }
    public required string OriginalUrlRedacted { get; init; }
    public string? OriginalUrlSecretId { get; init; }
    public required string State { get; init; }
    public string? ActiveStage { get; init; }
    public required string ProtectionStatus { get; init; }
    public required string CreatedAtUtc { get; init; }
    public string? StartedAtUtc { get; init; }
    public string? CompletedAtUtc { get; init; }
    public required string UpdatedAtUtc { get; init; }
    public required string AppVersion { get; init; }
    public required int ContractVersion { get; init; }
    public string? ResultJsonRedacted { get; init; }
    public string? ErrorJsonRedacted { get; init; }
    public required long RowVersion { get; init; }
}
