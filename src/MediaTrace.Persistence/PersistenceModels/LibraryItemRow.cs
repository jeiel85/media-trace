namespace MediaTrace.Persistence.PersistenceModels;

public sealed class LibraryItemRow
{
    public required string Id { get; init; }
    public required string DownloadJobId { get; init; }
    public required string Title { get; init; }
    public required string SourceHost { get; init; }
    public required string SourcePageRedacted { get; init; }
    public required string OutputPath { get; init; }
    public required long FileSize { get; init; }
    public long? DurationMs { get; init; }
    public required string MediaSummaryJson { get; init; }
    public required string CompletedAtUtc { get; init; }
    public string? ThumbnailPath { get; init; }
}
