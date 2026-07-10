namespace MediaTrace.Domain.ValueObjects;

public readonly record struct CandidateScore
{
    public int Points { get; }
    public IReadOnlyList<string> Reasons { get; }

    public CandidateScore(int points, IReadOnlyList<string> reasons)
    {
        Points = points;
        Reasons = reasons;
    }

    public override string ToString() => $"{Points} ({Reasons.Count} reasons)";
}
