using MediaTrace.Domain.Ids;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface IDiagnosticPackageRepository : IRepository
{
    public Task<DiagnosticPackageRow?> GetByIdAsync(DiagnosticPackageId id, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<DiagnosticPackageRow>> GetAllAsync(int limit = 100, int offset = 0, CancellationToken cancellationToken = default);

    /// <summary>Packages whose expiresAtUtc is at or before <paramref name="asOfUtc"/> - retention cleanup candidates.</summary>
    public Task<IReadOnlyList<DiagnosticPackageRow>> GetExpiredAsync(DateTimeOffset asOfUtc, CancellationToken cancellationToken = default);

    public Task InsertAsync(DiagnosticPackageRow package, CancellationToken cancellationToken = default);
    public Task DeleteAsync(DiagnosticPackageId id, CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
}
