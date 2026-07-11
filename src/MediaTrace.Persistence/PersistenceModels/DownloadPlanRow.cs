namespace MediaTrace.Persistence.PersistenceModels;

public sealed class DownloadPlanRow
{
    public required string Id { get; init; }
    public required string AnalysisJobId { get; init; }
    public required string CandidateId { get; init; }
    public required int PlanVersion { get; init; }
    public required string PlanHash { get; init; }
    public required string PlanJsonRedacted { get; init; }
    public required string CreatedAtUtc { get; init; }
}
