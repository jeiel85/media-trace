namespace MediaTrace.Persistence.PersistenceModels;

public sealed class SiteRuleRow
{
    public required string Id { get; init; }
    public required string Version { get; init; }
    public required string SourcePath { get; init; }
    public required bool Enabled { get; init; }
    public required int Priority { get; init; }
    public required string RuleJson { get; init; }
    public string? ValidationError { get; init; }
    public required string LoadedAtUtc { get; init; }
}
