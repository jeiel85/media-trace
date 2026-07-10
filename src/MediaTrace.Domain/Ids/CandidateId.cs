namespace MediaTrace.Domain.Ids;

public readonly record struct CandidateId(Guid Value)
{
    public static CandidateId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
