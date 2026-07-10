namespace MediaTrace.Domain.Ids;

public readonly record struct BrowserProfileId(Guid Value)
{
    public static BrowserProfileId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
