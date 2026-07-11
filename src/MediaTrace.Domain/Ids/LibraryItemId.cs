namespace MediaTrace.Domain.Ids;

public readonly record struct LibraryItemId(Guid Value)
{
    public static LibraryItemId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
