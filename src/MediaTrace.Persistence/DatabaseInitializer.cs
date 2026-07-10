using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence;

public sealed class DatabaseInitializer
{
    private readonly SqliteConnectionFactory _connectionFactory;
    private readonly MigrationRunner _migrationRunner;
    private readonly string _migrationsDirectory;

    public DatabaseInitializer(SqliteConnectionFactory connectionFactory, MigrationRunner migrationRunner, string migrationsDirectory)
    {
        _connectionFactory = connectionFactory;
        _migrationRunner = migrationRunner;
        _migrationsDirectory = migrationsDirectory;
    }

    public async Task InitializeAsync(CancellationToken cancellationToken = default)
    {
        EnsureDirectoryExists();
        await _migrationRunner.RunMigrationsAsync(_migrationsDirectory, cancellationToken);
    }

    public async Task InitializeAsync(string connectionString, CancellationToken cancellationToken = default)
    {
        using var factory = new SqliteConnectionFactory(connectionString);
        var runner = new MigrationRunner(factory);
        EnsureDirectoryExists();
        await runner.RunMigrationsAsync(_migrationsDirectory, cancellationToken);
    }

    public static async Task InitializeAsync(string connectionString, string migrationsDirectory, CancellationToken cancellationToken = default)
    {
        using var factory = new SqliteConnectionFactory(connectionString);
        var runner = new MigrationRunner(factory);
        EnsureDirectoryExists(migrationsDirectory);
        await runner.RunMigrationsAsync(migrationsDirectory, cancellationToken);
    }

    public static async Task InitializeInMemoryAsync(CancellationToken cancellationToken = default)
    {
        using var connection = new SqliteConnection("Data Source=:memory:");
        await connection.OpenAsync(cancellationToken);
    }

    private void EnsureDirectoryExists()
    {
        EnsureDirectoryExists(_migrationsDirectory);
    }

    private static void EnsureDirectoryExists(string directory)
    {
        if (!string.IsNullOrEmpty(directory) && !Directory.Exists(directory))
        {
            Directory.CreateDirectory(directory);
        }
    }
}
