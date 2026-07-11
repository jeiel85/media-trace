using MediaTrace.App.ViewModels;
using MediaTrace.Persistence;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;
using Microsoft.Data.Sqlite;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class RulesViewModelTests : IAsyncDisposable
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

    private static string PythonProjectRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
                dir = dir.Parent;
            if (dir is null)
                throw new InvalidOperationException("Could not locate repo root from test base directory.");
            return Path.Combine(dir.FullName, "python");
        }
    }

    private static bool RealWorkerIsAvailable =>
        File.Exists(Path.Combine(PythonProjectRoot, ".venv", "Scripts", "mediatrace-worker.exe"));

    [TestMethod]
    public async Task RefreshAsync_PopulatesRulesFromRepository()
    {
        ISiteRuleRepository repository = await CreateRepositoryAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        await repository.ReplaceAllAsync(
            [
                new SiteRuleRow
                {
                    Id = "example-rule",
                    Version = "1.0.0",
                    SourcePath = "D:\\Rules\\example.json",
                    Enabled = true,
                    Priority = 5,
                    RuleJson = """{"id":"example-rule","hostPatterns":["example.com"]}""",
                    ValidationError = null,
                    LoadedAtUtc = now,
                },
            ], CancellationToken.None);

        var vm = new RulesViewModel(repository, new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"));

        await vm.RefreshCommand.ExecuteAsync(null);

        Assert.AreEqual(1, vm.Rules.Count);
        Assert.AreEqual("example-rule", vm.Rules[0].Id);
        Assert.AreEqual("1.0.0", vm.Rules[0].Version);
        Assert.AreEqual(5, vm.Rules[0].Priority);
        Assert.IsTrue(vm.Rules[0].Enabled);
        Assert.IsFalse(vm.Rules[0].HasValidationError);
        Assert.IsTrue(vm.Rules[0].HostPatterns.Contains("example.com"));
    }

    [TestMethod]
    public async Task ReloadRulesAsync_WorkerUnavailable_SetsStatusMessageWithoutTouchingRepository()
    {
        ISiteRuleRepository repository = await CreateRepositoryAsync();
        string now = DateTimeOffset.UtcNow.ToString("O");
        await repository.ReplaceAllAsync(
            [
                new SiteRuleRow
                {
                    Id = "preexisting-rule",
                    Version = "1.0.0",
                    SourcePath = "D:\\Rules\\preexisting.json",
                    Enabled = true,
                    Priority = 1,
                    RuleJson = """{"id":"preexisting-rule","hostPatterns":[]}""",
                    ValidationError = null,
                    LoadedAtUtc = now,
                },
            ], CancellationToken.None);

        var vm = new RulesViewModel(repository, new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"));

        await vm.ReloadRulesCommand.ExecuteAsync(null);

        Assert.IsFalse(string.IsNullOrWhiteSpace(vm.StatusMessage));
        Assert.AreEqual(1, await repository.CountAsync());
        IReadOnlyList<SiteRuleRow> rows = await repository.GetAllAsync();
        Assert.AreEqual("preexisting-rule", rows[0].Id);
    }

    [TestMethod]
    public async Task ReloadRulesAsync_RealWorker_PersistsEmptyRuleSet()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        ISiteRuleRepository repository = await CreateRepositoryAsync();
        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var connection = new WorkerConnection(supervisor, "MediaTrace.App.UiTests");
        var vm = new RulesViewModel(repository, connection);

        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await vm.ReloadRulesCommand.ExecuteAsync(null).WaitAsync(cts.Token);

        Assert.IsFalse(vm.StatusMessage!.StartsWith("Could not", StringComparison.Ordinal), vm.StatusMessage);
        Assert.AreEqual(0, await repository.CountAsync());
        Assert.AreEqual(0, vm.Rules.Count);
    }

    private async Task<ISiteRuleRepository> CreateRepositoryAsync()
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

        return new SiteRuleRepository(factory);
    }

    private static string? GetMigrationsDirectory()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir is null ? null : Path.Combine(dir.FullName, "database", "migrations");
    }

    private sealed class NeverStartedWorkerSupervisor : IWorkerSupervisor
    {
        public WorkerState State => WorkerState.NotStarted;

        public Stream StandardInput => throw new InvalidOperationException("not started");

        public Stream StandardOutput => throw new InvalidOperationException("not started");

        public Task<WorkerProcess> StartAsync(CancellationToken ct) =>
            throw new InvalidOperationException("not expected to be started by this test");

        public Task ShutdownAsync(CancellationToken ct) => Task.CompletedTask;
    }
}
