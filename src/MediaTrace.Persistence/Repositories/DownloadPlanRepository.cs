using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class DownloadPlanRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IDownloadPlanRepository
{
    public async Task<DownloadPlanRow?> GetByIdAsync(DownloadPlanId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_plans WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<DownloadPlanRow>> GetByAnalysisJobIdAsync(AnalysisJobId analysisJobId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM download_plans WHERE analysis_job_id = $analysis_job_id ORDER BY created_at_utc DESC";
        command.Parameters.AddWithValue("$analysis_job_id", analysisJobId.ToString());

        var results = new List<DownloadPlanRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(DownloadPlanRow plan, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO download_plans (id, analysis_job_id, candidate_id, plan_version, plan_hash,
                plan_json_redacted, created_at_utc)
            VALUES ($id, $analysis_job_id, $candidate_id, $plan_version, $plan_hash,
                $plan_json_redacted, $created_at_utc)
            """;
        AddParameters(command, plan);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(DownloadPlanId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM download_plans WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM download_plans";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static DownloadPlanRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        AnalysisJobId = reader.GetString(reader.GetOrdinal("analysis_job_id")),
        CandidateId = reader.GetString(reader.GetOrdinal("candidate_id")),
        PlanVersion = reader.GetInt32(reader.GetOrdinal("plan_version")),
        PlanHash = reader.GetString(reader.GetOrdinal("plan_hash")),
        PlanJsonRedacted = reader.GetString(reader.GetOrdinal("plan_json_redacted")),
        CreatedAtUtc = reader.GetString(reader.GetOrdinal("created_at_utc")),
    };

    private static void AddParameters(SqliteCommand command, DownloadPlanRow plan)
    {
        command.Parameters.AddWithValue("$id", plan.Id);
        command.Parameters.AddWithValue("$analysis_job_id", plan.AnalysisJobId);
        command.Parameters.AddWithValue("$candidate_id", plan.CandidateId);
        command.Parameters.AddWithValue("$plan_version", plan.PlanVersion);
        command.Parameters.AddWithValue("$plan_hash", plan.PlanHash);
        command.Parameters.AddWithValue("$plan_json_redacted", plan.PlanJsonRedacted);
        command.Parameters.AddWithValue("$created_at_utc", plan.CreatedAtUtc);
    }
}
