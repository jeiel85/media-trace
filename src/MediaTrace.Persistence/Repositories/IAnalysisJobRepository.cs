using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IAnalysisJobRepository : IRepository
{
    public Task<AnalysisJobRow?> GetByIdAsync(AnalysisJobId id, CancellationToken cancellationToken = default);
    public Task<AnalysisJobRow?> GetByCorrelationIdAsync(string correlationId, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<AnalysisJobRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default);
    public Task InsertAsync(AnalysisJobRow job, CancellationToken cancellationToken = default);
    public Task UpdateAsync(AnalysisJobRow job, CancellationToken cancellationToken = default);
    public Task DeleteAsync(AnalysisJobId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
