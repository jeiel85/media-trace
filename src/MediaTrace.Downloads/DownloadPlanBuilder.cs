using MediaTrace.Contracts;

namespace MediaTrace.Downloads;

/// <summary>Raised when a caller attempts to plan a download for protected/encrypted media (ADR 0004).</summary>
public sealed class ProtectedMediaException(string message) : Exception(message);

/// <summary>Everything <see cref="DownloadPlanBuilder.Build"/> needs to construct one <see cref="DownloadPlanV1"/>.</summary>
public sealed record CreateDownloadPlanRequest
{
    /// <summary>The analysis job the candidate being planned for download came from.</summary>
    public required Guid AnalysisJobId { get; init; }

    /// <summary>The candidate to plan a download for; must have <see cref="ProtectionStatus.None"/>.</summary>
    public required AnalysisCandidate Candidate { get; init; }

    /// <summary>The redacted page URL to store on the plan for display purposes.</summary>
    public required string SourcePageDisplayUrl { get; init; }

    /// <summary>The page's secret reference, if session context (cookies/headers) is required to re-resolve it.</summary>
    public Guid? SourcePageSecretReferenceId { get; init; }

    /// <summary>From <see cref="AnalysisMetadata.IsLive"/> - feeds the Httpx/YtDlp vs. Streamlink heuristic.</summary>
    public bool? IsLive { get; init; }

    /// <summary>The user-selected destination directory.</summary>
    public required string OutputRootDirectory { get; init; }

    /// <summary>The destination file name, relative to <see cref="OutputRootDirectory"/>.</summary>
    public required string OutputRelativeFileName { get; init; }

    /// <summary>What to do if <see cref="OutputRelativeFileName"/> already exists; defaults to renaming.</summary>
    public CollisionPolicy CollisionPolicy { get; init; } = CollisionPolicy.Rename;

    /// <summary>Format keys the user selected from <see cref="AnalysisCandidate.Formats"/>; must be non-empty.</summary>
    public required IReadOnlyList<string> SelectedFormatKeys { get; init; }

    /// <summary>Whether to discard video and keep audio only.</summary>
    public bool AudioOnly { get; init; }

    /// <summary>How subtitles, if any, should be attached to the output.</summary>
    public SubtitleMode SubtitleMode { get; init; } = SubtitleMode.None;

    /// <summary>Whether to embed title/publisher metadata into the output container.</summary>
    public bool EmbedMetadata { get; init; }

    /// <summary>Whether to embed the candidate's thumbnail into the output container.</summary>
    public bool EmbedThumbnail { get; init; }

    /// <summary>Recorded tool versions (app, ffprobe, etc.) for provenance.</summary>
    public required IReadOnlyDictionary<string, string> ToolVersions { get; init; }

    /// <summary>The session context (secret reference, required headers) needed to re-resolve the source, if any.</summary>
    public RequestContextReference? RequestContext { get; init; }
}

/// <summary>
/// Builds the immutable, hashed <see cref="DownloadPlanV1"/> the host persists and later
/// re-verifies before every execution attempt (03-domain-model.md section 10). The
/// Python worker never sees this DTO directly - <c>WorkerExecutionRequestV1</c> is
/// derived from it separately, at execution time, once actual leases exist.
/// </summary>
public static class DownloadPlanBuilder
{
    /// <summary>Builds and hashes a new plan, or throws if the candidate is protected or the request is invalid.</summary>
    public static DownloadPlanV1 Build(CreateDownloadPlanRequest request)
    {
        if (request.Candidate.ProtectionStatus != ProtectionStatus.None)
        {
            throw new ProtectedMediaException(
                $"Candidate {request.Candidate.Id} has protection status " +
                $"{request.Candidate.ProtectionStatus} - download planning is blocked (ADR 0004).");
        }
        if (request.SelectedFormatKeys.Count == 0)
            throw new ArgumentException("At least one format must be selected.", nameof(request));

        var tracks = new List<SelectedTrack>(request.SelectedFormatKeys.Count);
        foreach (string formatKey in request.SelectedFormatKeys)
        {
            MediaFormat format = request.Candidate.Formats.FirstOrDefault(f => f.FormatKey == formatKey)
                ?? throw new ArgumentException(
                    $"Format key '{formatKey}' is not one of candidate {request.Candidate.Id}'s formats.",
                    nameof(request));
            tracks.Add(new SelectedTrack
            {
                FormatKey = format.FormatKey,
                TrackKind = ToDownloadTrackKind(format.TrackKind),
                Language = format.Language,
            });
        }

        DownloadEngineKind engine = DecideEngine(request.Candidate, request.IsLive);
        string container = request.Candidate.Formats
            .First(f => f.FormatKey == tracks[0].FormatKey).Container ?? "mp4";

        var plan = new DownloadPlanV1
        {
            Id = Guid.NewGuid(),
            AnalysisJobId = request.AnalysisJobId,
            CandidateId = request.Candidate.Id,
            SourcePage = new SensitivePage
            {
                DisplayUrl = request.SourcePageDisplayUrl,
                SecretReferenceId = request.SourcePageSecretReferenceId,
            },
            Engine = engine,
            Tracks = tracks,
            Output = new OutputPlan
            {
                RootDirectory = request.OutputRootDirectory,
                RelativeFileName = request.OutputRelativeFileName,
                Container = container,
                CollisionPolicy = request.CollisionPolicy,
            },
            PostProcess = new PostProcessPlan
            {
                Mux = tracks.Count > 1,
                EmbedMetadata = request.EmbedMetadata,
                EmbedThumbnail = request.EmbedThumbnail,
                SubtitleMode = request.SubtitleMode,
                AudioOnly = request.AudioOnly,
                Transcode = false,
            },
            RequestContextReference = request.RequestContext,
            ToolVersions = request.ToolVersions,
            FreshSourcePolicy = new FreshSourcePolicy
            {
                ResolveBeforeAttempt = request.SourcePageSecretReferenceId is not null,
                RefreshWhenExpiresWithinSeconds = 120,
            },
            CreatedAtUtc = DateTimeOffset.UtcNow,
            PlanHash = string.Empty,
        };

        return plan with { PlanHash = CanonicalJsonHasher.ComputePlanHash(plan) };
    }

    private static DownloadTrackKind ToDownloadTrackKind(TrackKind trackKind) => trackKind switch
    {
        TrackKind.Muxed => DownloadTrackKind.Muxed,
        TrackKind.Video => DownloadTrackKind.Video,
        TrackKind.Audio => DownloadTrackKind.Audio,
        _ => throw new ArgumentOutOfRangeException(nameof(trackKind), trackKind, null),
    };

    /// <summary>
    /// Engine-selection heuristic from 07-download-pipeline.md section 2. AnalysisCandidate
    /// has no explicit "which analyzer produced this" field (mirroring the same v1
    /// limitation documented on the worker side by result_builder.py's _source_type), so
    /// SourceType is used as a proxy: DirectFile came from an extractor's resolved file
    /// URL, HlsMaster/HlsMedia/DashManifest came from a manifest analyzer, and
    /// ApiPayload/BlobEvidence/Unknown are whatever's left (browser evidence, generic
    /// static-html finds) that only yt-dlp's generic extractor stands a chance of
    /// re-resolving reliably.
    /// </summary>
    public static DownloadEngineKind DecideEngine(AnalysisCandidate candidate, bool? isLive)
    {
        bool couldBeLiveStream = candidate.SourceType is SourceType.DirectFile or SourceType.ApiPayload or SourceType.Unknown;
        if (isLive == true && couldBeLiveStream)
            return DownloadEngineKind.Streamlink;

        return candidate.SourceType switch
        {
            SourceType.DirectFile => DownloadEngineKind.Httpx,
            SourceType.HlsMaster or SourceType.HlsMedia or SourceType.DashManifest => DownloadEngineKind.Ffmpeg,
            _ => DownloadEngineKind.YtDlp,
        };
    }
}
