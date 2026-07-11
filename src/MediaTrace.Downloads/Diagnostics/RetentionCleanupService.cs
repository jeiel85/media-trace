using System.Globalization;
using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;

namespace MediaTrace.Downloads.Diagnostics;

/// <summary>Counts of what one <see cref="RetentionCleanupService.RunAsync"/> pass actually deleted.</summary>
/// <param name="ExpiredDiagnosticPackagesDeleted">Diagnostic packages (DB row + ZIP file) removed because their expiry had passed.</param>
/// <param name="FailedJobsDeleted">Failed download jobs removed because they completed more than 30 days ago.</param>
public sealed record RetentionCleanupResult(int ExpiredDiagnosticPackagesDeleted, int FailedJobsDeleted);

/// <summary>
/// MT-104: enforces the two retention policies with an actual cleanup implementation in this
/// codebase today (09-storage-security-privacy.md section 11) - expired diagnostics (7 days)
/// and failed-job safe metadata (30 days). Diagnostics are cleaned first: diagnostic_packages
/// has a non-cascading foreign key to download_jobs, so a still-live package referencing a job
/// would otherwise block that job's deletion.
/// </summary>
public sealed class RetentionCleanupService(
    IDiagnosticPackageRepository packageRepository,
    IDownloadJobRepository jobRepository,
    string diagnosticsRootDirectory)
{
    private static readonly TimeSpan FailedJobRetention = TimeSpan.FromDays(30);

    /// <summary>Runs one cleanup pass and returns how many rows/files were actually deleted.</summary>
    public async Task<RetentionCleanupResult> RunAsync(CancellationToken ct)
    {
        int diagnosticsDeleted = await CleanupExpiredDiagnosticsAsync(ct).ConfigureAwait(false);
        int failedJobsDeleted = await CleanupOldFailedJobsAsync(ct).ConfigureAwait(false);
        return new RetentionCleanupResult(diagnosticsDeleted, failedJobsDeleted);
    }

    private async Task<int> CleanupExpiredDiagnosticsAsync(CancellationToken ct)
    {
        IReadOnlyList<DiagnosticPackageRow> expired = await packageRepository
            .GetExpiredAsync(DateTimeOffset.UtcNow, ct).ConfigureAwait(false);

        int deleted = 0;
        foreach (DiagnosticPackageRow package in expired)
        {
            TryDeleteFile(Path.Combine(diagnosticsRootDirectory, package.RelativePath));
            await packageRepository.DeleteAsync(new DiagnosticPackageId(Guid.Parse(package.Id)), ct).ConfigureAwait(false);
            deleted++;
        }
        return deleted;
    }

    private async Task<int> CleanupOldFailedJobsAsync(CancellationToken ct)
    {
        DateTimeOffset cutoffUtc = DateTimeOffset.UtcNow - FailedJobRetention;
        IReadOnlyList<DownloadJobRow> failedJobs = await jobRepository
            .GetByStateAsync("Failed", limit: 1000, ct).ConfigureAwait(false);

        int deleted = 0;
        foreach (DownloadJobRow job in failedJobs)
        {
            // A Failed job should always have CompletedAtUtc set by FailJobAsync, but a
            // missing or unparsable value is skipped rather than aborting the whole sweep.
            if (job.CompletedAtUtc is null)
                continue;
            if (!DateTimeOffset.TryParse(job.CompletedAtUtc, CultureInfo.InvariantCulture, out DateTimeOffset completedAtUtc))
                continue;
            if (completedAtUtc >= cutoffUtc)
                continue;

            await jobRepository.DeleteAsync(new DownloadJobId(Guid.Parse(job.Id)), ct).ConfigureAwait(false);
            deleted++;
        }
        return deleted;
    }

    private static void TryDeleteFile(string path)
    {
        try
        {
            if (File.Exists(path))
                File.Delete(path);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }
}
