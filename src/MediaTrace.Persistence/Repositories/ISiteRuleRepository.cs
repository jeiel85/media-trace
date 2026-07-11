using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.Persistence.Repositories;

public interface ISiteRuleRepository : IRepository
{
    public Task<SiteRuleRow?> GetByIdAsync(string id, CancellationToken cancellationToken = default);
    public Task<IReadOnlyList<SiteRuleRow>> GetAllAsync(CancellationToken cancellationToken = default);
    public Task<int> CountAsync(CancellationToken cancellationToken = default);
    public Task ReplaceAllAsync(IReadOnlyList<SiteRuleRow> rules, CancellationToken cancellationToken = default);
}
