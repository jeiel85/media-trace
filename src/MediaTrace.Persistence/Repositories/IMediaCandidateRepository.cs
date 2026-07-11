using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IMediaCandidateRepository : IRepository
{
    public Task<MediaCandidateRow?> GetByIdAsync(CandidateId id, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<MediaCandidateRow>> GetByAnalysisJobIdAsync(AnalysisJobId analysisJobId, CancellationToken cancellationToken = default);
    public Task InsertAsync(MediaCandidateRow candidate, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
