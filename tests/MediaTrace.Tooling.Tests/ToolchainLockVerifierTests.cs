using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Tooling.Tests;

[TestClass]
public sealed class ToolchainLockVerifierTests
{
    private string _root = default!;

    [TestInitialize]
    public void SetUp() => _root = Directory.CreateDirectory(
        Path.Combine(Path.GetTempPath(), "mt-toolchain-lock-tests-" + Guid.NewGuid())).FullName;

    [TestCleanup]
    public void TearDown()
    {
        if (Directory.Exists(_root))
            Directory.Delete(_root, recursive: true);
    }

    private static string HashFile(string path) => Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path)));

    private static string HashDirectoryManifest(string root)
    {
        var entries = Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories)
            .Select(path => (Relative: Path.GetRelativePath(root, path).Replace('\\', '/'), Sha256: HashFile(path)))
            .OrderBy(entry => entry.Relative, StringComparer.Ordinal)
            .ToList();
        var canonical = new StringBuilder();
        foreach (var entry in entries)
            canonical.Append(entry.Relative).Append('\n').Append(entry.Sha256).Append('\n');
        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(canonical.ToString())));
    }

    /// <summary>Stages one file per tool and one small multi-file directory for chromium/python-worker
    /// (directory-manifest scope), writes a matching lock file, and returns the install root.</summary>
    private (string InstallRoot, string LockPath) StageValidLayout()
    {
        string installRoot = Directory.CreateDirectory(Path.Combine(_root, "install")).FullName;

        string workerDir = Directory.CreateDirectory(Path.Combine(installRoot, "worker")).FullName;
        File.WriteAllText(Path.Combine(workerDir, "MediaTrace.Worker.exe"), "worker-exe");
        Directory.CreateDirectory(Path.Combine(workerDir, "_internal"));
        File.WriteAllText(Path.Combine(workerDir, "_internal", "lib.pyd"), "internal-lib");

        string ffmpegDir = Directory.CreateDirectory(Path.Combine(installRoot, "tools", "ffmpeg", "bin")).FullName;
        File.WriteAllText(Path.Combine(ffmpegDir, "ffmpeg.exe"), "ffmpeg-binary");
        File.WriteAllText(Path.Combine(ffmpegDir, "ffprobe.exe"), "ffprobe-binary");

        string chromiumDir = Directory.CreateDirectory(Path.Combine(installRoot, "browsers", "chromium", "chrome-win64")).FullName;
        File.WriteAllText(Path.Combine(chromiumDir, "chrome.exe"), "chrome-binary");
        File.WriteAllText(Path.Combine(chromiumDir, "chrome.dll"), "chrome-dll");

        string uvDir = Directory.CreateDirectory(Path.Combine(installRoot, "tools", "uv")).FullName;
        File.WriteAllText(Path.Combine(uvDir, "uv.exe"), "uv-binary");

        string lockJson = $$"""
        {
          "schemaVersion": 2,
          "mode": "locked",
          "generatedAtUtc": "2026-07-11T00:00:00Z",
          "tools": [
            {
              "id": "python-worker", "kind": "managed-worker", "required": true, "version": "0.1.0",
              "executableRelativePath": "worker/MediaTrace.Worker.exe",
              "source": { "distribution": "application-bundle", "url": null },
              "integrity": { "algorithm": "SHA-256", "scope": "directory-manifest", "sha256": "{{HashDirectoryManifest(workerDir)}}" },
              "license": { "spdxExpression": "LicenseRef-MediaTrace-Private", "noticePath": "licenses/MediaTrace.Worker.txt" }
            },
            {
              "id": "ffmpeg", "kind": "native-tool", "required": true, "version": "8.1.2",
              "executableRelativePath": "tools/ffmpeg/bin/ffmpeg.exe",
              "source": { "distribution": "verified-download", "url": "https://www.gyan.dev/ffmpeg/builds/" },
              "integrity": { "algorithm": "SHA-256", "scope": "file", "sha256": "{{HashFile(Path.Combine(ffmpegDir, "ffmpeg.exe"))}}" },
              "license": { "spdxExpression": "GPL-3.0-or-later", "noticePath": "licenses/ffmpeg.txt" }
            },
            {
              "id": "ffprobe", "kind": "native-tool", "required": true, "version": "8.1.2",
              "executableRelativePath": "tools/ffmpeg/bin/ffprobe.exe",
              "source": { "distribution": "verified-download", "url": "https://www.gyan.dev/ffmpeg/builds/" },
              "integrity": { "algorithm": "SHA-256", "scope": "file", "sha256": "{{HashFile(Path.Combine(ffmpegDir, "ffprobe.exe"))}}" },
              "license": { "spdxExpression": "GPL-3.0-or-later", "noticePath": "licenses/ffmpeg.txt" }
            },
            {
              "id": "chromium", "kind": "browser", "required": true, "version": "1228",
              "executableRelativePath": "browsers/chromium/chrome-win64/chrome.exe",
              "source": { "distribution": "playwright-managed", "url": "https://playwright.download.prss.microsoft.com/dbazure/download/playwright" },
              "integrity": { "algorithm": "SHA-256", "scope": "directory-manifest", "sha256": "{{HashDirectoryManifest(chromiumDir)}}" },
              "license": { "spdxExpression": "BSD-3-Clause AND LicenseRef-Chromium-ThirdParty", "noticePath": "licenses/chromium.txt" }
            },
            {
              "id": "uv", "kind": "build-tool", "required": true, "version": "0.10.0",
              "executableRelativePath": "tools/uv/uv.exe",
              "source": { "distribution": "verified-download", "url": "https://github.com/astral-sh/uv/releases/tag/0.10.0" },
              "integrity": { "algorithm": "SHA-256", "scope": "file", "sha256": "{{HashFile(Path.Combine(uvDir, "uv.exe"))}}" },
              "license": { "spdxExpression": "Apache-2.0 OR MIT", "noticePath": "licenses/uv.txt" }
            }
          ]
        }
        """;
        string lockPath = Path.Combine(_root, "toolchain-lock.json");
        File.WriteAllText(lockPath, lockJson);
        return (installRoot, lockPath);
    }

    [TestMethod]
    public async Task VerifyAsync_MatchingLayout_Passes()
    {
        var (installRoot, lockPath) = StageValidLayout();

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsTrue(result.Passed, string.Join("; ", result.Tools.Where(t => !t.Passed).Select(t => $"{t.Id}: {t.FailureReason}")));
        Assert.AreEqual(5, result.Tools.Count);
        Assert.IsTrue(result.Tools.All(t => t.Passed));
    }

    [TestMethod]
    public async Task VerifyAsync_TamperedFileScopeTool_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        File.WriteAllText(Path.Combine(installRoot, "tools", "ffmpeg", "bin", "ffmpeg.exe"), "tampered-payload");

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        var ffmpeg = result.Tools.Single(t => t.Id == "ffmpeg");
        Assert.IsFalse(ffmpeg.Passed);
        StringAssert.Contains(ffmpeg.FailureReason, "hash mismatch");
    }

    [TestMethod]
    public async Task VerifyAsync_TamperedNestedFileInDirectoryManifestScope_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        File.WriteAllText(Path.Combine(installRoot, "worker", "_internal", "lib.pyd"), "tampered-internal-lib");

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        var worker = result.Tools.Single(t => t.Id == "python-worker");
        Assert.IsFalse(worker.Passed);
        StringAssert.Contains(worker.FailureReason, "hash mismatch");
    }

    [TestMethod]
    public async Task VerifyAsync_MissingFile_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        File.Delete(Path.Combine(installRoot, "tools", "uv", "uv.exe"));

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        Assert.IsFalse(result.Tools.Single(t => t.Id == "uv").Passed);
    }

    [TestMethod]
    public async Task VerifyAsync_TemplateMode_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        File.WriteAllText(lockPath, File.ReadAllText(lockPath).Replace("\"locked\"", "\"template\""));

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
    }

    [TestMethod]
    public async Task VerifyAsync_PlaceholderHash_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        string placeholder = new('0', 64);
        string tampered = File.ReadAllText(lockPath).Replace(HashFile(Path.Combine(installRoot, "tools", "uv", "uv.exe")), placeholder);
        File.WriteAllText(lockPath, tampered);

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        Assert.IsFalse(result.Tools.Single(t => t.Id == "uv").Passed);
    }

    [TestMethod]
    public async Task VerifyAsync_PathTraversalInExecutableRelativePath_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        string outsideSecret = Path.Combine(_root, "outside.exe");
        File.WriteAllText(outsideSecret, "outside-binary");
        string tampered = File.ReadAllText(lockPath).Replace(
            "\"executableRelativePath\": \"tools/uv/uv.exe\"",
            "\"executableRelativePath\": \"../outside.exe\"");
        File.WriteAllText(lockPath, tampered);

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        var uv = result.Tools.Single(t => t.Id == "uv");
        Assert.IsFalse(uv.Passed);
        StringAssert.Contains(uv.FailureReason, "outside the install root");
    }

    [TestMethod]
    public async Task VerifyAsync_MissingRequiredToolId_FailsClosed()
    {
        var (installRoot, lockPath) = StageValidLayout();
        var tools = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(lockPath))!.AsObject();
        var toolsArray = tools["tools"]!.AsArray();
        toolsArray.RemoveAt(toolsArray.ToList().FindIndex(t => t!["id"]!.GetValue<string>() == "uv"));
        File.WriteAllText(lockPath, tools.ToJsonString());

        var result = await ToolchainLockVerifier.VerifyAsync(lockPath, installRoot);

        Assert.IsFalse(result.Passed);
        Assert.IsTrue(result.Tools.Any(t => t.Id == "uv" && !t.Passed));
    }

    [TestMethod]
    public async Task VerifyAsync_LockFileMissing_FailsClosed()
    {

        var result = await ToolchainLockVerifier.VerifyAsync(Path.Combine(_root, "does-not-exist.json"), _root);

        Assert.IsFalse(result.Passed);
    }
}
