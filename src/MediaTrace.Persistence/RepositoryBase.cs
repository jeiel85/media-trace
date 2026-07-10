using MediaTrace.Persistence.Repositories;

namespace MediaTrace.Persistence;

public abstract class RepositoryBase(SqliteConnectionFactory connectionFactory) : IRepository
{
    protected SqliteConnectionFactory ConnectionFactory { get; } = connectionFactory;
}
