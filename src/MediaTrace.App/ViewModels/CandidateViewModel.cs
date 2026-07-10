using MediaTrace.Contracts;

namespace MediaTrace.App.ViewModels;

/// <summary>
/// A display-oriented wrapper around a worker-reported <see cref="AnalysisCandidate"/>.
/// Adds formatted/derived properties for XAML binding without polluting the wire DTO.
/// </summary>
public sealed class CandidateViewModel(AnalysisCandidate candidate, bool isRecommended)
{
    public AnalysisCandidate Candidate { get; } = candidate;

    public bool IsRecommended { get; } = isRecommended;

    public string DisplayUrl => Candidate.DisplayUrl;

    public SourceType SourceType => Candidate.SourceType;

    public int Score => Candidate.Score;

    public ProtectionStatus ProtectionStatus => Candidate.ProtectionStatus;

    public bool IsProtected => Candidate.ProtectionStatus != ProtectionStatus.None;

    public string ProtectionSummary => IsProtected
        ? $"Blocked: {Candidate.ProtectionStatus}"
        : "Playable";

    public IReadOnlyList<MediaFormat> Formats => Candidate.Formats;

    public IReadOnlyList<EvidenceItem> Evidence => Candidate.Evidence;

    public string FormatSummary => Formats.Count switch
    {
        0 => "no formats reported",
        1 => DescribeFormat(Formats[0]),
        _ => $"{Formats.Count} formats (best: {DescribeFormat(BestFormat())})",
    };

    private MediaFormat BestFormat() =>
        Formats.OrderByDescending(f => f.Height ?? 0).ThenByDescending(f => f.Bitrate ?? 0).First();

    private static string DescribeFormat(MediaFormat format)
    {
        var parts = new List<string>();
        if (format.Height is { } height)
            parts.Add($"{height}p");
        if (format.VideoCodec is { Length: > 0 } videoCodec)
            parts.Add(videoCodec);
        if (format.Container is { Length: > 0 } container)
            parts.Add(container);
        if (format.EstimatedSizeBytes is { } bytes)
            parts.Add(FormatBytes(bytes));
        return parts.Count > 0 ? string.Join(" · ", parts) : format.FormatKey;
    }

    private static string FormatBytes(long bytes)
    {
        double value = bytes;
        string[] units = ["B", "KB", "MB", "GB"];
        var unitIndex = 0;
        while (value >= 1024 && unitIndex < units.Length - 1)
        {
            value /= 1024;
            unitIndex++;
        }
        return $"{value:0.#} {units[unitIndex]}";
    }
}
