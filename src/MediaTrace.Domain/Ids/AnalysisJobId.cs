namespace MediaTrace.Domain.Ids;

public readonly record struct AnalysisJobId(Guid Value)
{
    public static AnalysisJobId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
