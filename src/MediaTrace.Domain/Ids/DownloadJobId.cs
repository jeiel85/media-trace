namespace MediaTrace.Domain.Ids;

public readonly record struct DownloadJobId(Guid Value)
{
    public static DownloadJobId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
