namespace MediaTrace.Domain.ValueObjects;

public readonly record struct RedactedUri
{
    public string DisplayValue { get; }

    public RedactedUri(string displayValue)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(displayValue);
        DisplayValue = displayValue;
    }

    public override string ToString() => DisplayValue;
}
