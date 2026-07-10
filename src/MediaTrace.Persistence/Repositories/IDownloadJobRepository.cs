using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IDownloadJobRepository : IRepository
{
    public Task<DownloadJobRow?> GetByIdAsync(DownloadJobId id, CancellationToken cancellationToken = default);
    public Task<DownloadJobRow?> GetByCorrelationIdAsync(string correlationId, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<DownloadJobRow>> GetByStateAsync(string state, int limit = 100, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<DownloadJobRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default);
    public Task InsertAsync(DownloadJobRow job, CancellationToken cancellationToken = default);
    public Task UpdateAsync(DownloadJobRow job, CancellationToken cancellationToken = default);
    public Task DeleteAsync(DownloadJobId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
