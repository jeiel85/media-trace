using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Persistence.Tests;

[TestClass]
public sealed class QueuePersistenceTests : IAsyncDisposable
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
    public async Task DownloadPlanRepository_InsertAndRetrieve()
    {
        var factory = await CreateInitializedFactoryAsync();
        var now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId) = await SeedAnalysisJobAndCandidateAsync(factory, now);

        var repo = new DownloadPlanRepository(factory);
        string planId = Guid.NewGuid().ToString("D");
        var plan = new DownloadPlanRow
        {
            Id = planId,
            AnalysisJobId = analysisJobId,
            CandidateId = candidateId,
            PlanVersion = 1,
            PlanHash = new string('0', 64),
            PlanJsonRedacted = "{}",
            CreatedAtUtc = now,
        };

        await repo.InsertAsync(plan);
        DownloadPlanRow? retrieved = await repo.GetByIdAsync(new DownloadPlanId(Guid.Parse(planId)));

        Assert.IsNotNull(retrieved);
        Assert.AreEqual(plan.Id, retrieved.Id);
        Assert.AreEqual(plan.PlanHash, retrieved.PlanHash);

        IReadOnlyList<DownloadPlanRow> byAnalysis = await repo.GetByAnalysisJobIdAsync(new AnalysisJobId(Guid.Parse(analysisJobId)));
        Assert.AreEqual(1, byAnalysis.Count);

        Assert.AreEqual(1, await repo.CountAsync());
        await repo.DeleteAsync(new DownloadPlanId(Guid.Parse(planId)));
        Assert.IsNull(await repo.GetByIdAsync(new DownloadPlanId(Guid.Parse(planId))));
    }

    [TestMethod]
    public async Task DownloadAttemptRepository_InsertUpdateAndQuery()
    {
        var factory = await CreateInitializedFactoryAsync();
        var now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId) = await SeedAnalysisJobAndCandidateAsync(factory, now);
        string planId = await SeedDownloadPlanAsync(factory, analysisJobId, candidateId, now);
        string downloadJobId = await SeedDownloadJobAsync(factory, planId, now);

        var repo = new DownloadAttemptRepository(factory);
        var attempt = new DownloadAttemptRow
        {
            DownloadJobId = downloadJobId,
            AttemptNumber = 1,
            Engine = "Httpx",
            PlanHash = new string('0', 64),
            ToolVersionsJson = "{}",
            StartedAtUtc = now,
        };

        long attemptId = await repo.InsertAsync(attempt);
        Assert.IsTrue(attemptId > 0);

        IReadOnlyList<DownloadAttemptRow> byJob = await repo.GetByDownloadJobIdAsync(new DownloadJobId(Guid.Parse(downloadJobId)));
        Assert.AreEqual(1, byJob.Count);
        Assert.IsNull(byJob[0].CompletedAtUtc);

        var completed = new DownloadAttemptRow
        {
            Id = attemptId,
            DownloadJobId = downloadJobId,
            AttemptNumber = 1,
            Engine = "Httpx",
            PlanHash = new string('0', 64),
            ToolVersionsJson = "{}",
            StartedAtUtc = now,
            CompletedAtUtc = DateTimeOffset.UtcNow.ToString("O"),
            Outcome = "Completed",
        };
        await repo.UpdateAsync(completed);

        IReadOnlyList<DownloadAttemptRow> afterUpdate = await repo.GetByDownloadJobIdAsync(new DownloadJobId(Guid.Parse(downloadJobId)));
        Assert.AreEqual("Completed", afterUpdate[0].Outcome);
        Assert.IsNotNull(afterUpdate[0].CompletedAtUtc);
        Assert.AreEqual(1, await repo.CountByDownloadJobIdAsync(new DownloadJobId(Guid.Parse(downloadJobId))));
    }

    [TestMethod]
    public async Task LibraryItemRepository_InsertRetrieveSearchAndDelete()
    {
        var factory = await CreateInitializedFactoryAsync();
        var now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId) = await SeedAnalysisJobAndCandidateAsync(factory, now);
        string planId = await SeedDownloadPlanAsync(factory, analysisJobId, candidateId, now);
        string downloadJobId = await SeedDownloadJobAsync(factory, planId, now);

        var repo = new LibraryItemRepository(factory);
        string itemId = Guid.NewGuid().ToString("D");
        var item = new LibraryItemRow
        {
            Id = itemId,
            DownloadJobId = downloadJobId,
            Title = "Fixture Video [720p]",
            SourceHost = "example.com",
            SourcePageRedacted = "https://example.com/watch",
            OutputPath = "D:\\Downloads\\Fixture video [720p].mp4",
            FileSize = 12_345,
            MediaSummaryJson = "{}",
            CompletedAtUtc = now,
        };

        await repo.InsertAsync(item);
        LibraryItemRow? retrieved = await repo.GetByIdAsync(new LibraryItemId(Guid.Parse(itemId)));
        Assert.IsNotNull(retrieved);
        Assert.AreEqual(item.Title, retrieved.Title);

        LibraryItemRow? byJob = await repo.GetByDownloadJobIdAsync(new DownloadJobId(Guid.Parse(downloadJobId)));
        Assert.IsNotNull(byJob);
        Assert.AreEqual(itemId, byJob.Id);

        IReadOnlyList<LibraryItemRow> searched = await repo.GetAllAsync(titleSearch: "fixture");
        Assert.AreEqual(1, searched.Count);
        IReadOnlyList<LibraryItemRow> notFound = await repo.GetAllAsync(titleSearch: "nonexistent");
        Assert.AreEqual(0, notFound.Count);

        Assert.AreEqual(1, await repo.CountAsync());
        await repo.DeleteAsync(new LibraryItemId(Guid.Parse(itemId)));
        Assert.IsNull(await repo.GetByIdAsync(new LibraryItemId(Guid.Parse(itemId))));
    }

    [TestMethod]
    public async Task LibraryItemRepository_SearchEscapesLikeWildcards()
    {
        var factory = await CreateInitializedFactoryAsync();
        var now = DateTimeOffset.UtcNow.ToString("O");
        (string analysisJobId, string candidateId) = await SeedAnalysisJobAndCandidateAsync(factory, now);
        string planId = await SeedDownloadPlanAsync(factory, analysisJobId, candidateId, now);
        string downloadJobId = await SeedDownloadJobAsync(factory, planId, now);

        var repo = new LibraryItemRepository(factory);
        await repo.InsertAsync(new LibraryItemRow
        {
            Id = Guid.NewGuid().ToString("D"),
            DownloadJobId = downloadJobId,
            Title = "100% Guaranteed_Title",
            SourceHost = "example.com",
            SourcePageRedacted = "https://example.com/watch",
            OutputPath = "D:\\Downloads\\video.mp4",
            FileSize = 1,
            MediaSummaryJson = "{}",
            CompletedAtUtc = now,
        });

        // A literal "%" or "_" in the search term must be treated as literal characters,
        // not SQL LIKE wildcards - otherwise "_Title" would also match completely
        // unrelated titles via the single-character wildcard.
        IReadOnlyList<LibraryItemRow> literalMatch = await repo.GetAllAsync(titleSearch: "100% Guaranteed_Title");
        Assert.AreEqual(1, literalMatch.Count);
    }

    [TestMethod]
    public async Task DiagnosticPackageRepository_InsertRetrieveExpiredAndDelete()
    {
        var factory = await CreateInitializedFactoryAsync();

        var repo = new DiagnosticPackageRepository(factory);
        string expiredId = Guid.NewGuid().ToString("D");
        string freshId = Guid.NewGuid().ToString("D");
        DateTimeOffset now = DateTimeOffset.UtcNow;

        await repo.InsertAsync(new DiagnosticPackageRow
        {
            Id = expiredId,
            RelativePath = $"{expiredId}.zip",
            ManifestJson = "{}",
            CreatedAtUtc = now.AddDays(-10).ToString("O"),
            ExpiresAtUtc = now.AddDays(-3).ToString("O"),
        });
        await repo.InsertAsync(new DiagnosticPackageRow
        {
            Id = freshId,
            RelativePath = $"{freshId}.zip",
            ManifestJson = "{}",
            CreatedAtUtc = now.ToString("O"),
            ExpiresAtUtc = now.AddDays(7).ToString("O"),
        });

        DiagnosticPackageRow? retrieved = await repo.GetByIdAsync(new DiagnosticPackageId(Guid.Parse(freshId)));
        Assert.IsNotNull(retrieved);
        Assert.AreEqual(2, await repo.CountAsync());

        IReadOnlyList<DiagnosticPackageRow> expired = await repo.GetExpiredAsync(now);
        Assert.AreEqual(1, expired.Count);
        Assert.AreEqual(expiredId, expired[0].Id);

        await repo.DeleteAsync(new DiagnosticPackageId(Guid.Parse(expiredId)));
        Assert.AreEqual(1, await repo.CountAsync());
    }

    private static async Task<(string AnalysisJobId, string CandidateId)> SeedAnalysisJobAndCandidateAsync(SqliteConnectionFactory factory, string now)
    {
        string analysisJobId = AnalysisJobId.New().ToString();
        await using (SqliteConnection conn = await factory.CreateAsync())
        {
            await using SqliteCommand cmd = conn.CreateCommand();
            cmd.CommandText = """
                INSERT INTO analysis_jobs (id, correlation_id, original_url_redacted, state, protection_status,
                    created_at_utc, updated_at_utc, app_version, contract_version, row_version)
                VALUES ($id, $cid, $url, 'Created', 'None', $now, $now, '1.0.0', 1, 0)
                """;
            cmd.Parameters.AddWithValue("$id", analysisJobId);
            cmd.Parameters.AddWithValue("$cid", Guid.NewGuid().ToString("D"));
            cmd.Parameters.AddWithValue("$url", "https://example.com/video");
            cmd.Parameters.AddWithValue("$now", now);
            await cmd.ExecuteNonQueryAsync();
        }

        string candidateId = CandidateId.New().ToString();
        await using (SqliteConnection conn = await factory.CreateAsync())
        {
            await using SqliteCommand cmd = conn.CreateCommand();
            cmd.CommandText = """
                INSERT INTO media_candidates (id, analysis_job_id, source_type, display_url_redacted,
                    requires_session, protection_status, score, score_explanation_json, candidate_json_redacted, observed_at_utc)
                VALUES ($id, $jid, 'Direct', 'https://example.com/video', 0, 'None', 100, '{}', '{}', $now)
                """;
            cmd.Parameters.AddWithValue("$id", candidateId);
            cmd.Parameters.AddWithValue("$jid", analysisJobId);
            cmd.Parameters.AddWithValue("$now", now);
            await cmd.ExecuteNonQueryAsync();
        }

        return (analysisJobId, candidateId);
    }

    private static async Task<string> SeedDownloadPlanAsync(SqliteConnectionFactory factory, string analysisJobId, string candidateId, string now)
    {
        string planId = Guid.NewGuid().ToString("D");
        await using SqliteConnection conn = await factory.CreateAsync();
        await using SqliteCommand cmd = conn.CreateCommand();
        cmd.CommandText = """
            INSERT INTO download_plans (id, analysis_job_id, candidate_id, plan_version, plan_hash, plan_json_redacted, created_at_utc)
            VALUES ($id, $jid, $cid, 1, $hash, '{}', $now)
            """;
        cmd.Parameters.AddWithValue("$id", planId);
        cmd.Parameters.AddWithValue("$jid", analysisJobId);
        cmd.Parameters.AddWithValue("$cid", candidateId);
        cmd.Parameters.AddWithValue("$hash", new string('0', 64));
        cmd.Parameters.AddWithValue("$now", now);
        await cmd.ExecuteNonQueryAsync();
        return planId;
    }

    private static async Task<string> SeedDownloadJobAsync(SqliteConnectionFactory factory, string planId, string now)
    {
        string downloadJobId = DownloadJobId.New().ToString();
        await using SqliteConnection conn = await factory.CreateAsync();
        await using SqliteCommand cmd = conn.CreateCommand();
        cmd.CommandText = """
            INSERT INTO download_jobs (id, plan_id, correlation_id, state, priority, output_path,
                created_at_utc, updated_at_utc, row_version)
            VALUES ($id, $plan_id, $cid, 'Queued', 0, $output_path, $now, $now, 0)
            """;
        cmd.Parameters.AddWithValue("$id", downloadJobId);
        cmd.Parameters.AddWithValue("$plan_id", planId);
        cmd.Parameters.AddWithValue("$cid", Guid.NewGuid().ToString("D"));
        cmd.Parameters.AddWithValue("$output_path", "D:\\Downloads\\video.mp4");
        cmd.Parameters.AddWithValue("$now", now);
        await cmd.ExecuteNonQueryAsync();
        return downloadJobId;
    }

    private async Task<SqliteConnectionFactory> CreateInitializedFactoryAsync()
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
            return factory;
        }

        var runner = new MigrationRunner(factory);
        await runner.RunMigrationsAsync(migrationsDir);

        return factory;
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
}
