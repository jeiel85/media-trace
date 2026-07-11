using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface ILibraryItemRepository : IRepository
{
    public Task<LibraryItemRow?> GetByIdAsync(LibraryItemId id, CancellationToken cancellationToken = default);
    public Task<LibraryItemRow?> GetByDownloadJobIdAsync(DownloadJobId downloadJobId, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<LibraryItemRow>> GetAllAsync(int limit = 100, int offset = 0, string? titleSearch = null, CancellationToken cancellationToken = default);
    public Task InsertAsync(LibraryItemRow item, CancellationToken cancellationToken = default);
    public Task DeleteAsync(LibraryItemId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
