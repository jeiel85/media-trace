using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using MediaTrace.Persistence;
using MediaTrace.Persistence.Repositories;

namespace MediaTrace.Persistence.Tests;

[TestClass]
public sealed class BootstrapSmokeTests : IAsyncDisposable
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
    public void ProjectLoads() => Assert.IsNotNull(GetType());

    [TestMethod]
    public async Task InitializeInMemoryDb_CreatesTables()
    {
        var factory = await CreateInitializedFactoryAsync();

        await using var connection = await factory.CreateAsync();
        var tables = await GetTableNamesAsync(connection);

        CollectionAssert.Contains(tables, "analysis_jobs", "analysis_jobs table should exist");
        CollectionAssert.Contains(tables, "download_jobs", "download_jobs table should exist");
        CollectionAssert.Contains(tables, "browser_profiles", "browser_profiles table should exist");
        CollectionAssert.Contains(tables, "_SchemaMigrations", "_SchemaMigrations table should exist");
    }

    [TestMethod]
    public async Task AnalysisJobRepository_InsertAndRetrieve()
    {
        var factory = await CreateInitializedFactoryAsync();

        var repo = new AnalysisJobRepository(factory);
        var id = Domain.Ids.AnalysisJobId.New();
        var now = DateTimeOffset.UtcNow.ToString("O");

        var job = new PersistenceModels.AnalysisJobRow
        {
            Id = id.ToString(),
            CorrelationId = Guid.NewGuid().ToString("D"),
            OriginalUrlRedacted = "https://example.com/video",
            State = "Created",
            ProtectionStatus = "None",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            AppVersion = "1.0.0",
            ContractVersion = 1,
            RowVersion = 0
        };

        await repo.InsertAsync(job);
        var retrieved = await repo.GetByIdAsync(id);

        Assert.IsNotNull(retrieved);
        Assert.AreEqual(job.Id, retrieved.Id);
        Assert.AreEqual(job.CorrelationId, retrieved.CorrelationId);
        Assert.AreEqual(job.State, retrieved.State);
    }

    [TestMethod]
    public async Task BrowserProfileRepository_InsertAndRetrieve()
    {
        var factory = await CreateInitializedFactoryAsync();

        var repo = new BrowserProfileRepository(factory);
        var id = Domain.Ids.BrowserProfileId.New();
        var now = DateTimeOffset.UtcNow.ToString("O");

        var profile = new PersistenceModels.BrowserProfileRow
        {
            Id = id.ToString(),
            Name = "test-profile",
            RelativePath = "Profiles/test-profile",
            CreatedAtUtc = now
        };

        await repo.InsertAsync(profile);
        var retrieved = await repo.GetByIdAsync(id);

        Assert.IsNotNull(retrieved);
        Assert.AreEqual(profile.Name, retrieved.Name);
        Assert.AreEqual(profile.RelativePath, retrieved.RelativePath);
    }

    [TestMethod]
    public async Task DownloadJobRepository_InsertAndRetrieve()
    {
        var factory = await CreateInitializedFactoryAsync();
        var now = DateTimeOffset.UtcNow.ToString("O");

        var analysisJobId = Domain.Ids.AnalysisJobId.New().ToString();
        await using (var conn = await factory.CreateAsync())
        {
            await using var cmd = conn.CreateCommand();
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

        var candidateId = Domain.Ids.CandidateId.New().ToString();
        await using (var conn = await factory.CreateAsync())
        {
            await using var cmd = conn.CreateCommand();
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

        var planId = Guid.NewGuid().ToString("D");
        await using (var conn = await factory.CreateAsync())
        {
            await using var cmd = conn.CreateCommand();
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
        }

        var repo = new DownloadJobRepository(factory);
        var id = Domain.Ids.DownloadJobId.New();

        var job = new PersistenceModels.DownloadJobRow
        {
            Id = id.ToString(),
            PlanId = planId,
            CorrelationId = Guid.NewGuid().ToString("D"),
            State = "Queued",
            Priority = 0,
            OutputPath = "/tmp/test.mp4",
            CreatedAtUtc = now,
            UpdatedAtUtc = now,
            RowVersion = 0
        };

        await repo.InsertAsync(job);
        var retrieved = await repo.GetByIdAsync(id);

        Assert.IsNotNull(retrieved);
        Assert.AreEqual(job.Id, retrieved.Id);
        Assert.AreEqual(job.PlanId, retrieved.PlanId);
        Assert.AreEqual(job.State, retrieved.State);
    }

    private async Task<SqliteConnectionFactory> CreateInitializedFactoryAsync()
    {
        var dbName = $"file:memdb_{Guid.NewGuid():N}?cache=shared";
        var connectionString = $"Data Source={dbName}";

        _keepAlive = new SqliteConnection(connectionString);
        await _keepAlive.OpenAsync();

        var factory = new SqliteConnectionFactory(connectionString);

        var migrationsDir = GetMigrationsDirectory();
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
        var candidates = new[]
        {
            Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "..", "database", "migrations"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "..", "..", "..", "..", "database", "migrations")
        };

        foreach (var candidate in candidates)
        {
            var resolved = Path.GetFullPath(candidate);
            if (Directory.Exists(resolved))
                return resolved;
        }
        return null;
    }

    private static async Task<List<string>> GetTableNamesAsync(SqliteConnection connection)
    {
        var tables = new List<string>();
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT name FROM sqlite_master WHERE type='table'";
        await using var reader = await command.ExecuteReaderAsync();
        while (await reader.ReadAsync())
        {
            tables.Add(reader.GetString(0));
        }
        return tables;
    }
}
