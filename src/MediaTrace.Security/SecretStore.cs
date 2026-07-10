using System.Collections.Concurrent;
using System.Security.Cryptography;

namespace MediaTrace.Security;

public sealed class SecretStore
{
    private readonly ConcurrentDictionary<string, SecretLease> _leases = new();

    public string StoreSecret(byte[] secret, TimeSpan lifetime)
    {
        ArgumentNullException.ThrowIfNull(secret);
        if (lifetime <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(lifetime), "Lifetime must be positive.");

        string leaseId = Guid.NewGuid().ToString("N");
        var lease = new SecretLease
        {
            Secret = (byte[])secret.Clone(),
            ExpiresAtUtc = DateTime.UtcNow + lifetime,
        };

        _leases[leaseId] = lease;
        return leaseId;
    }

    public byte[]? RetrieveSecret(string leaseId)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(leaseId);

        if (!_leases.TryGetValue(leaseId, out var lease))
            return null;

        if (DateTime.UtcNow >= lease.ExpiresAtUtc)
        {
            _leases.TryRemove(leaseId, out _);
            ClearBytes(lease.Secret);
            return null;
        }

        return (byte[])lease.Secret.Clone();
    }

    public void RevokeLease(string leaseId)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(leaseId);

        if (_leases.TryRemove(leaseId, out var lease))
            ClearBytes(lease.Secret);
    }

    private static void ClearBytes(byte[] buffer)
    {
        CryptographicOperations.ZeroMemory(buffer);
    }

    private sealed class SecretLease
    {
        public required byte[] Secret { get; init; }
        public required DateTime ExpiresAtUtc { get; init; }
    }
}
