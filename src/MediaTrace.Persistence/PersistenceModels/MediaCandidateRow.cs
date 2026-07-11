namespace MediaTrace.Persistence.PersistenceModels;

public sealed class MediaCandidateRow
{
    public required string Id { get; init; }
    public required string AnalysisJobId { get; init; }
    public required string SourceType { get; init; }
    public required string DisplayUrlRedacted { get; init; }
    public string? RequestUrlSecretId { get; init; }
    public string? RequestContextSecretId { get; init; }
    public string? ContentType { get; init; }
    public long? ContentLength { get; init; }
    public required bool RequiresSession { get; init; }
    public required string ProtectionStatus { get; init; }
    public required int Score { get; init; }
    public required string ScoreExplanationJson { get; init; }
    public required string CandidateJsonRedacted { get; init; }
    public required string ObservedAtUtc { get; init; }
}
