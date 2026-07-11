namespace MediaTrace.Persistence.PersistenceModels;

public sealed class DownloadAttemptRow
{
    public long Id { get; init; }
    public required string DownloadJobId { get; init; }
    public required int AttemptNumber { get; init; }
    public required string Engine { get; init; }
    public required string PlanHash { get; init; }
    public required string ToolVersionsJson { get; init; }
    public required string StartedAtUtc { get; init; }
    public string? CompletedAtUtc { get; init; }
    public string? Outcome { get; init; }
    public string? ErrorJsonRedacted { get; init; }
}
