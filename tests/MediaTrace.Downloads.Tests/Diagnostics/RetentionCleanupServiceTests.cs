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
public sealed class RetentionCleanupServiceTests : IAsyncDisposable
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
    public async Task RunAsync_DeletesExpiredDiagnosticPackageRowAndFile_LeavesFreshOneAlone()
    {
        Repos repos = await CreateRepositoriesAsync();
        string diagnosticsRoot = MakeTempDir();
        DateTimeOffset now = DateTimeOffset.UtcNow;

        string expiredId = Guid.NewGuid().ToString("D");
        string expiredRelativePath = $"{expiredId}.zip";
        File.WriteAllBytes(Path.Combine(diagnosticsRoot, expiredRelativePath), [1, 2, 3]);
        await repos.Packages.InsertAsync(new DiagnosticPackageRow
        {
            Id = expiredId,
            RelativePath = expiredRelativePath,
            ManifestJson = "{}",
            CreatedAtUtc = now.AddDays(-10).ToString("O"),
            ExpiresAtUtc = now.AddDays(-3).ToString("O"),
        });

        string freshId = Guid.NewGuid().ToString("D");
        string freshRelativePath = $"{freshId}.zip";
        File.WriteAllBytes(Path.Combine(diagnosticsRoot, freshRelativePath), [4, 5, 6]);
        await repos.Packages.InsertAsync(new DiagnosticPackageRow
        {
            Id = freshId,
            RelativePath = freshRelativePath,
            ManifestJson = "{}",
            CreatedAtUtc = now.ToString("O"),
            ExpiresAtUtc = now.AddDays(7).ToString("O"),
        });

        var service = new RetentionCleanupService(repos.Packages, repos.Jobs, diagnosticsRoot);
        RetentionCleanupResult result = await service.RunAsync(CancellationToken.None);

        Assert.AreEqual(1, result.ExpiredDiagnosticPackagesDeleted);
        Assert.IsNull(await repos.Packages.GetByIdAsync(new DiagnosticPackageId(Guid.Parse(expiredId))));
        Assert.IsFalse(File.Exists(Path.Combine(diagnosticsRoot, expiredRelativePath)));

        Assert.IsNotNull(await repos.Packages.GetByIdAsync(new DiagnosticPackageId(Guid.Parse(freshId))));
        Assert.IsTrue(File.Exists(Path.Combine(diagnosticsRoot, freshRelativePath)));
    }

    [TestMethod]
    public async Task RunAsync_DeletesOldFailedJobs_LeavesRecentFailedAndOldCompletedAlone()
    {
        Repos repos = await CreateRepositoriesAsync();
        string diagnosticsRoot = MakeTempDir();
        DateTimeOffset now = DateTimeOffset.UtcNow;
        string planId = await SeedAnalysisPlanAsync(repos, now.ToString("O"));

        string oldFailedId = await SeedDownloadJobAsync(repos, planId, nameof(DownloadState.Failed), now.AddDays(-31));
        string recentFailedId = await SeedDownloadJobAsync(repos, planId, nameof(DownloadState.Failed), now.AddDays(-1));
        string oldCompletedId = await SeedDownloadJobAsync(repos, planId, nameof(DownloadState.Completed), now.AddDays(-40));

        var service = new RetentionCleanupService(repos.Packages, repos.Jobs, diagnosticsRoot);
        RetentionCleanupResult result = await service.RunAsync(CancellationToken.None);

        Assert.AreEqual(1, result.FailedJobsDeleted);
        Assert.IsNull(await repos.Jobs.GetByIdAsync(new DownloadJobId(Guid.Parse(oldFailedId))));
        Assert.IsNotNull(await repos.Jobs.GetByIdAsync(new DownloadJobId(Guid.Parse(recentFailedId))));
        Assert.IsNotNull(await repos.Jobs.GetByIdAsync(new DownloadJobId(Guid.Parse(oldCompletedId))));
    }

    private static async Task<string> SeedAnalysisPlanAsync(Repos repos, string now)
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
            Score = 100,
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

        return planId;
    }

    private static async Task<string> SeedDownloadJobAsync(Repos repos, string planId, string state, DateTimeOffset completedAtUtc)
    {
        string jobId = DownloadJobId.New().ToString();
        string nowText = DateTimeOffset.UtcNow.ToString("O");
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = jobId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = state,
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            CreatedAtUtc = nowText,
            UpdatedAtUtc = nowText,
            CompletedAtUtc = completedAtUtc.ToString("O"),
            RowVersion = 0,
        });
        return jobId;
    }

    private string MakeTempDir()
    {
        string dir = Path.Combine(Path.GetTempPath(), $"mt_retention_{Guid.NewGuid():N}");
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
        IDiagnosticPackageRepository Packages);
}
