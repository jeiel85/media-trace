using MediaTrace.Persistence.PersistenceModels;
using Microsoft.Data.Sqlite;

namespace MediaTrace.Persistence.Repositories;

public sealed class SiteRuleRepository(SqliteConnectionFactory connectionFactory)
    : RepositoryBase(connectionFactory), ISiteRuleRepository
{
    public async Task<SiteRuleRow?> GetByIdAsync(string id, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM site_rules WHERE id = $id";
        command.Parameters.AddWithValue("$id", id);

        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        return await reader.ReadAsync(cancellationToken) ? MapToRow(reader) : null;
    }

    public async Task<IReadOnlyList<SiteRuleRow>> GetAllAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT * FROM site_rules ORDER BY priority DESC, id ASC";

        var results = new List<SiteRuleRow>();
        await using var reader = await command.ExecuteReaderAsync(cancellationToken);
        while (await reader.ReadAsync(cancellationToken))
        {
            results.Add(MapToRow(reader));
        }
        return results;
    }

    public async Task<int> CountAsync(CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var command = connection.CreateCommand();
        command.CommandText = "SELECT COUNT(*) FROM site_rules";
        return Convert.ToInt32(await command.ExecuteScalarAsync(cancellationToken), System.Globalization.CultureInfo.InvariantCulture);
    }

    public async Task ReplaceAllAsync(IReadOnlyList<SiteRuleRow> rules, CancellationToken cancellationToken = default)
    {
        await using var connection = await ConnectionFactory.CreateAsync(cancellationToken);
        await using var transaction = (SqliteTransaction)await connection.BeginTransactionAsync(cancellationToken);

        try
        {
            await using (var deleteCommand = connection.CreateCommand())
            {
                deleteCommand.Transaction = transaction;
                deleteCommand.CommandText = "DELETE FROM site_rules";
                await deleteCommand.ExecuteNonQueryAsync(cancellationToken);
            }

            foreach (var rule in rules)
            {
                await using var insertCommand = connection.CreateCommand();
                insertCommand.Transaction = transaction;
                insertCommand.CommandText = """
                    INSERT INTO site_rules (id, version, source_path, enabled, priority, rule_json, validation_error, loaded_at_utc)
                    VALUES ($id, $version, $source_path, $enabled, $priority, $rule_json, $validation_error, $loaded_at_utc)
                    """;
                AddParameters(insertCommand, rule);
                await insertCommand.ExecuteNonQueryAsync(cancellationToken);
            }

            await transaction.CommitAsync(cancellationToken);
        }
        catch
        {
            await transaction.RollbackAsync(cancellationToken);
            throw;
        }
    }

    private static SiteRuleRow MapToRow(SqliteDataReader reader) => new()
    {
        Id = reader.GetString(reader.GetOrdinal("id")),
        Version = reader.GetString(reader.GetOrdinal("version")),
        SourcePath = reader.GetString(reader.GetOrdinal("source_path")),
        Enabled = reader.GetInt64(reader.GetOrdinal("enabled")) != 0,
        Priority = reader.GetInt32(reader.GetOrdinal("priority")),
        RuleJson = reader.GetString(reader.GetOrdinal("rule_json")),
        ValidationError = reader.IsDBNull(reader.GetOrdinal("validation_error")) ? null : reader.GetString(reader.GetOrdinal("validation_error")),
        LoadedAtUtc = reader.GetString(reader.GetOrdinal("loaded_at_utc")),
    };

    private static void AddParameters(SqliteCommand command, SiteRuleRow rule)
    {
        command.Parameters.AddWithValue("$id", rule.Id);
        command.Parameters.AddWithValue("$version", rule.Version);
        command.Parameters.AddWithValue("$source_path", rule.SourcePath);
        command.Parameters.AddWithValue("$enabled", rule.Enabled ? 1 : 0);
        command.Parameters.AddWithValue("$priority", rule.Priority);
        command.Parameters.AddWithValue("$rule_json", rule.RuleJson);
        command.Parameters.AddWithValue("$validation_error", (object?)rule.ValidationError ?? DBNull.Value);
        command.Parameters.AddWithValue("$loaded_at_utc", rule.LoadedAtUtc);
    }
}
