namespace MediaTrace.Persistence.PersistenceModels;

public sealed class BrowserProfileRow
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required string RelativePath { get; init; }
    public required string CreatedAtUtc { get; init; }
    public string? LastUsedAtUtc { get; init; }
}
