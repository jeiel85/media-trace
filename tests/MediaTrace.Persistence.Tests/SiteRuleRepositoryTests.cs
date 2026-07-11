using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Persistence.Tests;

[TestClass]
public sealed class SiteRuleRepositoryTests : IAsyncDisposable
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
    public async Task ReplaceAllAsync_EmptyList_ClearsPreviouslyPopulatedTable()
    {
        var factory = await CreateInitializedFactoryAsync();
        var repo = new SiteRuleRepository(factory);
        string now = DateTimeOffset.UtcNow.ToString("O");

        await repo.ReplaceAllAsync([CreateRule("site-a", now)]);
        Assert.AreEqual(1, await repo.CountAsync());

        await repo.ReplaceAllAsync([]);

        Assert.AreEqual(0, await repo.CountAsync());
    }

    [TestMethod]
    public async Task ReplaceAllAsync_TwoRows_RoundTripsIncludingNullValidationError()
    {
        var factory = await CreateInitializedFactoryAsync();
        var repo = new SiteRuleRepository(factory);
        string now = DateTimeOffset.UtcNow.ToString("O");

        var validRule = CreateRule("site-a", now);
        var invalidRule = new SiteRuleRow
        {
            Id = "site-b",
            Version = "0.0.0",
            SourcePath = "D:\\rules\\site-b.json",
            Enabled = false,
            Priority = 0,
            RuleJson = "{}",
            ValidationError = "invalid JSON: unexpected token",
            LoadedAtUtc = now,
        };

        await repo.ReplaceAllAsync([validRule, invalidRule]);

        SiteRuleRow? retrievedValid = await repo.GetByIdAsync("site-a");
        Assert.IsNotNull(retrievedValid);
        Assert.AreEqual(validRule.Version, retrievedValid.Version);
        Assert.AreEqual(validRule.SourcePath, retrievedValid.SourcePath);
        Assert.IsTrue(retrievedValid.Enabled);
        Assert.IsNull(retrievedValid.ValidationError);

        SiteRuleRow? retrievedInvalid = await repo.GetByIdAsync("site-b");
        Assert.IsNotNull(retrievedInvalid);
        Assert.IsFalse(retrievedInvalid.Enabled);
        Assert.AreEqual(invalidRule.ValidationError, retrievedInvalid.ValidationError);

        Assert.AreEqual(2, await repo.CountAsync());
    }

    [TestMethod]
    public async Task GetAllAsync_ReturnsRowsOrderedByPriorityDescending()
    {
        var factory = await CreateInitializedFactoryAsync();
        var repo = new SiteRuleRepository(factory);
        string now = DateTimeOffset.UtcNow.ToString("O");

        var low = CreateRule("site-low", now, priority: 1);
        var high = CreateRule("site-high", now, priority: 100);
        var mid = CreateRule("site-mid", now, priority: 50);

        await repo.ReplaceAllAsync([low, high, mid]);

        IReadOnlyList<SiteRuleRow> all = await repo.GetAllAsync();

        Assert.AreEqual(3, all.Count);
        Assert.AreEqual("site-high", all[0].Id);
        Assert.AreEqual("site-mid", all[1].Id);
        Assert.AreEqual("site-low", all[2].Id);
    }

    [TestMethod]
    public async Task ReplaceAllAsync_CalledTwice_LeavesOnlySecondCallsRows()
    {
        var factory = await CreateInitializedFactoryAsync();
        var repo = new SiteRuleRepository(factory);
        string now = DateTimeOffset.UtcNow.ToString("O");

        await repo.ReplaceAllAsync([CreateRule("site-first", now), CreateRule("site-second", now)]);
        await repo.ReplaceAllAsync([CreateRule("site-third", now)]);

        IReadOnlyList<SiteRuleRow> all = await repo.GetAllAsync();

        Assert.AreEqual(1, all.Count);
        Assert.AreEqual("site-third", all[0].Id);
        Assert.AreEqual(1, await repo.CountAsync());
    }

    private static SiteRuleRow CreateRule(string id, string now, int priority = 10) => new()
    {
        Id = id,
        Version = "1.0.0",
        SourcePath = $"D:\\rules\\{id}.json",
        Enabled = true,
        Priority = priority,
        RuleJson = "{}",
        ValidationError = null,
        LoadedAtUtc = now,
    };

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
