using System.Text.RegularExpressions;

namespace MediaTrace.Downloads.Diagnostics;

/// <summary>Result of scanning staged diagnostic content for potential unredacted secrets.</summary>
/// <param name="MatchCount">Total number of sensitive JSON key/value or URL query-key matches found.</param>
/// <param name="SafeDescriptions">Value-free descriptions of each match location (never the matched value itself).</param>
public sealed record CanaryScanResult(int MatchCount, IReadOnlyList<string> SafeDescriptions);

/// <summary>
/// Defense-in-depth scan of staged diagnostic export content for anything that looks like an
/// unredacted secret (09-storage-security-privacy.md section 6's mandatory sensitive-name
/// list). Since this codebase's <c>*_redacted</c> DB columns are already built from DTOs that
/// never carry raw secrets (ADR 0007), a clean scan is the expected outcome; this scanner exists
/// to fail closed on the day that assumption breaks rather than silently exporting a secret.
/// </summary>
public static class RedactionCanaryScanner
{
    /// <summary>Version tag recorded on every export's <c>RedactionInfo.ScannerVersion</c>.</summary>
    public const string ScannerVersion = "1";

    private static readonly string[] SensitiveNames =
    [
        "authorization", "proxy-authorization", "cookie", "set-cookie",
        "token", "access_token", "refresh_token", "id_token",
        "sig", "signature", "policy", "key", "api_key", "apikey",
        "expires", "key-pair-id", "x-amz-signature", "x-amz-credential",
        "x-goog-signature", "x-goog-credential",
    ];

    private static readonly HashSet<string> NormalizedSensitiveNames =
        new(SensitiveNames.Select(Normalize), StringComparer.Ordinal);

    // The trailing quote is a lookahead (not consumed) rather than a literal match so that a
    // key immediately following an unescaped nested JSON string (see Unescape below) can reuse
    // that same quote character as its own opening quote instead of it being swallowed by the
    // previous match.
    private static readonly Regex JsonPairPattern = new(
        """
        "(?<key>[A-Za-z0-9_\-]+)"\s*:\s*"(?<value>(?:[^"\\]|\\.)*)(?=")
        """,
        RegexOptions.Compiled);

    private static readonly Regex UrlPattern = new(
        """
        https?://[^\s"'<>#]+
        """,
        RegexOptions.Compiled);

    // A JWT-shaped URL path segment (header.payload.signature, dot-separated base64url)
    // is exactly as sensitive as a query-string secret, but lives in the path, not the
    // query - the corresponding fix in python/security/redaction.py's _OPAQUE_PATH_RE was
    // missing '.' from its character class for the same reason, found via an adversarial
    // audit of this exact scanner (GOAL 10). Each segment must be non-trivial length to
    // avoid matching short dotted strings like version numbers or file extensions.
    private static readonly Regex JwtLikePathSegmentPattern = new(
        """
        ^[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}$
        """,
        RegexOptions.Compiled);

    /// <summary>
    /// Scans each staged file's text content for sensitive JSON key/value pairs and sensitive
    /// URL query parameters. Never returns or logs the matched value - only safe, value-free
    /// location descriptions.
    /// </summary>
    public static CanaryScanResult Scan(IReadOnlyList<(string RelativePath, string Content)> stagedFiles)
    {
        var descriptions = new List<string>();
        foreach ((string relativePath, string content) in stagedFiles)
        {
            // A row's *_redacted column often already holds pre-serialized JSON text; when the
            // row itself is serialized again for export, that text is escaped one more level.
            // System.Text.Json's default encoder escapes an embedded quote (and ampersand) as a
            // unicode escape, not a simple backslash-quote, unless UnsafeRelaxedJsonEscaping is
            // opted into, which nothing in this codebase does - so all these forms are unescaped
            // once, so a secret nested one level deep is still visible to the pattern scan below
            // (a heuristic pass, not a full JSON re-parse).
            string unescaped = content
                .Replace("\\u0022", "\"", StringComparison.OrdinalIgnoreCase)
                .Replace("\\\"", "\"", StringComparison.Ordinal)
                .Replace("\\u0026", "&", StringComparison.OrdinalIgnoreCase);

            ScanJsonPairs(relativePath, unescaped, descriptions);
            ScanUrlQueryParameters(relativePath, unescaped, descriptions);
            ScanUrlPathSegments(relativePath, unescaped, descriptions);
        }
        return new CanaryScanResult(descriptions.Count, descriptions);
    }

    private static void ScanJsonPairs(string relativePath, string content, List<string> descriptions)
    {
        foreach (Match match in JsonPairPattern.Matches(content))
        {
            string key = match.Groups["key"].Value;
            string value = match.Groups["value"].Value;
            if (value.Length == 0)
                continue;
            if (NormalizedSensitiveNames.Contains(Normalize(key)))
                descriptions.Add($"{relativePath}: json key '{key}'");
        }
    }

    private static void ScanUrlQueryParameters(string relativePath, string content, List<string> descriptions)
    {
        foreach (Match urlMatch in UrlPattern.Matches(content))
        {
            string token = urlMatch.Value;
            int queryStart = token.IndexOf('?');
            if (queryStart < 0)
                continue;

            string query = token[(queryStart + 1)..];
            foreach (string pair in query.Split('&'))
            {
                int eq = pair.IndexOf('=');
                if (eq <= 0)
                    continue;
                string key = pair[..eq];
                string value = pair[(eq + 1)..];
                if (value.Length == 0)
                    continue;
                if (NormalizedSensitiveNames.Contains(Normalize(key)))
                    descriptions.Add($"{relativePath}: query key '{key}'");
            }
        }
    }

    private static void ScanUrlPathSegments(string relativePath, string content, List<string> descriptions)
    {
        foreach (Match urlMatch in UrlPattern.Matches(content))
        {
            string token = urlMatch.Value;
            int schemeEnd = token.IndexOf("://", StringComparison.Ordinal);
            if (schemeEnd < 0)
                continue;
            int pathStart = token.IndexOf('/', schemeEnd + 3);
            if (pathStart < 0)
                continue;

            string pathAndQuery = token[pathStart..];
            int queryStart = pathAndQuery.IndexOf('?');
            string path = queryStart < 0 ? pathAndQuery : pathAndQuery[..queryStart];

            foreach (string segment in path.Split('/'))
            {
                if (segment.Length == 0)
                    continue;
                if (JwtLikePathSegmentPattern.IsMatch(segment))
                    descriptions.Add($"{relativePath}: JWT-shaped URL path segment");
            }
        }
    }

    private static string Normalize(string name) =>
        name.Replace("-", "").Replace("_", "").ToLowerInvariant();
}
