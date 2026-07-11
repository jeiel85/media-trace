using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class DiagnosticPackageRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IDiagnosticPackageRepository
{
    public async Task<DiagnosticPackageRow?> GetByIdAsync(DiagnosticPackageId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM diagnostic_packages WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<DiagnosticPackageRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM diagnostic_packages ORDER BY created_at_utc DESC LIMIT $limit OFFSET $offset";
        command.Parameters.AddWithValue("$limit", limit);
        command.Parameters.AddWithValue("$offset", offset);

        var results = new List<DiagnosticPackageRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task<IReadOnlyList<DiagnosticPackageRow>> GetExpiredAsync(DateTimeOffset asOfUtc, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM diagnostic_packages WHERE expires_at_utc <= $as_of_utc ORDER BY expires_at_utc ASC";
        command.Parameters.AddWithValue("$as_of_utc", asOfUtc.UtcDateTime.ToString("O"));

        var results = new List<DiagnosticPackageRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(DiagnosticPackageRow package, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO diagnostic_packages (id, analysis_job_id, download_job_id, relative_path,
                manifest_json, created_at_utc, expires_at_utc)
            VALUES ($id, $analysis_job_id, $download_job_id, $relative_path,
                $manifest_json, $created_at_utc, $expires_at_utc)
            """;
        AddParameters(command, package);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(DiagnosticPackageId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM diagnostic_packages WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM diagnostic_packages";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static DiagnosticPackageRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        AnalysisJobId = reader.IsDBNull(reader.GetOrdinal("analysis_job_id")) ? null : reader.GetString(reader.GetOrdinal("analysis_job_id")),
        DownloadJobId = reader.IsDBNull(reader.GetOrdinal("download_job_id")) ? null : reader.GetString(reader.GetOrdinal("download_job_id")),
        RelativePath = reader.GetString(reader.GetOrdinal("relative_path")),
        ManifestJson = reader.GetString(reader.GetOrdinal("manifest_json")),
        CreatedAtUtc = reader.GetString(reader.GetOrdinal("created_at_utc")),
        ExpiresAtUtc = reader.GetString(reader.GetOrdinal("expires_at_utc")),
    };

    private static void AddParameters(SqliteCommand command, DiagnosticPackageRow package)
    {
        command.Parameters.AddWithValue("$id", package.Id);
        command.Parameters.AddWithValue("$analysis_job_id", (object?)package.AnalysisJobId ?? DBNull.Value);
        command.Parameters.AddWithValue("$download_job_id", (object?)package.DownloadJobId ?? DBNull.Value);
        command.Parameters.AddWithValue("$relative_path", package.RelativePath);
        command.Parameters.AddWithValue("$manifest_json", package.ManifestJson);
        command.Parameters.AddWithValue("$created_at_utc", package.CreatedAtUtc);
        command.Parameters.AddWithValue("$expires_at_utc", package.ExpiresAtUtc);
    }
}
