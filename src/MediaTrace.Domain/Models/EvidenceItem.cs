using MediaTrace.Domain.Enums;

namespace MediaTrace.Domain.Models;

public sealed record EvidenceItem
{
    public EvidenceKind Kind { get; init; }
    public string Summary { get; init; } = string.Empty;
    public int Weight { get; init; }
    public string? SafeDetail { get; init; }
    public DateTimeOffset ObservedAtUtc { get; init; }
}
