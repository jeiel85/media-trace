using System.Security.AccessControl;
using System.Text.Json;
using MediaTrace.Contracts;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Security.Tests;

[TestClass]
public sealed class LeaseManagerTests
{
    private string _root = default!;
    private LeaseManager _manager = default!;

    [TestInitialize]
    public void Setup()
    {
        _root = Path.Combine(Path.GetTempPath(), $"mt_lease_test_{Guid.NewGuid():N}");
        _manager = new LeaseManager(_root);
    }

    [TestCleanup]
    public void Cleanup()
    {
        if (Directory.Exists(_root))
            Directory.Delete(_root, recursive: true);
    }

    [TestMethod]
    public void CreateJobDirectoryLease_CreatesDirectoryUnderLeaseRoot()
    {
        JobDirectoryLease lease = _manager.CreateJobDirectoryLease(TimeSpan.FromMinutes(5));

        Assert.IsTrue(Directory.Exists(lease.Path));
        Assert.AreEqual(_root, Path.GetDirectoryName(lease.Path));
        Assert.AreEqual(lease.Descriptor.LeaseId.ToString(), Path.GetFileName(lease.Path));
        Assert.AreEqual(LeaseAccessMode.WriteJobDirectory, lease.Descriptor.AccessMode);
        Assert.IsTrue(lease.Descriptor.ExpiresAtUtc > DateTimeOffset.UtcNow);
    }

    [TestMethod]
    public void CreateJobDirectoryLease_RestrictsAccessToCurrentUserOnly()
    {
        JobDirectoryLease lease = _manager.CreateJobDirectoryLease(TimeSpan.FromMinutes(5));

        DirectorySecurity security = new DirectoryInfo(lease.Path).GetAccessControl();
        Assert.IsTrue(security.AreAccessRulesProtected, "inherited ACEs must be stripped");
    }

    [TestMethod]
    public void RevokeJobDirectory_DeletesDirectoryAndContents()
    {
        JobDirectoryLease lease = _manager.CreateJobDirectoryLease(TimeSpan.FromMinutes(5));
        File.WriteAllText(Path.Combine(lease.Path, "output.part"), "data");

        LeaseManager.RevokeJobDirectory(lease);

        Assert.IsFalse(Directory.Exists(lease.Path));
    }

    [TestMethod]
    public void CreateUrlLease_WritesJsonFileRedeemableAsUrl()
    {
        WorkerLease lease = _manager.CreateUrlLease(
            "direct-url", "https://cdn.example.com/a.mp4", TimeSpan.FromMinutes(5));

        string path = Path.Combine(_root, $"{lease.LeaseId}.json");
        Assert.IsTrue(File.Exists(path));
        Assert.AreEqual(LeaseAccessMode.ReadOnce, lease.AccessMode);
        Assert.AreEqual("direct-url", lease.Purpose);

        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        Assert.AreEqual("https://cdn.example.com/a.mp4", doc.RootElement.GetProperty("url").GetString());
    }

    [TestMethod]
    public void CreateFormatSelectionLease_WritesFormatKey()
    {
        WorkerLease lease = _manager.CreateFormatSelectionLease("137+140", TimeSpan.FromMinutes(5));

        string path = Path.Combine(_root, $"{lease.LeaseId}.json");
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        Assert.AreEqual("137+140", doc.RootElement.GetProperty("formatKey").GetString());
        Assert.AreEqual("format-selection", lease.Purpose);
    }

    [TestMethod]
    public void CreateHeadersLease_WritesHeaderMap()
    {
        var headers = new Dictionary<string, string> { ["Cookie"] = "session=abc" };
        WorkerLease lease = _manager.CreateHeadersLease("request-headers", headers, TimeSpan.FromMinutes(5));

        string path = Path.Combine(_root, $"{lease.LeaseId}.json");
        using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
        Assert.AreEqual("session=abc", doc.RootElement.GetProperty("headers").GetProperty("Cookie").GetString());
    }

    [TestMethod]
    public void CreateSecretLease_RestrictsFileAccessToCurrentUserOnly()
    {
        WorkerLease lease = _manager.CreateUrlLease("direct-url", "https://cdn.example.com/a.mp4", TimeSpan.FromMinutes(5));
        string path = Path.Combine(_root, $"{lease.LeaseId}.json");

        FileSecurity security = new FileInfo(path).GetAccessControl();
        Assert.IsTrue(security.AreAccessRulesProtected, "inherited ACEs must be stripped");
    }

    [TestMethod]
    public void RevokeSecretLease_DeletesFile()
    {
        WorkerLease lease = _manager.CreateUrlLease("direct-url", "https://cdn.example.com/a.mp4", TimeSpan.FromMinutes(5));
        string path = Path.Combine(_root, $"{lease.LeaseId}.json");
        Assert.IsTrue(File.Exists(path));

        _manager.RevokeSecretLease(lease);

        Assert.IsFalse(File.Exists(path));
    }

    [TestMethod]
    public void LeaseRoot_DefaultsToLocalApplicationDataMediaTraceLeases()
    {
        var manager = new LeaseManager();
        string expected = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "MediaTrace",
            "leases");

        Assert.AreEqual(expected, manager.LeaseRoot);
    }
}
