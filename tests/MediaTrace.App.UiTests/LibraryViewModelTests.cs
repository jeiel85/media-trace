using MediaTrace.App.ViewModels;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.StateMachines;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class LibraryViewModelTests : IAsyncDisposable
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
    public async Task RefreshAsync_PopulatesItemsFromRepository()
    {
        Repos repos = await CreateRepositoriesAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        string downloadJobId = await SeedCompletedDownloadJobAsync(repos, now);

        await repos.Library.InsertAsync(new LibraryItemRow
        {
            Id = LibraryItemId.New().ToString(),
            DownloadJobId = downloadJobId,
            Title = "Fixture Title",
            SourceHost = "example.com",
            SourcePageRedacted = "https://example.com/watch",
            OutputPath = "D:\\Downloads\\video.mp4",
            FileSize = 2_500_000,
            MediaSummaryJson = "{}",
            CompletedAtUtc = now,
        });

        using var vm = new LibraryViewModel(repos.Library);
        await vm.RefreshCommand.ExecuteAsync(null);

        Assert.AreEqual(1, vm.Items.Count);
        Assert.AreEqual("Fixture Title", vm.Items[0].Title);
        Assert.AreEqual("example.com", vm.Items[0].SourceHost);
        StringAssert.Contains(vm.Items[0].FileSizeDisplay, "MB");
    }

    [TestMethod]
    public async Task OpenContainingFolderCommand_MissingFile_DoesNotThrow()
    {
        Repos repos = await CreateRepositoriesAsync();
        using var vm = new LibraryViewModel(repos.Library);
        var item = new LibraryItemViewModel(new LibraryItemRow
        {
            Id = LibraryItemId.New().ToString(),
            DownloadJobId = DownloadJobId.New().ToString(),
            Title = "Missing",
            SourceHost = "example.com",
            SourcePageRedacted = "https://example.com/watch",
            OutputPath = Path.Combine(Path.GetTempPath(), $"mt_missing_{Guid.NewGuid():N}.mp4"),
            FileSize = 0,
            MediaSummaryJson = "{}",
            CompletedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
        });

        // Must not throw or attempt to launch Explorer for a file that no longer exists.
        vm.OpenContainingFolderCommand.Execute(item);
    }

    private static async Task<string> SeedCompletedDownloadJobAsync(Repos repos, string now)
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

        string downloadJobId = DownloadJobId.New().ToString();
        await repos.Jobs.InsertAsync(new DownloadJobRow
        {
            Id = downloadJobId,
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = nameof(DownloadState.Completed),
            Priority = 0,
            OutputPath = "D:\\Downloads\\video.mp4",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            CompletedAtUtc = now,
            RowVersion = 0,
        });

        return downloadJobId;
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
            new LibraryItemRepository(factory));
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
        ILibraryItemRepository Library);
}
