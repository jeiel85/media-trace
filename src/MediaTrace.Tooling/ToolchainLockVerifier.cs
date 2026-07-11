using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using MediaTrace.Contracts;

namespace MediaTrace.Tooling;

/// <summary>
/// Verifies a staged release layout against a locked <see cref="ToolchainLockV2"/> manifest
/// (ADR-0009): every required tool must exist at its declared path with a matching hash before
/// it is trusted. Fails closed - any missing file, hash mismatch, placeholder value, or path
/// that escapes the install root is reported as a failure, never silently skipped.
/// </summary>
public static class ToolchainLockVerifier
{
    private static readonly string[] RequiredToolIds = ["python-worker", "ffmpeg", "ffprobe", "chromium", "uv"];
    private static readonly JsonSerializerOptions SerializerOptions = new(JsonSerializerDefaults.Web);

    /// <summary>
    /// Loads <paramref name="lockFilePath"/> and checks every declared tool against the staged
    /// files under <paramref name="installRoot"/>. Never throws for an untrusted/tampered lock
    /// file or staged layout - every failure mode is reported in the returned result instead.
    /// </summary>
    public static async Task<ToolchainVerificationResult> VerifyAsync(
        string lockFilePath, string installRoot, CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(lockFilePath);
        ArgumentException.ThrowIfNullOrWhiteSpace(installRoot);

        if (!File.Exists(lockFilePath))
            return ToolchainVerificationResult.Failed($"toolchain lock file not found: {lockFilePath}");

        ToolchainLockV2 lockFile;
        try
        {
            await using var stream = File.OpenRead(lockFilePath);
            lockFile = await JsonSerializer.DeserializeAsync<ToolchainLockV2>(stream, SerializerOptions, cancellationToken)
                ?? throw new InvalidDataException("toolchain lock file deserialized to null");
        }
        catch (Exception exc) when (exc is JsonException or InvalidDataException)
        {
            return ToolchainVerificationResult.Failed($"toolchain lock file is not valid JSON: {exc.Message}");
        }

        if (lockFile.SchemaVersion != 2)
            return ToolchainVerificationResult.Failed($"unsupported toolchain lock schemaVersion {lockFile.SchemaVersion}");
        if (lockFile.Mode != "locked")
            return ToolchainVerificationResult.Failed($"toolchain lock mode is \"{lockFile.Mode}\", not \"locked\"");

        string installRootFull = Path.GetFullPath(installRoot);
        var declaredIds = lockFile.Tools.Select(t => t.Id).ToHashSet();
        var missingIds = RequiredToolIds.Where(id => !declaredIds.Contains(id)).ToArray();

        var results = new List<ToolchainToolVerification>();
        foreach (var tool in lockFile.Tools)
            results.Add(VerifyTool(tool, installRootFull));

        foreach (var missingId in missingIds)
            results.Add(new ToolchainToolVerification(missingId, false, "required tool id missing from lock file"));

        bool passed = missingIds.Length == 0 && results.All(r => r.Passed);
        return new ToolchainVerificationResult(passed, results);
    }

    private static ToolchainToolVerification VerifyTool(ToolchainLockEntry tool, string installRootFull)
    {
        if (string.IsNullOrWhiteSpace(tool.Version) || tool.Version is "REPLACE" or "UNPINNED" or "0.0.0")
            return Fail(tool.Id, $"placeholder version \"{tool.Version}\"");

        if (tool.Integrity.Algorithm != "SHA-256")
            return Fail(tool.Id, $"unsupported integrity algorithm \"{tool.Integrity.Algorithm}\"");

        if (string.IsNullOrWhiteSpace(tool.Integrity.Sha256) || tool.Integrity.Sha256.All(c => c == '0'))
            return Fail(tool.Id, "placeholder integrity hash");

        string resolvedPath;
        try
        {
            resolvedPath = ResolveWithinRoot(installRootFull, tool.ExecutableRelativePath);
        }
        catch (InvalidOperationException exc)
        {
            return Fail(tool.Id, exc.Message);
        }

        try
        {
            string actualHash = tool.Integrity.Scope switch
            {
                "file" => HashFile(resolvedPath),
                "directory-manifest" => HashDirectoryManifest(Path.GetDirectoryName(resolvedPath)
                    ?? throw new InvalidOperationException("executable path has no parent directory")),
                _ => throw new InvalidOperationException($"unsupported integrity scope \"{tool.Integrity.Scope}\"")
            };

            if (!string.Equals(actualHash, tool.Integrity.Sha256, StringComparison.OrdinalIgnoreCase))
                return Fail(tool.Id, "hash mismatch - staged tool does not match the locked manifest");
        }
        catch (Exception exc) when (exc is IOException or UnauthorizedAccessException)
        {
            return Fail(tool.Id, $"failed to read staged tool: {exc.Message}");
        }

        return new ToolchainToolVerification(tool.Id, true, null);
    }

    private static ToolchainToolVerification Fail(string id, string reason) => new(id, false, reason);

    /// <summary>
    /// Resolves <paramref name="relativePath"/> under <paramref name="root"/> and rejects any
    /// result that escapes the root after normalization - the schema already forbids literal
    /// ".." segments, but this re-checks independently so a lock file that bypassed schema
    /// validation can never make the app trust a path outside its own install directory.
    /// </summary>
    private static string ResolveWithinRoot(string root, string relativePath)
    {
        string combined = Path.GetFullPath(Path.Combine(root, relativePath));
        string rootWithSeparator = root.EndsWith(Path.DirectorySeparatorChar) ? root : root + Path.DirectorySeparatorChar;
        if (!combined.StartsWith(rootWithSeparator, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("executableRelativePath resolves outside the install root");
        return combined;
    }

    private static string HashFile(string path)
    {
        if (!File.Exists(path))
            throw new FileNotFoundException("declared executable was not found", path);
        using var stream = File.OpenRead(path);
        return Convert.ToHexStringLower(SHA256.HashData(stream));
    }

    /// <summary>
    /// Canonical "directory-manifest" hash: SHA-256 over a sorted "{relativePath}\n{sha256}\n"
    /// manifest of every file under <paramref name="root"/>. Must stay byte-identical with the
    /// PowerShell reimplementation in scripts/generate-toolchain-lock.ps1's
    /// Get-DirectoryManifestHash - both sort entries ordinally by forward-slash relative path.
    /// </summary>
    private static string HashDirectoryManifest(string root)
    {
        if (!Directory.Exists(root))
            throw new DirectoryNotFoundException($"declared tool directory was not found: {root}");

        var entries = new List<(string Relative, string Sha256)>();
        foreach (string filePath in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
        {
            string relative = Path.GetRelativePath(root, filePath).Replace('\\', '/');
            entries.Add((relative, HashFile(filePath)));
        }
        entries.Sort((a, b) => string.CompareOrdinal(a.Relative, b.Relative));

        var canonical = new StringBuilder();
        foreach (var (relative, sha256) in entries)
            canonical.Append(relative).Append('\n').Append(sha256).Append('\n');

        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(canonical.ToString())));
    }
}

/// <summary>Outcome of verifying a staged release layout against a <see cref="ToolchainLockV2"/> manifest.</summary>
/// <param name="Passed">True only if every declared tool (and every required tool id) passed.</param>
/// <param name="Tools">Per-tool verification outcomes, including synthetic entries for required ids missing from the lock file.</param>
public sealed record ToolchainVerificationResult(bool Passed, IReadOnlyList<ToolchainToolVerification> Tools)
{
    /// <summary>Builds a whole-verification failure (e.g. the lock file itself is missing or unreadable) not attributable to one tool.</summary>
    public static ToolchainVerificationResult Failed(string reason) =>
        new(false, [new ToolchainToolVerification("*", false, reason)]);
}

/// <summary>Verification outcome for a single locked tool entry.</summary>
/// <param name="Id">The tool's <c>id</c> from the lock file (or a required id that was missing entirely).</param>
/// <param name="Passed">True if the staged file/directory matched the locked hash.</param>
/// <param name="FailureReason">Human-readable, secret-free failure reason; null when <paramref name="Passed"/> is true.</param>
public sealed record ToolchainToolVerification(string Id, bool Passed, string? FailureReason);
