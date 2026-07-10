using MediaTrace.Domain.Enums;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.ValueObjects;

namespace MediaTrace.Domain.Models;

public sealed record DownloadPlan
{
    public DownloadPlanId Id { get; init; }
    public AnalysisJobId AnalysisJobId { get; init; }
    public CandidateId CandidateId { get; init; }
    public DownloadEngineKind Engine { get; init; }
    public FreshSourcePolicy FreshSourcePolicy { get; init; } = new();
    public DateTimeOffset CreatedAtUtc { get; init; }
    public string PlanHash { get; init; } = string.Empty;
}
