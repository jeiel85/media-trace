using MediaTrace.Domain.Enums;

namespace MediaTrace.Domain.Models;

public sealed record MediaFormat
{
    public string FormatKey { get; init; } = string.Empty;
    public TrackKind TrackKind { get; init; }
    public string? Container { get; init; }
    public string? VideoCodec { get; init; }
    public string? AudioCodec { get; init; }
    public int? Width { get; init; }
    public int? Height { get; init; }
    public decimal? FramesPerSecond { get; init; }
    public long? Bitrate { get; init; }
    public long? EstimatedSizeBytes { get; init; }
    public string? Language { get; init; }
    public bool IsDefault { get; init; }
    public bool IsForced { get; init; }
    public Uri? DirectUri { get; init; }
    public string? ExtractorFormatId { get; init; }
    public IReadOnlyDictionary<string, string> SafeAttributes { get; init; } = new Dictionary<string, string>();
}
