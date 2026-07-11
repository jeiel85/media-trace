using MediaTrace.App.ViewModels;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.StateMachines;
using MediaTrace.Downloads.Diagnostics;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class QueueViewModelTests : IAsyncDisposable
{
    private SqliteConnection? _keepAlive;

    public async ValueTask DisposeAsync()
    {
        if (_keepAlive is not null)
        {
            await _keepAlive.DisposeAsync();
            _keepAlive = null;
        }
    }

    [TestMethod]
    public async Task RefreshAsync_PopulatesJobsFromRepository()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        string planId = await SeedAnalysisPlanAsync(repos, now);

        string jobId = DownloadJobId.New().ToString();
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = jobId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Downloading),
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            BytesDownloaded = 512,
            TotalBytes = 1024,
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            RowVersion = 0,
        });

        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);
        using var vm = new QueueViewModel(repos.Jobs, builder);

        await vm.RefreshCommand.ExecuteAsync(null);

        Assert.AreEqual(1, vm.Jobs.Count);
        Assert.AreEqual(jobId, vm.Jobs[0].Id);
        Assert.AreEqual(nameof(DownloadState.Downloading), vm.Jobs[0].State);
        StringAssert.Contains(vm.Jobs[0].ProgressSummary, "50%");
    }

    [TestMethod]
    public async Task ExportDiagnosticsAsync_ValidFailedJob_WritesZipAndReportsPath()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        string planId = await SeedAnalysisPlanAsync(repos, now);

        string jobId = DownloadJobId.New().ToString();
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = jobId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Failed),
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            CompletedAtUtc = now,
            ErrorJsonRedacted = """{"code":"DL-001","message":"failed","isRetryable":false}""",
            RowVersion = 0,
        });

        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);
        using var vm = new QueueViewModel(repos.Jobs, builder);
        await vm.RefreshCommand.ExecuteAsync(null);
        QueueJobViewModel job = vm.Jobs.Single(j => j.Id == jobId);

        try
        {
            await vm.ExportDiagnosticsCommand.ExecuteAsync(job);

            Assert.IsNotNull(vm.DiagnosticsStatusMessage);
            StringAssert.Contains(vm.DiagnosticsStatusMessage, "Diagnostic package saved");
            Assert.AreEqual(1, await repos.Packages.CountAsync());
        }
        finally
        {
            string diagnosticsDirectory = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MediaTrace", "Diagnostics");
            IReadOnlyList<DiagnosticPackageRow> packages = await repos.Packages.GetAllAsync(limit: 10, offset: 0);
            foreach (DiagnosticPackageRow package in packages)
            {
                string zipPath = Path.Combine(diagnosticsDirectory, package.RelativePath);
                if (File.Exists(zipPath))
                    File.Delete(zipPath);
            }
        }
    }

    [TestMethod]
    public async Task ExportDiagnosticsAsync_NullJob_DoesNothing()
    {
        Repos repos = await CreateRepositoriesAsync();
        var builder = new DiagnosticPackageBuilder(repos.AnalysisJobs, repos.Candidates, repos.Plans, repos.Jobs, repos.Attempts, repos.Packages);
        using var vm = new QueueViewModel(repos.Jobs, builder);

        await vm.ExportDiagnosticsCommand.ExecuteAsync(null);

        Assert.IsNull(vm.DiagnosticsStatusMessage);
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

    private async Task<Repos> CreateRepositoriesAsync()
    {
        string connectionString = $"Data Source=file:memdb_{Guid.NewGuid():N}?cache=shared";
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
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir is null ? null : Path.Combine(dir.FullName, "database", "migrations");
    }

    private sealed record Repos(
        IAnalysisJobRepository AnalysisJobs,
        IMediaCandidateRepository Candidates,
        IDownloadPlanRepository Plans,
        IDownloadJobRepository Jobs,
        IDownloadAttemptRepository Attempts,
        IDiagnosticPackageRepository Packages);
}
