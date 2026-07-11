using System.Runtime.Versioning;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text.Json;
using System.Text.Json.Serialization;
using MediaTrace.Contracts;

namespace MediaTrace.Security;

/// <summary>
/// Materializes the ACL-restricted, purpose-bound file leases that carry a download
/// job's directory and secret material (source URL, format selection, request
/// headers) to the Python worker. <c>WorkerExecutionRequestV1</c> itself carries only
/// opaque lease descriptors - no path, URL or header ever appears in that envelope
/// (see contracts/worker-execution-v1.schema.json) - so this is the one place that
/// actually writes sensitive content to disk for the worker to read.
///
/// The worker resolves a lease id back to a path by joining it onto this exact same
/// <see cref="LeaseRoot"/> convention (see python/src/mediatrace_worker/core/leases.py)
/// rather than being told the path over IPC. The two sides reach the same
/// %LOCALAPPDATA%\MediaTrace\leases root through different mechanisms - this host uses the
/// known-folder API (Environment.GetFolderPath(SpecialFolder.LocalApplicationData)) while
/// the worker reads the LOCALAPPDATA environment variable - so WorkerSupervisor.BuildStartInfo
/// pins the worker's LOCALAPPDATA to this host's resolved value, making them agree
/// byte-for-byte even when the ambient env var and the known-folder API would otherwise
/// diverge (not platformdirs' app-author nesting, which only the Python side uses elsewhere
/// and is not guaranteed to match a parallel .NET implementation - see GOAL 8's
/// WorkerSupervisor.LocateWorker bug for why independently-duplicated path logic across
/// languages is treated as a real risk here).
/// </summary>
[SupportedOSPlatform("windows")]
public sealed class LeaseManager
{
    public LeaseManager(string? leaseRoot = null)
    {
        LeaseRoot = leaseRoot ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "MediaTrace",
            "leases");
    }

    public string LeaseRoot { get; }

    public JobDirectoryLease CreateJobDirectoryLease(TimeSpan lifetime, string purpose = "job-output")
    {
        Directory.CreateDirectory(LeaseRoot);
        Guid leaseId = Guid.NewGuid();
        string path = Path.Combine(LeaseRoot, leaseId.ToString());
        DirectoryInfo directory = Directory.CreateDirectory(path);
        RestrictDirectoryToCurrentUser(directory);

        return new JobDirectoryLease
        {
            Path = path,
            Descriptor = new WorkerLease
            {
                LeaseId = leaseId,
                Purpose = purpose,
                ExpiresAtUtc = DateTimeOffset.UtcNow + lifetime,
                AccessMode = LeaseAccessMode.WriteJobDirectory,
                ExpectedContentType = "application/vnd.mediatrace.directory-lease",
            },
        };
    }

    /// <summary>A ReadOnce lease carrying a resolvable URL (direct media URL or original page URL).</summary>
    public WorkerLease CreateUrlLease(string purpose, string url, TimeSpan lifetime) =>
        CreateSecretLease(purpose, lifetime, new SecretLeaseContent { Url = url });

    /// <summary>A ReadOnce lease telling the worker which yt-dlp/Streamlink format selector to use.</summary>
    public WorkerLease CreateFormatSelectionLease(string formatKey, TimeSpan lifetime) =>
        CreateSecretLease("format-selection", lifetime, new SecretLeaseContent { FormatKey = formatKey });

    /// <summary>A ReadOnce lease carrying resolved request headers (cookies, authorization, etc.).</summary>
    public WorkerLease CreateHeadersLease(
        string purpose, IReadOnlyDictionary<string, string> headers, TimeSpan lifetime) =>
        CreateSecretLease(purpose, lifetime, new SecretLeaseContent { Headers = headers });

    /// <summary>Deletes a job directory and everything the worker wrote into it (best-effort).</summary>
    public static void RevokeJobDirectory(JobDirectoryLease lease)
    {
        try
        {
            Directory.Delete(lease.Path, recursive: true);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    /// <summary>
    /// Deletes a secret lease file the worker never redeemed (e.g. the operation was
    /// cancelled before <c>download.start</c> was ever sent) - a lease the worker did
    /// redeem is already gone by the time this would run, since redemption deletes it.
    /// </summary>
    public void RevokeSecretLease(WorkerLease lease)
    {
        string path = Path.Combine(LeaseRoot, $"{lease.LeaseId}.json");
        try
        {
            File.Delete(path);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private WorkerLease CreateSecretLease(string purpose, TimeSpan lifetime, SecretLeaseContent content)
    {
        Directory.CreateDirectory(LeaseRoot);
        Guid leaseId = Guid.NewGuid();
        string path = Path.Combine(LeaseRoot, $"{leaseId}.json");
        File.WriteAllText(path, JsonSerializer.Serialize(content));
        RestrictFileToCurrentUser(path);

        return new WorkerLease
        {
            LeaseId = leaseId,
            Purpose = purpose,
            ExpiresAtUtc = DateTimeOffset.UtcNow + lifetime,
            AccessMode = LeaseAccessMode.ReadOnce,
            ExpectedContentType = "application/json",
        };
    }

    private static void RestrictDirectoryToCurrentUser(DirectoryInfo directory)
    {
        DirectorySecurity security = directory.GetAccessControl();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        SecurityIdentifier currentUser = CurrentUserSid();
        security.AddAccessRule(new FileSystemAccessRule(
            currentUser,
            FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
            PropagationFlags.None,
            AccessControlType.Allow));
        directory.SetAccessControl(security);
    }

    private static void RestrictFileToCurrentUser(string path)
    {
        var file = new FileInfo(path);
        FileSecurity security = file.GetAccessControl();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        SecurityIdentifier currentUser = CurrentUserSid();
        security.AddAccessRule(new FileSystemAccessRule(
            currentUser,
            FileSystemRights.FullControl,
            AccessControlType.Allow));
        file.SetAccessControl(security);
    }

    private static SecurityIdentifier CurrentUserSid() =>
        WindowsIdentity.GetCurrent().User
        ?? throw new InvalidOperationException("Could not resolve the current Windows user's SID.");
}

public sealed record JobDirectoryLease
{
    public required string Path { get; init; }
    public required WorkerLease Descriptor { get; init; }
}

/// <summary>
/// The redeemed content of a ReadOnce secret lease file - mirrors Python's
/// SecretLeaseContent (mediatrace_worker/core/leases.py) field-for-field; property
/// names are serialized verbatim (no camelCase policy applied) since they already
/// match the wire shape both sides agree on.
/// </summary>
internal sealed record SecretLeaseContent
{
    [JsonPropertyName("url")]
    public string? Url { get; init; }

    [JsonPropertyName("formatKey")]
    public string? FormatKey { get; init; }

    [JsonPropertyName("headers")]
    public IReadOnlyDictionary<string, string> Headers { get; init; } = new Dictionary<string, string>();
}
