using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class AnalysisJobRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IAnalysisJobRepository
{
    public async Task<AnalysisJobRow?> GetByIdAsync(AnalysisJobId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM analysis_jobs WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<AnalysisJobRow?> GetByCorrelationIdAsync(string correlationId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM analysis_jobs WHERE correlation_id = $correlation_id";
        command.Parameters.AddWithValue("$correlation_id", correlationId);

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<AnalysisJobRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM analysis_jobs ORDER BY created_at_utc DESC LIMIT $limit OFFSET $offset";
        command.Parameters.AddWithValue("$limit", limit);
        command.Parameters.AddWithValue("$offset", offset);

        var results = new List<AnalysisJobRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(AnalysisJobRow job, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO analysis_jobs (id, retry_of_id, correlation_id, original_url_redacted, original_url_secret_id,
                state, active_stage, protection_status, created_at_utc, started_at_utc, completed_at_utc, updated_at_utc,
                app_version, contract_version, result_json_redacted, error_json_redacted, row_version)
            VALUES ($id, $retry_of_id, $correlation_id, $original_url_redacted, $original_url_secret_id,
                $state, $active_stage, $protection_status, $created_at_utc, $started_at_utc, $completed_at_utc, $updated_at_utc,
                $app_version, $contract_version, $result_json_redacted, $error_json_redacted, $row_version)
            """;
        AddParameters(command, job);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task UpdateAsync(AnalysisJobRow job, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            UPDATE analysis_jobs SET
                retry_of_id = $retry_of_id, correlation_id = $correlation_id, original_url_redacted = $original_url_redacted,
                original_url_secret_id = $original_url_secret_id, state = $state, active_stage = $active_stage,
                protection_status = $protection_status, started_at_utc = $started_at_utc, completed_at_utc = $completed_at_utc,
                updated_at_utc = $updated_at_utc, app_version = $app_version, contract_version = $contract_version,
                result_json_redacted = $result_json_redacted, error_json_redacted = $error_json_redacted,
                row_version = row_version + 1
            WHERE id = $id AND row_version = $row_version
            """;
        AddParameters(command, job);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(AnalysisJobId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM analysis_jobs WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM analysis_jobs";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static AnalysisJobRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        RetryOfId = reader.IsDBNull(reader.GetOrdinal("retry_of_id")) ? null : reader.GetString(reader.GetOrdinal("retry_of_id")),
        CorrelationId = reader.GetString(reader.GetOrdinal("correlation_id")),
        OriginalUrlRedacted = reader.GetString(reader.GetOrdinal("original_url_redacted")),
        OriginalUrlSecretId = reader.IsDBNull(reader.GetOrdinal("original_url_secret_id")) ? null : reader.GetString(reader.GetOrdinal("original_url_secret_id")),
        State = reader.GetString(reader.GetOrdinal("state")),
        ActiveStage = reader.IsDBNull(reader.GetOrdinal("active_stage")) ? null : reader.GetString(reader.GetOrdinal("active_stage")),
        ProtectionStatus = reader.GetString(reader.GetOrdinal("protection_status")),
        CreatedAtUtc = reader.GetString(reader.GetOrdinal("created_at_utc")),
        StartedAtUtc = reader.IsDBNull(reader.GetOrdinal("started_at_utc")) ? null : reader.GetString(reader.GetOrdinal("started_at_utc")),
        CompletedAtUtc = reader.IsDBNull(reader.GetOrdinal("completed_at_utc")) ? null : reader.GetString(reader.GetOrdinal("completed_at_utc")),
        UpdatedAtUtc = reader.GetString(reader.GetOrdinal("updated_at_utc")),
        AppVersion = reader.GetString(reader.GetOrdinal("app_version")),
        ContractVersion = reader.GetInt32(reader.GetOrdinal("contract_version")),
        ResultJsonRedacted = reader.IsDBNull(reader.GetOrdinal("result_json_redacted")) ? null : reader.GetString(reader.GetOrdinal("result_json_redacted")),
        ErrorJsonRedacted = reader.IsDBNull(reader.GetOrdinal("error_json_redacted")) ? null : reader.GetString(reader.GetOrdinal("error_json_redacted")),
        RowVersion = reader.GetInt64(reader.GetOrdinal("row_version"))
    };

    private static void AddParameters(SqliteCommand command, AnalysisJobRow job)
    {
        command.Parameters.AddWithValue("$id", job.Id);
        command.Parameters.AddWithValue("$retry_of_id", (object?)job.RetryOfId ?? DBNull.Value);
        command.Parameters.AddWithValue("$correlation_id", job.CorrelationId);
        command.Parameters.AddWithValue("$original_url_redacted", job.OriginalUrlRedacted);
        command.Parameters.AddWithValue("$original_url_secret_id", (object?)job.OriginalUrlSecretId ?? DBNull.Value);
        command.Parameters.AddWithValue("$state", job.State);
        command.Parameters.AddWithValue("$active_stage", (object?)job.ActiveStage ?? DBNull.Value);
        command.Parameters.AddWithValue("$protection_status", job.ProtectionStatus);
        command.Parameters.AddWithValue("$created_at_utc", job.CreatedAtUtc);
        command.Parameters.AddWithValue("$started_at_utc", (object?)job.StartedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$completed_at_utc", (object?)job.CompletedAtUtc ?? DBNull.Value);
        command.Parameters.AddWithValue("$updated_at_utc", job.UpdatedAtUtc);
        command.Parameters.AddWithValue("$app_version", job.AppVersion);
        command.Parameters.AddWithValue("$contract_version", job.ContractVersion);
        command.Parameters.AddWithValue("$result_json_redacted", (object?)job.ResultJsonRedacted ?? DBNull.Value);
        command.Parameters.AddWithValue("$error_json_redacted", (object?)job.ErrorJsonRedacted ?? DBNull.Value);
        command.Parameters.AddWithValue("$row_version", job.RowVersion);
    }
}
