using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class DownloadJobRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IDownloadJobRepository
{
    public async Task<DownloadJobRow?> GetByIdAsync(DownloadJobId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_jobs WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<DownloadJobRow?> GetByCorrelationIdAsync(string correlationId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_jobs WHERE correlation_id = $correlation_id";
        command.Parameters.AddWithValue("$correlation_id", correlationId);

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<DownloadJobRow>> GetByStateAsync(string state, int limit = 100, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            SELECT * FROM download_jobs WHERE state = $state
            ORDER BY priority DESC, created_at_utc ASC
            LIMIT $limit
            """;
        command.Parameters.AddWithValue("$state", state);
        command.Parameters.AddWithValue("$limit", limit);

        var results = new List<DownloadJobRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task<IReadOnlyList<DownloadJobRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_jobs ORDER BY created_at_utc DESC LIMIT $limit OFFSET $offset";
        command.Parameters.AddWithValue("$limit", limit);
        command.Parameters.AddWithValue("$offset", offset);

        var results = new List<DownloadJobRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(DownloadJobRow job, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO download_jobs (id, plan_id, correlation_id, state, phase, priority, output_path,
                bytes_downloaded, total_bytes, created_at_utc, started_at_utc, completed_at_utc, updated_at_utc,
                error_json_redacted, row_version)
            VALUES ($id, $plan_id, $correlation_id, $state, $phase, $priority, $output_path,
                $bytes_downloaded, $total_bytes, $created_at_utc, $started_at_utc, $completed_at_utc, $updated_at_utc,
                $error_json_redacted, $row_version)
            """;
        AddParameters(command, job);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task UpdateAsync(DownloadJobRow job, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            UPDATE download_jobs SET
                plan_id = $plan_id, correlation_id = $correlation_id, state = $state, phase = $phase,
                priority = $priority, output_path = $output_path, bytes_downloaded = $bytes_downloaded,
                total_bytes = $total_bytes, started_at_utc = $started_at_utc, completed_at_utc = $completed_at_utc,
                updated_at_utc = $updated_at_utc, error_json_redacted = $error_json_redacted,
                row_version = row_version + 1
            WHERE id = $id AND row_version = $row_version
            """;
        AddParameters(command, job);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(DownloadJobId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM download_jobs WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM download_jobs";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static DownloadJobRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        PlanId = reader.GetString(reader.GetOrdinal("plan_id")),
        CorrelationId = reader.GetString(reader.GetOrdinal("correlation_id")),
        State = reader.GetString(reader.GetOrdinal("state")),
        Phase = reader.IsDBNull(reader.GetOrdinal("phase")) ? null : reader.GetString(reader.GetOrdinal("phase")),
        Priority = reader.GetInt32(reader.GetOrdinal("priority")),
        OutputPath = reader.GetString(reader.GetOrdinal("output_path")),
        BytesDownloaded = reader.IsDBNull(reader.GetOrdinal("bytes_downloaded")) ? null : reader.GetInt64(reader.GetOrdinal("bytes_downloaded")),
        TotalBytes = reader.IsDBNull(reader.GetOrdinal("total_bytes")) ? null : reader.GetInt64(reader.GetOrdinal("total_bytes")),
        CreatedAtUtc = reader.GetString(reader.GetOrdinal("created_at_utc")),
        StartedAtUtc = reader.IsDBNull(reader.GetOrdinal("started_at_utc")) ? null : reader.GetString(reader.GetOrdinal("started_at_utc")),
        CompletedAtUtc = reader.IsDBNull(reader.GetOrdinal("completed_at_utc")) ? null : reader.GetString(reader.GetOrdinal("completed_at_utc")),
        UpdatedAtUtc = reader.GetString(reader.GetOrdinal("updated_at_utc")),
        ErrorJsonRedacted = reader.IsDBNull(reader.GetOrdinal("error_json_redacted")) ? null : reader.GetString(reader.GetOrdinal("error_json_redacted")),
        RowVersion = reader.GetInt64(reader.GetOrdinal("row_version"))
    };

    private static void AddParameters(SqliteCommand command, DownloadJobRow job)
    {
        command.Parameters.AddWithValue("$id", job.Id);
        command.Parameters.AddWithValue("$plan_id", job.PlanId);
        command.Parameters.AddWithValue("$correlation_id", job.CorrelationId);
        command.Parameters.AddWithValue("$state", job.State);
        command.Parameters.AddWithValue("$phase", (object?)job.Phase ?? DBNull.Value);
        command.Parameters.AddWithValue("$priority", job.Priority);
        command.Parameters.AddWithValue("$output_path", job.OutputPath);
        command.Parameters.AddWithValue("$bytes_downloaded", (object?)job.BytesDownloaded ?? DBNull.Value);
        command.Parameters.AddWithValue("$total_bytes", (object?)job.TotalBytes ?? DBNull.Value);
        command.Parameters.AddWithValue("$created_at_utc", job.CreatedAtUtc);
        command.Parameters.AddWithValue("$started_at_utc", (object?)job.StartedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$completed_at_utc", (object?)job.CompletedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$updated_at_utc", job.UpdatedAtUtc);
        command.Parameters.AddWithValue("$error_json_redacted", (object?)job.ErrorJsonRedacted ?? DBNull.Value);
        command.Parameters.AddWithValue("$row_version", job.RowVersion);
    }
}
