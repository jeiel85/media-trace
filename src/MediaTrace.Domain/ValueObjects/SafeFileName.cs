namespace MediaTrace.Domain.ValueObjects;

public readonly record struct SafeFileName
{
    private static readonly HashSet<string> ReservedWindowsNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
    };

    public string Value { get; }

    public SafeFileName(string value)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(value);

        if (value.Contains('/') || value.Contains('\\'))
            throw new ArgumentException("File name must not contain directory traversal characters.", nameof(value));

        if (value is "." or "..")
            throw new ArgumentException("File name must not be a relative directory reference.", nameof(value));

        var nameWithoutExtension = Path.GetFileNameWithoutExtension(value);
        if (ReservedWindowsNames.Contains(nameWithoutExtension))
            throw new ArgumentException($"File name '{value}' matches a reserved Windows device name.", nameof(value));

        Value = value;
    }

    public override string ToString() => Value;
}
