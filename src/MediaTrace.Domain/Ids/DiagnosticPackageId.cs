namespace MediaTrace.Domain.Ids;

public readonly record struct DiagnosticPackageId(Guid Value)
{
    public static DiagnosticPackageId New() => new(Guid.NewGuid());

    public override string ToString() => Value.ToString("D");
}
