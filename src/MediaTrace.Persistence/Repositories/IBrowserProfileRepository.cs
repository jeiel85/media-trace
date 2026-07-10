using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IBrowserProfileRepository : IRepository
{
    public Task<BrowserProfileRow?> GetByIdAsync(BrowserProfileId id, CancellationToken cancellationToken = default);
    public Task<BrowserProfileRow?> GetByNameAsync(string name, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<BrowserProfileRow>> GetAllAsync(CancellationToken cancellationToken = default);
    public Task InsertAsync(BrowserProfileRow profile, CancellationToken cancellationToken = default);
    public Task UpdateAsync(BrowserProfileRow profile, CancellationToken cancellationToken = default);
    public Task DeleteAsync(BrowserProfileId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
