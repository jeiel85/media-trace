namespace MediaTrace.Domain.ValueObjects;

public readonly record struct CanonicalHost
{
    public string Host { get; }
    public string? Path { get; }

    public CanonicalHost(string host, string? path = null)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(host);

        if (Uri.CheckHostName(host) == UriHostNameType.Unknown)
            throw new ArgumentException($"'{host}' is not a valid host name.", nameof(host));

        if (path is not null && !Uri.IsWellFormedUriString(path, UriKind.Relative))
            throw new ArgumentException($"'{path}' is not a well-formed relative URI path.", nameof(path));

        Host = host.ToLowerInvariant();
        Path = path?.TrimEnd('/');
    }

    public override string ToString() => Path is not null ? $"{Host}{Path}" : Host;
}
