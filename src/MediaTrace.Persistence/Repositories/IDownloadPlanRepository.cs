using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IDownloadPlanRepository : IRepository
{
    public Task<DownloadPlanRow?> GetByIdAsync(DownloadPlanId id, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<DownloadPlanRow>> GetByAnalysisJobIdAsync(AnalysisJobId analysisJobId, CancellationToken cancellationToken = default);
    public Task InsertAsync(DownloadPlanRow plan, CancellationToken cancellationToken = default);
    public Task DeleteAsync(DownloadPlanId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
