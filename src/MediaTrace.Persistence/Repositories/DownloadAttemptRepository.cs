using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class DownloadAttemptRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IDownloadAttemptRepository
{
    public async Task<IReadOnlyList<DownloadAttemptRow>> GetByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_attempts WHERE download_job_id = $download_job_id ORDER BY attempt_number ASC";
        command.Parameters.AddWithValue("$download_job_id", downloadJobId.ToString());

        var results = new List<DownloadAttemptRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task<long> InsertAsync(DownloadAttemptRow attempt, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO download_attempts (download_job_id, attempt_number, engine, plan_hash,
                tool_versions_json, started_at_utc, completed_at_utc, outcome, error_json_redacted)
            VALUES ($download_job_id, $attempt_number, $engine, $plan_hash,
                $tool_versions_json, $started_at_utc, $completed_at_utc, $outcome, $error_json_redacted);
            SELECT last_insert_rowid();
            """;
        AddParameters(command, attempt);
        var id = await command.ExecuteScalarAsync(cancellationToken);
        return Convert.ToInt64(id, System.Globalization.CultureInfo.InvariantCulture);
    }

    public async Task UpdateAsync(DownloadAttemptRow attempt, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            UPDATE download_attempts SET
                completed_at_utc = $completed_at_utc, outcome = $outcome, error_json_redacted = $error_json_redacted
            WHERE id = $id
            """;
        command.Parameters.AddWithValue("$id", attempt.Id);
        command.Parameters.AddWithValue("$completed_at_utc", (object?)attempt.CompletedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$outcome", (object?)attempt.Outcome ?? DBNull.Value);
        command.Parameters.AddWithValue("$error_json_redacted", (object?)attempt.ErrorJsonRedacted ?? DBNull.Value);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM download_attempts WHERE download_job_id = $download_job_id";
        command.Parameters.AddWithValue("$download_job_id", downloadJobId.ToString());
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static DownloadAttemptRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetInt64(reader.GetOrdinal("id")),
        DownloadJobId = reader.GetString(reader.GetOrdinal("download_job_id")),
        AttemptNumber = reader.GetInt32(reader.GetOrdinal("attempt_number")),
        Engine = reader.GetString(reader.GetOrdinal("engine")),
        PlanHash = reader.GetString(reader.GetOrdinal("plan_hash")),
        ToolVersionsJson = reader.GetString(reader.GetOrdinal("tool_versions_json")),
        StartedAtUtc = reader.GetString(reader.GetOrdinal("started_at_utc")),
        CompletedAtUtc = reader.IsDBNull(reader.GetOrdinal("completed_at_utc")) ? null : reader.GetString(reader.GetOrdinal("completed_at_utc")),
        Outcome = reader.IsDBNull(reader.GetOrdinal("outcome")) ? null : reader.GetString(reader.GetOrdinal("outcome")),
        ErrorJsonRedacted = reader.IsDBNull(reader.GetOrdinal("error_json_redacted")) ? null : reader.GetString(reader.GetOrdinal("error_json_redacted")),
    };

    private static void AddParameters(SqliteCommand command, DownloadAttemptRow attempt)
    {
        command.Parameters.AddWithValue("$download_job_id", attempt.DownloadJobId);
        command.Parameters.AddWithValue("$attempt_number", attempt.AttemptNumber);
        command.Parameters.AddWithValue("$engine", attempt.Engine);
        command.Parameters.AddWithValue("$plan_hash", attempt.PlanHash);
        command.Parameters.AddWithValue("$tool_versions_json", attempt.ToolVersionsJson);
        command.Parameters.AddWithValue("$started_at_utc", attempt.StartedAtUtc);
        command.Parameters.AddWithValue("$completed_at_utc", (object?)attempt.CompletedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$outcome", (object?)attempt.Outcome ?? DBNull.Value);
        command.Parameters.AddWithValue("$error_json_redacted", (object?)attempt.ErrorJsonRedacted ?? DBNull.Value);
    }
}
