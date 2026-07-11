namespace MediaTrace.Persistence.PersistenceModels;

public sealed class DiagnosticPackageRow
{
    public required string Id { get; init; }
    public string? AnalysisJobId { get; init; }
    public string? DownloadJobId { get; init; }
    public required string RelativePath { get; init; }
    public required string ManifestJson { get; init; }
    public required string CreatedAtUtc { get; init; }
    public required string ExpiresAtUtc { get; init; }
}
