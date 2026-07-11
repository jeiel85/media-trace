using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class MediaCandidateRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IMediaCandidateRepository
{
    public async Task<MediaCandidateRow?> GetByIdAsync(CandidateId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM media_candidates WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<MediaCandidateRow>> GetByAnalysisJobIdAsync(AnalysisJobId analysisJobId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM media_candidates WHERE analysis_job_id = $analysis_job_id ORDER BY score DESC";
        command.Parameters.AddWithValue("$analysis_job_id", analysisJobId.ToString());

        var results = new List<MediaCandidateRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(MediaCandidateRow candidate, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO media_candidates (id, analysis_job_id, source_type, display_url_redacted,
                request_url_secret_id, request_context_secret_id, content_type, content_length,
                requires_session, protection_status, score, score_explanation_json,
                candidate_json_redacted, observed_at_utc)
            VALUES ($id, $analysis_job_id, $source_type, $display_url_redacted,
                $request_url_secret_id, $request_context_secret_id, $content_type, $content_length,
                $requires_session, $protection_status, $score, $score_explanation_json,
                $candidate_json_redacted, $observed_at_utc)
            """;
        AddParameters(command, candidate);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM media_candidates";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static MediaCandidateRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        AnalysisJobId = reader.GetString(reader.GetOrdinal("analysis_job_id")),
        SourceType = reader.GetString(reader.GetOrdinal("source_type")),
        DisplayUrlRedacted = reader.GetString(reader.GetOrdinal("display_url_redacted")),
        RequestUrlSecretId = reader.IsDBNull(reader.GetOrdinal("request_url_secret_id")) ? null : reader.GetString(reader.GetOrdinal("request_url_secret_id")),
        RequestContextSecretId = reader.IsDBNull(reader.GetOrdinal("request_context_secret_id")) ? null : reader.GetString(reader.GetOrdinal("request_context_secret_id")),
        ContentType = reader.IsDBNull(reader.GetOrdinal("content_type")) ? null : reader.GetString(reader.GetOrdinal("content_type")),
        ContentLength = reader.IsDBNull(reader.GetOrdinal("content_length")) ? null : reader.GetInt64(reader.GetOrdinal("content_length")),
        RequiresSession = reader.GetInt64(reader.GetOrdinal("requires_session")) != 0,
        ProtectionStatus = reader.GetString(reader.GetOrdinal("protection_status")),
        Score = reader.GetInt32(reader.GetOrdinal("score")),
        ScoreExplanationJson = reader.GetString(reader.GetOrdinal("score_explanation_json")),
        CandidateJsonRedacted = reader.GetString(reader.GetOrdinal("candidate_json_redacted")),
        ObservedAtUtc = reader.GetString(reader.GetOrdinal("observed_at_utc")),
    };

    private static void AddParameters(SqliteCommand command, MediaCandidateRow candidate)
    {
        command.Parameters.AddWithValue("$id", candidate.Id);
        command.Parameters.AddWithValue("$analysis_job_id", candidate.AnalysisJobId);
        command.Parameters.AddWithValue("$source_type", candidate.SourceType);
        command.Parameters.AddWithValue("$display_url_redacted", candidate.DisplayUrlRedacted);
        command.Parameters.AddWithValue("$request_url_secret_id", (object?)candidate.RequestUrlSecretId ?? DBNull.Value);
        command.Parameters.AddWithValue("$request_context_secret_id", (object?)candidate.RequestContextSecretId ?? DBNull.Value);
        command.Parameters.AddWithValue("$content_type", (object?)candidate.ContentType ?? DBNull.Value);
        command.Parameters.AddWithValue("$content_length", (object?)candidate.ContentLength ?? DBNull.Value);
        command.Parameters.AddWithValue("$requires_session", candidate.RequiresSession ? 1 : 0);
        command.Parameters.AddWithValue("$protection_status", candidate.ProtectionStatus);
        command.Parameters.AddWithValue("$score", candidate.Score);
        command.Parameters.AddWithValue("$score_explanation_json", candidate.ScoreExplanationJson);
        command.Parameters.AddWithValue("$candidate_json_redacted", candidate.CandidateJsonRedacted);
        command.Parameters.AddWithValue("$observed_at_utc", candidate.ObservedAtUtc);
    }
}
