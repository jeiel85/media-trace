using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class BrowserProfileRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), IBrowserProfileRepository
{
    public async Task<BrowserProfileRow?> GetByIdAsync(BrowserProfileId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM browser_profiles WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<BrowserProfileRow?> GetByNameAsync(string name, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM browser_profiles WHERE name = $name";
        command.Parameters.AddWithValue("$name", name);

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<BrowserProfileRow>> GetAllAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM browser_profiles ORDER BY created_at_utc DESC";

        var results = new List<BrowserProfileRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task InsertAsync(BrowserProfileRow profile, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            INSERT INTO browser_profiles (id, name, relative_path, created_at_utc, last_used_at_utc)
            VALUES ($id, $name, $relative_path, $created_at_utc, $last_used_at_utc)
            """;
        AddParameters(command, profile);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task UpdateAsync(BrowserProfileRow profile, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = """
            UPDATE browser_profiles SET
                name = $name, relative_path = $relative_path,
                created_at_utc = $created_at_utc, last_used_at_utc = $last_used_at_utc
            WHERE id = $id
            """;
        AddParameters(command, profile);
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task DeleteAsync(BrowserProfileId id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "DELETE FROM browser_profiles WHERE id = $id";
        command.Parameters.AddWithValue("$id", id.ToString());
        await command.ExecuteNonQueryAsync(cancellationToken);
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM browser_profiles";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    private static BrowserProfileRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        Name = reader.GetString(reader.GetOrdinal("name")),
        RelativePath = reader.GetString(reader.GetOrdinal("relative_path")),
        CreatedAtUtc = reader.GetString(reader.GetOrdinal("created_at_utc")),
        LastUsedAtUtc = reader.IsDBNull(reader.GetOrdinal("last_used_at_utc")) ? null : reader.GetString(reader.GetOrdinal("last_used_at_utc"))
    };

    private static void AddParameters(SqliteCommand command, BrowserProfileRow profile)
    {
        command.Parameters.AddWithValue("$id", profile.Id);
        command.Parameters.AddWithValue("$name", profile.Name);
        command.Parameters.AddWithValue("$relative_path", profile.RelativePath);
        command.Parameters.AddWithValue("$created_at_utc", profile.CreatedAtUtc);
        command.Parameters.AddWithValue("$last_used_at_utc", (object?)profile.LastUsedAtUtc ?? DBNull.Value);
    }
}
