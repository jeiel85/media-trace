using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using MediaTrace.Contracts;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.StateMachines;
using MediaTrace.Downloads.Diagnostics;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Downloads.Tests.Diagnostics;

[TestClass]
public sealed class DiagnosticPackageBuilderTests : IAsyncDisposable
{
    private SqliteConnection? _keepAlive;
    private readonly List<string> _tempDirs = [];

    public async ValueTask DisposeAsync()
    {
        if (_keepAlive is not null)
        {
            await _keepAlive.DisposeAsync();
            _keepAlive = null;
        }
        foreach (string dir in _tempDirs)
        {
            if (Directory.Exists(dir))
                Directory.Delete(dir, recursive: true);
        }
    }

    [TestMethod]
    public async Task BuildAsync_AnalysisJobScope_WritesCleanZipMatchingManifest()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId, string planId) = await SeedAnalysisScopeAsync(repos, now);
        string outputDir = MakeTempDir();

        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);
        DiagnosticPackageManifestV1 manifest = await builder.BuildAsync(new BuildDiagnosticPackageRequest
        {
            AnalysisJobId = Guid.Parse(analysisJobId),
            OutputDirectory = outputDir,
        }, CancellationToken.None);

        Assert.AreEqual(0, manifest.Redaction.CanaryMatches);
        Assert.AreEqual(RedactionCanaryScanner.ScannerVersion, manifest.Redaction.ScannerVersion);

        string zipPath = Path.Combine(outputDir, $"{manifest.PackageId:N}.zip");
        Assert.IsTrue(File.Exists(zipPath), $"expected zip at {zipPath}");

        using ZipArchive archive = ZipFile.OpenRead(zipPath);
        var entryNames = archive.Entries.Select(e => e.FullName).ToHashSet(StringComparer.Ordinal);
        Assert.IsTrue(entryNames.Contains("manifest.json"));
        Assert.IsTrue(entryNames.Contains("records/analysis-job.json"));
        Assert.IsTrue(entryNames.Contains("records/media-candidates.json"));
        Assert.IsTrue(entryNames.Contains("records/download-plans.json"));
        Assert.IsFalse(entryNames.Contains("records/download-job.json"), "no download job was in scope");
        Assert.IsFalse(entryNames.Contains("records/download-attempts.json"), "no download job was in scope");

        AssertManifestFilesMatchZipContents(archive, manifest);

        DiagnosticPackageRow? persisted = await repos.Packages.GetByIdAsync(new DiagnosticPackageId(manifest.PackageId));
        Assert.IsNotNull(persisted);
        Assert.AreEqual($"{manifest.PackageId:N}.zip", persisted.RelativePath);
        Assert.AreEqual(analysisJobId, persisted.AnalysisJobId);
        Assert.IsNull(persisted.DownloadJobId);
    }

    [TestMethod]
    public async Task BuildAsync_DownloadJobScope_IncludesFullAnalysisContext()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId, string planId) = await SeedAnalysisScopeAsync(repos, now);

        string downloadJobId = DownloadJobId.New().ToString();
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = downloadJobId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Failed),
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            CompletedAtUtc = now,
            RowVersion = 0,
        });
        await repos.Attempts.InsertAsync(new DownloadAttemptRow
        {
            DownloadJobId = downloadJobId,
            AttemptNumber = 1,
            Engine = "Httpx",
            PlanHash = new string('0', 64),
            ToolVersionsJson = "{}",
            StartedAtUtc = now,
            CompletedAtUtc = now,
            Outcome = "Failed",
        });

        string outputDir = MakeTempDir();
        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);
        DiagnosticPackageManifestV1 manifest = await builder.BuildAsync(new BuildDiagnosticPackageRequest
        {
            DownloadJobId = Guid.Parse(downloadJobId),
            OutputDirectory = outputDir,
        }, CancellationToken.None);

        Assert.AreEqual(0, manifest.Redaction.CanaryMatches);

        string zipPath = Path.Combine(outputDir, $"{manifest.PackageId:N}.zip");
        using ZipArchive archive = ZipFile.OpenRead(zipPath);
        var entryNames = archive.Entries.Select(e => e.FullName).ToHashSet(StringComparer.Ordinal);
        Assert.IsTrue(entryNames.Contains("manifest.json"));
        Assert.IsTrue(entryNames.Contains("records/analysis-job.json"), "download-scoped export must still carry analysis context");
        Assert.IsTrue(entryNames.Contains("records/media-candidates.json"));
        Assert.IsTrue(entryNames.Contains("records/download-plans.json"));
        Assert.IsTrue(entryNames.Contains("records/download-job.json"));
        Assert.IsTrue(entryNames.Contains("records/download-attempts.json"));

        AssertManifestFilesMatchZipContents(archive, manifest);

        DiagnosticPackageRow? persisted = await repos.Packages.GetByIdAsync(new DiagnosticPackageId(manifest.PackageId));
        Assert.IsNotNull(persisted);
        Assert.AreEqual(downloadJobId, persisted.DownloadJobId);
        Assert.IsNull(persisted.AnalysisJobId);
    }

    [TestMethod]
    public async Task BuildAsync_NeitherIdGiven_ThrowsArgumentException()
    {
        Repos repos = await CreateRepositoriesAsync();
        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);

        await Assert.ThrowsExactlyAsync<ArgumentException>(() => builder.BuildAsync(new BuildDiagnosticPackageRequest
        {
            OutputDirectory = MakeTempDir(),
        }, CancellationToken.None));
    }

    [TestMethod]
    public async Task BuildAsync_SecretShapedValueInSourceRow_BlocksExportAndWritesNothing()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");

        string analysisJobId = AnalysisJobId.New().ToString();
        await repos.AnalysisJobs.InsertAsync(new AnalysisJobRow
        {
            Id = analysisJobId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            OriginalUrlRedacted = "https://example.com/video",
            State = "Completed",
            ProtectionStatus = "None",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            AppVersion = "1.0.0",
            ContractVersion = 1,
            RowVersion = 0,
        });
        string candidateId = CandidateId.New().ToString();
        // A raw signed URL leaking into a "*_redacted" field would be a bug elsewhere in the
        // pipeline (ADR 0007), but this is exactly the case the canary scan exists to catch.
        await repos.Candidates.InsertAsync(new MediaCandidateRow
        {
            Id = candidateId,
            AnalysisJobId = analysisJobId,
            SourceType = "DirectFile",
            DisplayUrlRedacted = "https://cdn.example.com/video.mp4?signature=leaked-signature-value",
            RequiresSession = false,
            ProtectionStatus = "None",
            Score = 100,
            ScoreExplanationJson = "[]",
            CandidateJsonRedacted = "{}",
            ObservedAtUtc = now,
        });

        string outputDir = MakeTempDir();
        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);

        DiagnosticExportBlockedException thrown = await Assert.ThrowsExactlyAsync<DiagnosticExportBlockedException>(
            () => builder.BuildAsync(new BuildDiagnosticPackageRequest
            {
                AnalysisJobId = Guid.Parse(analysisJobId),
                OutputDirectory = outputDir,
            }, CancellationToken.None));

        Assert.IsTrue(thrown.CanaryMatches >= 1);
        Assert.IsFalse(thrown.Descriptions.Any(d => d.Contains("leaked-signature-value", StringComparison.Ordinal)));

        Assert.AreEqual(0, Directory.GetFiles(outputDir, "*.zip").Length, "no zip may be written when the export is blocked");
        Assert.AreEqual(0, await repos.Packages.CountAsync(), "no diagnostic_packages row may be inserted when the export is blocked");
    }

    private static void AssertManifestFilesMatchZipContents(ZipArchive archive, DiagnosticPackageManifestV1 manifest)
    {
        foreach (DiagnosticFileEntry expected in manifest.Files)
        {
            ZipArchiveEntry? entry = archive.GetEntry(expected.Path);
            Assert.IsNotNull(entry, $"manifest references '{expected.Path}' which is missing from the zip");

            using MemoryStream buffer = new();
            using (Stream entryStream = entry.Open())
                entryStream.CopyTo(buffer);
            byte[] bytes = buffer.ToArray();

            Assert.AreEqual(expected.SizeBytes, bytes.LongLength, $"size mismatch for {expected.Path}");
            string actualSha256 = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            Assert.AreEqual(expected.Sha256, actualSha256, $"sha256 mismatch for {expected.Path}");
            Assert.AreEqual(FileClassification.PersonalRedacted, expected.Classification);
        }
    }

    private static async Task<(string AnalysisJobId, string CandidateId, string PlanId)> SeedAnalysisScopeAsync(Repos repos, string now)
    {
        string analysisJobId = AnalysisJobId.New().ToString();
        await repos.AnalysisJobs.InsertAsync(new AnalysisJobRow
        {
            Id = analysisJobId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            OriginalUrlRedacted = "https://example.com/video",
            State = "Completed",
            ProtectionStatus = "None",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            AppVersion = "1.0.0",
            ContractVersion = 1,
            RowVersion = 0,
        });

        string candidateId = CandidateId.New().ToString();
        await repos.Candidates.InsertAsync(new MediaCandidateRow
        {
            Id = candidateId,
            AnalysisJobId = analysisJobId,
            SourceType = "DirectFile",
            DisplayUrlRedacted = "https://example.com/video.mp4",
            RequiresSession = false,
            ProtectionStatus = "None",
            Score = 250,
            ScoreExplanationJson = "[]",
            CandidateJsonRedacted = "{}",
            ObservedAtUtc = now,
        });

        string planId = Guid.NewGuid().ToString("D");
        await repos.Plans.InsertAsync(new DownloadPlanRow
        {
            Id = planId,
            AnalysisJobId = analysisJobId,
            CandidateId = candidateId,
            PlanVersion = 1,
            PlanHash = new string('0', 64),
            PlanJsonRedacted = "{}",
            CreatedAtUtc = now,
        });

        return (analysisJobId, candidateId, planId);
    }

    private string MakeTempDir()
    {
        string dir = Path.Combine(Path.GetTempPath(), $"mt_diag_{Guid.NewGuid():N}");
        Directory.CreateDirectory(dir);
        _tempDirs.Add(dir);
        return dir;
    }

    private async Task<Repos> CreateRepositoriesAsync()
    {
        string dbName = $"file:memdb_{Guid.NewGuid():N}?cache=shared";
        string connectionString = $"Data Source={dbName}";

        _keepAlive = new SqliteConnection(connectionString);
        await _keepAlive.OpenAsync();

        var factory = new SqliteConnectionFactory(connectionString);
        string? migrationsDir = GetMigrationsDirectory();
        if (migrationsDir is null)
        {
            Assert.Inconclusive("Migrations directory not found");
            throw new InvalidOperationException("unreachable");
        }

        var runner = new MigrationRunner(factory);
        await runner.RunMigrationsAsync(migrationsDir);

        return new Repos(
            new AnalysisJobRepository(factory),
            new MediaCandidateRepository(factory),
            new DownloadPlanRepository(factory),
            new DownloadJobRepository(factory),
            new DownloadAttemptRepository(factory),
            new DiagnosticPackageRepository(factory));
    }

    private static string? GetMigrationsDirectory()
    {
        string[] candidates =
        [
            Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "..", "database", "migrations"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "..", "..", "..", "..", "database", "migrations"),
        ];

        foreach (string candidate in candidates)
        {
            string resolved = Path.GetFullPath(candidate);
            if (Directory.Exists(resolved))
                return resolved;
        }
        return null;
    }

    private sealed record Repos(
        IAnalysisJobRepository AnalysisJobs,
        IMediaCandidateRepository Candidates,
        IDownloadPlanRepository Plans,
        IDownloadJobRepository Jobs,
        IDownloadAttemptRepository Attempts,
        IDiagnosticPackageRepository Packages);
}
