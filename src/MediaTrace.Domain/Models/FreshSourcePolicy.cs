namespace MediaTrace.Domain.Models;

public sealed record FreshSourcePolicy
{
    public bool ResolveBeforeAttempt { get; init; }
    public int RefreshWhenExpiresWithinSeconds { get; init; }
}
