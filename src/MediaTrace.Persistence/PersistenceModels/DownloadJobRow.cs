namespace MediaTrace.Persistence.PersistenceModels;

public sealed class DownloadJobRow
{
    public required string Id { get; init; }
    public required string PlanId { get; init; }
    public required string CorrelationId { get; init; }
    public required string State { get; init; }
    public string? Phase { get; init; }
    public required int Priority { get; init; }
    public required string OutputPath { get; init; }
    public long? BytesDownloaded { get; init; }
    public long? TotalBytes { get; init; }
    public required string CreatedAtUtc { get; init; }
    public string? StartedAtUtc { get; init; }
    public string? CompletedAtUtc { get; init; }
    public required string UpdatedAtUtc { get; init; }
    public string? ErrorJsonRedacted { get; init; }
    public required long RowVersion { get; init; }
}
