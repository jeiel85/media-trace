using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IDownloadAttemptRepository : IRepository
{
    public Task<IReadOnlyList<DownloadAttemptRow>> GetByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default);

    /// <summary>Inserts a new attempt row and returns its generated id.</summary>
    public Task<long> InsertAsync(DownloadAttemptRow attempt, CancellationToken cancellationToken = default);

    public Task UpdateAsync(DownloadAttemptRow attempt, CancellationToken cancellationToken = default);
    public Task<int> CountByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default);
}
