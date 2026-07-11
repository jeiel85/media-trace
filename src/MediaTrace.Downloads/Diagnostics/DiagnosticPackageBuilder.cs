using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using MediaTrace.Contracts;
using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;

namespace MediaTrace.Downloads.Diagnostics;

/// <summary>Everything <see cref="DiagnosticPackageBuilder.BuildAsync"/> needs to build one diagnostic export.</summary>
public sealed record BuildDiagnosticPackageRequest
{
    /// <summary>Scope the export to this analysis job's own record, candidates, and plans, if provided.</summary>
    public Guid? AnalysisJobId { get; init; }

    /// <summary>Scope the export to this download job's own record, plan, and attempts, if provided.</summary>
    public Guid? DownloadJobId { get; init; }

    /// <summary>Directory the resulting ZIP is written to; created if it does not already exist.</summary>
    public required string OutputDirectory { get; init; }
}

/// <summary>
/// Thrown when <see cref="RedactionCanaryScanner"/> finds a potential secret in staged
/// diagnostic content. The export is refused entirely (no ZIP, no DB row) - this is a
/// hard fail-closed gate, not a warning.
/// </summary>
public sealed class DiagnosticExportBlockedException(int canaryMatches, IReadOnlyList<string> descriptions)
    : Exception($"Diagnostic export blocked: {canaryMatches} potential secret(s) detected - {string.Join("; ", descriptions)}")
{
    /// <summary>Number of canary matches that caused the export to be blocked.</summary>
    public int CanaryMatches { get; } = canaryMatches;

    /// <summary>Safe (value-free) descriptions of each match location.</summary>
    public IReadOnlyList<string> Descriptions { get; } = descriptions;
}

/// <summary>
/// Builds a diagnostic export ZIP (MT-103): gathers the redacted rows for an analysis job
/// and/or download job, runs them through <see cref="RedactionCanaryScanner"/>, and - only if
/// clean - writes a ZIP plus a <see cref="DiagnosticPackageManifestV1"/> DB row that expires
/// after 7 days (09-storage-security-privacy.md section 11).
/// </summary>
public sealed class DiagnosticPackageBuilder(
    IAnalysisJobRepository analysisJobRepository,
    IMediaCandidateRepository candidateRepository,
    IDownloadPlanRepository planRepository,
    IDownloadJobRepository jobRepository,
    IDownloadAttemptRepository attemptRepository,
    IDiagnosticPackageRepository packageRepository)
{
    private static readonly JsonSerializerOptions PrettyJson = new() { WriteIndented = true };

    /// <summary>Builds, scans, and (if clean) persists one diagnostic package; throws <see cref="DiagnosticExportBlockedException"/> if not.</summary>
    public async Task<DiagnosticPackageManifestV1> BuildAsync(BuildDiagnosticPackageRequest request, CancellationToken ct)
    {
        if (request.AnalysisJobId is null && request.DownloadJobId is null)
            throw new ArgumentException("At least one of AnalysisJobId or DownloadJobId must be specified.", nameof(request));

        AnalysisJobRow? analysisJob = null;
        IReadOnlyList<MediaCandidateRow> candidates = [];
        IReadOnlyList<DownloadPlanRow> plans = [];
        DownloadJobRow? downloadJob = null;
        IReadOnlyList<DownloadAttemptRow> attempts = [];

        if (request.AnalysisJobId is Guid analysisJobIdValue)
            (analysisJob, candidates, plans) = await GatherAnalysisScopeAsync(analysisJobIdValue, ct).ConfigureAwait(false);

        if (request.DownloadJobId is Guid downloadJobIdValue)
        {
            var downloadJobId = new DownloadJobId(downloadJobIdValue);
            downloadJob = await jobRepository.GetByIdAsync(downloadJobId, ct).ConfigureAwait(false)
                ?? throw new InvalidOperationException($"Download job {downloadJobIdValue:D} was not found.");
            attempts = await attemptRepository.GetByDownloadJobIdAsync(downloadJobId, ct).ConfigureAwait(false);

            // A download-scoped export still needs full context: pull the job's own plan
            // to learn which analysis job it belongs to, then reuse the AnalysisJobId-scoped
            // gathering above for that job's candidates/plans (unless already gathered because
            // AnalysisJobId was also given explicitly).
            if (analysisJob is null)
            {
                DownloadPlanRow? ownPlan = await planRepository
                    .GetByIdAsync(new DownloadPlanId(Guid.Parse(downloadJob.PlanId)), ct).ConfigureAwait(false);
                if (ownPlan is not null)
                    (analysisJob, candidates, plans) = await GatherAnalysisScopeAsync(Guid.Parse(ownPlan.AnalysisJobId), ct).ConfigureAwait(false);
            }
        }

        var stagedFiles = new List<(string RelativePath, string Content)>();
        if (analysisJob is not null)
            stagedFiles.Add(("records/analysis-job.json", JsonSerializer.Serialize(analysisJob, PrettyJson)));
        if (candidates.Count > 0)
            stagedFiles.Add(("records/media-candidates.json", JsonSerializer.Serialize(candidates, PrettyJson)));
        if (plans.Count > 0)
            stagedFiles.Add(("records/download-plans.json", JsonSerializer.Serialize(plans, PrettyJson)));
        if (downloadJob is not null)
            stagedFiles.Add(("records/download-job.json", JsonSerializer.Serialize(downloadJob, PrettyJson)));
        if (attempts.Count > 0)
            stagedFiles.Add(("records/download-attempts.json", JsonSerializer.Serialize(attempts, PrettyJson)));

        CanaryScanResult scanResult = RedactionCanaryScanner.Scan(stagedFiles);
        if (scanResult.MatchCount > 0)
            throw new DiagnosticExportBlockedException(scanResult.MatchCount, scanResult.SafeDescriptions);

        var fileEntries = new List<DiagnosticFileEntry>(stagedFiles.Count);
        var encodedFiles = new List<(string RelativePath, byte[] Bytes)>(stagedFiles.Count);
        foreach ((string relativePath, string content) in stagedFiles)
        {
            byte[] bytes = Encoding.UTF8.GetBytes(content);
            fileEntries.Add(new DiagnosticFileEntry
            {
                Path = relativePath,
                Sha256 = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant(),
                SizeBytes = bytes.LongLength,
                Classification = FileClassification.PersonalRedacted,
            });
            encodedFiles.Add((relativePath, bytes));
        }

        var manifest = new DiagnosticPackageManifestV1
        {
            PackageId = Guid.NewGuid(),
            CreatedAtUtc = DateTimeOffset.UtcNow,
            AppVersion = System.Reflection.Assembly.GetExecutingAssembly().GetName().Version?.ToString() ?? "0.0.0-dev",
            AnalysisJobId = request.AnalysisJobId,
            DownloadJobId = request.DownloadJobId,
            Files = fileEntries,
            Redaction = new RedactionInfo
            {
                ScannerVersion = RedactionCanaryScanner.ScannerVersion,
                CanaryMatches = 0,
                BlockedSecretFields = 0,
            },
        };

        Directory.CreateDirectory(request.OutputDirectory);
        string zipFileName = $"{manifest.PackageId:N}.zip";
        string zipPath = Path.Combine(request.OutputDirectory, zipFileName);
        WriteZip(zipPath, encodedFiles, manifest);

        string now = DateTimeOffset.UtcNow.ToString("O");
        await packageRepository.InsertAsync(new DiagnosticPackageRow
        {
            Id = manifest.PackageId.ToString("D"),
            AnalysisJobId = request.AnalysisJobId?.ToString("D"),
            DownloadJobId = request.DownloadJobId?.ToString("D"),
            RelativePath = zipFileName,
            ManifestJson = JsonSerializer.Serialize(manifest),
            CreatedAtUtc = now,
            ExpiresAtUtc = DateTimeOffset.UtcNow.AddDays(7).ToString("O"),
        }, ct).ConfigureAwait(false);

        return manifest;
    }

    private async Task<(AnalysisJobRow? AnalysisJob, IReadOnlyList<MediaCandidateRow> Candidates, IReadOnlyList<DownloadPlanRow> Plans)> GatherAnalysisScopeAsync(
        Guid analysisJobIdValue, CancellationToken ct)
    {
        var analysisJobId = new AnalysisJobId(analysisJobIdValue);
        AnalysisJobRow analysisJob = await analysisJobRepository.GetByIdAsync(analysisJobId, ct).ConfigureAwait(false)
            ?? throw new InvalidOperationException($"Analysis job {analysisJobIdValue:D} was not found.");
        IReadOnlyList<MediaCandidateRow> candidates = await candidateRepository.GetByAnalysisJobIdAsync(analysisJobId, ct).ConfigureAwait(false);
        IReadOnlyList<DownloadPlanRow> plans = await planRepository.GetByAnalysisJobIdAsync(analysisJobId, ct).ConfigureAwait(false);
        return (analysisJob, candidates, plans);
    }

    private static void WriteZip(string zipPath, IReadOnlyList<(string RelativePath, byte[] Bytes)> encodedFiles, DiagnosticPackageManifestV1 manifest)
    {
        using FileStream zipStream = File.Create(zipPath);
        using var archive = new ZipArchive(zipStream, ZipArchiveMode.Create);

        foreach ((string relativePath, byte[] bytes) in encodedFiles)
        {
            ZipArchiveEntry entry = archive.CreateEntry(relativePath, CompressionLevel.Optimal);
            using Stream entryStream = entry.Open();
            entryStream.Write(bytes);
        }

        ZipArchiveEntry manifestEntry = archive.CreateEntry("manifest.json", CompressionLevel.Optimal);
        using Stream manifestStream = manifestEntry.Open();
        manifestStream.Write(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(manifest, PrettyJson)));
    }
}
