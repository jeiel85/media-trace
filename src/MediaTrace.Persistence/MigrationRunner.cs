using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence;

public sealed class MigrationRunner(SqliteConnectionFactory connectionFactory)
{
    public async Task RunMigrationsAsync(string migrationsDirectory, CancellationToken cancellationToken = default)
    {
        await using var connection = await connectionFactory.CreateAsync(cancellationToken);
        await EnsureMigrationTableAsync(connection, cancellationToken);

        var appliedVersions = await GetAppliedVersionsAsync(connection, cancellationToken);
        var migrationFiles = Directory.GetFiles(migrationsDirectory, "*.sql")
            .OrderBy(f => f)
            .ToList();

        foreach (var migrationFile in migrationFiles)
        {
            var version = ParseVersion(Path.GetFileNameWithoutExtension(migrationFile));
            if (version is null || appliedVersions.Contains(version.Value))
                continue;

            var sql = await File.ReadAllTextAsync(migrationFile, cancellationToken);
            var checksum = ComputeChecksum(sql);

            await ApplyMigrationAsync(connection, version.Value, Path.GetFileNameWithoutExtension(migrationFile), sql, checksum, cancellationToken);
        }
    }

    private static async Task EnsureMigrationTableAsync(SqliteConnection connection, CancellationToken cancellationToken)
    {
        await using var command = connection.CreateCommand();
        command.CommandText = """
            CREATE TABLE IF NOT EXISTS _SchemaMigrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                checksum_sha256 TEXT NOT NULL,
                applied_at_utc TEXT NOT NULL
            );
            """;
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    private static async Task<HashSet<int>> GetAppliedVersionsAsync(SqliteConnection connection, CancellationToken cancellationToken)
    {
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT version FROM _SchemaMigrations";

        var versions = new HashSet<int>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            versions.Add(reader.GetInt32(0));
        }
        return versions;
    }

    private static async Task ApplyMigrationAsync(SqliteConnection connection, int version, string name, string sql, string checksum, CancellationToken cancellationToken)
    {
        await using var transaction = (SqliteTransaction)await connection.BeginTransactionAsync(cancellationToken);

        try
        {
            var statements = SplitStatements(sql);
            foreach (var statement in statements)
            {
                await using var command = connection.CreateCommand();
                command.Transaction = transaction;
                command.CommandText = statement;
                await command.ExecuteNonQueryAsync(cancellationToken);
            }

            await using var insertCommand = connection.CreateCommand();
            insertCommand.Transaction = transaction;
            insertCommand.CommandText = """
                INSERT INTO _SchemaMigrations (version, name, checksum_sha256, applied_at_utc)
                VALUES ($version, $name, $checksum, $applied_at_utc);
                """;
            insertCommand.Parameters.AddWithValue("$version", version);
            insertCommand.Parameters.AddWithValue("$name", name);
            insertCommand.Parameters.AddWithValue("$checksum", checksum);
            insertCommand.Parameters.AddWithValue("$applied_at_utc", DateTimeOffset.UtcNow.ToString("O"));
            await insertCommand.ExecuteNonQueryAsync(cancellationToken);

            await transaction.CommitAsync(cancellationToken);
        }
        catch
        {
            await transaction.RollbackAsync(cancellationToken);
            throw;
        }
    }

    private static List<string> SplitStatements(string sql)
    {
        var statements = new List<string>();
        var current = new StringBuilder();

        foreach (var line in sql.Split(["\r\n", "\n", "\r"], StringSplitOptions.None))
        {
            var trimmed = line.Trim();

            if (trimmed.Length == 0 || trimmed.StartsWith("--", StringComparison.Ordinal))
                continue;

            if (trimmed.StartsWith("PRAGMA ", StringComparison.OrdinalIgnoreCase))
                continue;

            current.AppendLine(line);

            if (trimmed.EndsWith(';'))
            {
                var statement = current.ToString().Trim();
                if (statement.Length > 0)
                    statements.Add(statement);
                current.Clear();
            }
        }

        var remaining = current.ToString().Trim();
        if (remaining.Length > 0)
            statements.Add(remaining);

        return statements;
    }

    private static int? ParseVersion(string fileName)
    {
        if (int.TryParse(fileName.Split('_')[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out var version))
            return version;
        return null;
    }

    private static string ComputeChecksum(string content)
    {
        var bytes = Encoding.UTF8.GetBytes(content);
        var hash = SHA256.HashData(bytes);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }
}
