using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class LibraryItemRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), ILibraryItemRepository
{
    public async Task<LibraryItemRow?> GetByIdAsync(LibraryItemId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM library_items WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<LibraryItemRow?> GetByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM library_items WHERE download_job_id = $download_job_id";
        command.Parameters.AddWithValue("$download_job_id", downloadJobId.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<LibraryItemRow>> GetAllAsync(int limit = 100, int offset = 0, string? titleSearch = null, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = string.IsNullOrWhiteSpace(titleSearch)
            ? "SELECT * FROM library_items ORDER BY completed_at_utc DESC LIMIT $limit OFFSET $offset"
            : """
              SELECT * FROM library_items
              WHERE title LIKE $title_search ESCAPE '\'
              ORDER BY completed_at_utc DESC LIMIT $limit OFFSET $offset
              """;
        command.Parameters.AddWithValue("$limit", limit);
        command.Parameters.AddWithValue("$offset", offset);
        if (!string.IsNullOrWhiteSpace(titleSearch))
            command.Parameters.AddWithValue("$title_search", $"%{EscapeLike(titleSearch)}%");

        var results = new List<LibraryItemRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(LibraryItemRow item, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO library_items (id, download_job_id, title, source_host, source_page_redacted,
                output_path, file_size, duration_ms, media_summary_json, completed_at_utc, thumbnail_path)
            VALUES ($id, $download_job_id, $title, $source_host, $source_page_redacted,
                $output_path, $file_size, $duration_ms, $media_summary_json, $completed_at_utc, $thumbnail_path)
            """;
        AddParameters(command, item);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(LibraryItemId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM library_items WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM library_items";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static string EscapeLike(string value) =>
        value.Replace("\\", "\\\\", StringComparison.Ordinal)
             .Replace("%", "\\%", StringComparison.Ordinal)
             .Replace("_", "\\_", StringComparison.Ordinal);

    private static LibraryItemRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        DownloadJobId = reader.GetString(reader.GetOrdinal("download_job_id")),
        Title = reader.GetString(reader.GetOrdinal("title")),
        SourceHost = reader.GetString(reader.GetOrdinal("source_host")),
        SourcePageRedacted = reader.GetString(reader.GetOrdinal("source_page_redacted")),
        OutputPath = reader.GetString(reader.GetOrdinal("output_path")),
        FileSize = reader.GetInt64(reader.GetOrdinal("file_size")),
        DurationMs = reader.IsDBNull(reader.GetOrdinal("duration_ms")) ? null : reader.GetInt64(reader.GetOrdinal("duration_ms")),
        MediaSummaryJson = reader.GetString(reader.GetOrdinal("media_summary_json")),
        CompletedAtUtc = reader.GetString(reader.GetOrdinal("completed_at_utc")),
        ThumbnailPath = reader.IsDBNull(reader.GetOrdinal("thumbnail_path")) ? null : reader.GetString(reader.GetOrdinal("thumbnail_path")),
    };

    private static void AddParameters(SqliteCommand command, LibraryItemRow item)
    {
        command.Parameters.AddWithValue("$id", item.Id);
        command.Parameters.AddWithValue("$download_job_id", item.DownloadJobId);
        command.Parameters.AddWithValue("$title", item.Title);
        command.Parameters.AddWithValue("$source_host", item.SourceHost);
        command.Parameters.AddWithValue("$source_page_redacted", item.SourcePageRedacted);
        command.Parameters.AddWithValue("$output_path", item.OutputPath);
        command.Parameters.AddWithValue("$file_size", item.FileSize);
        command.Parameters.AddWithValue("$duration_ms", (object?)item.DurationMs ?? DBNull.Value);
        command.Parameters.AddWithValue("$media_summary_json", item.MediaSummaryJson);
        command.Parameters.AddWithValue("$completed_at_utc", item.CompletedAtUtc);
        command.Parameters.AddWithValue("$thumbnail_path", (object?)item.ThumbnailPath ?? DBNull.Value);
    }
}
