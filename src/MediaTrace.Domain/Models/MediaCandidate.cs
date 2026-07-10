using MediaTrace.Domain.Enums;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.ValueObjects;

namespace MediaTrace.Domain.Models;

public sealed record MediaCandidate
{
    public CandidateId Id { get; init; }
    public RedactedUri DisplayUri { get; init; }
    public MediaSourceType SourceType { get; init; }
    public string? ContentType { get; init; }
    public long? ContentLength { get; init; }
    public Uri? Referrer { get; init; }
    public string? FrameOrigin { get; init; }
    public bool RequiresSession { get; init; }
    public ProtectionStatus Protection { get; init; }
    public CandidateScore Score { get; init; }
    public IReadOnlyList<EvidenceItem> Evidence { get; init; } = [];
    public IReadOnlyList<MediaFormat> Formats { get; init; } = [];
    public DateTimeOffset ObservedAtUtc { get; init; }
}
