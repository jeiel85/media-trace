namespace MediaTrace.Domain.Ids;

public readonly record struct DownloadPlanId(Guid Value)
{
    public static DownloadPlanId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
