using MediaTrace.App.Services;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

/// <summary>
/// Covers <see cref="UpdateService.SelectUpdate"/> - the pure version/asset selection over a GitHub
/// releases JSON payload (no network), which decides whether the update modal is offered at all.
/// </summary>
[TestClass]
public sealed class UpdateServiceTests
{
    private const string Zip = "https://github.com/jeiel85/media-trace/releases/download/v0.2.0/MediaTrace-0.2.0-win-x64.zip";

    [TestMethod]
    public void NewerStableRelease_WithWinX64Zip_IsSelected()
    {
        var json = $$"""
        [
          {"tag_name":"v0.2.0","prerelease":false,"draft":false,"body":"- feat: auto-update",
           "assets":[{"name":"MediaTrace-0.2.0-win-x64.zip","browser_download_url":"{{Zip}}"}]}
        ]
        """;

        var info = UpdateService.SelectUpdate(json, new Version(0, 1, 1));

        Assert.IsNotNull(info);
        Assert.AreEqual(new Version(0, 2, 0), info.Version);
        Assert.AreEqual("v0.2.0", info.Tag);
        Assert.AreEqual(Zip, info.ZipUrl);
        StringAssert.Contains(info.ReleaseNotes, "## v0.2.0");
    }

    [TestMethod]
    public void PrereleaseAndDraft_AreIgnored()
    {
        var json = $$"""
        [
          {"tag_name":"v0.3.0","prerelease":true,"draft":false,"body":"pre",
           "assets":[{"name":"MediaTrace-0.3.0-win-x64.zip","browser_download_url":"{{Zip}}"}]},
          {"tag_name":"v0.4.0","prerelease":false,"draft":true,"body":"draft",
           "assets":[{"name":"MediaTrace-0.4.0-win-x64.zip","browser_download_url":"{{Zip}}"}]}
        ]
        """;

        Assert.IsNull(UpdateService.SelectUpdate(json, new Version(0, 1, 1)));
    }

    [TestMethod]
    public void SameOrOlderVersion_ReturnsNull()
    {
        var json = $$"""
        [
          {"tag_name":"v0.2.0","prerelease":false,"draft":false,"body":"x",
           "assets":[{"name":"MediaTrace-0.2.0-win-x64.zip","browser_download_url":"{{Zip}}"}]}
        ]
        """;

        Assert.IsNull(UpdateService.SelectUpdate(json, new Version(0, 2, 0)));
        Assert.IsNull(UpdateService.SelectUpdate(json, new Version(0, 3, 0)));
    }

    [TestMethod]
    public void NewerReleaseWithoutZipAsset_ReturnsNull()
    {
        var json = $$"""
        [
          {"tag_name":"v0.2.0","prerelease":false,"draft":false,"body":"x",
           "assets":[{"name":"notes.txt","browser_download_url":"https://example.com/notes.txt"}]}
        ]
        """;

        Assert.IsNull(UpdateService.SelectUpdate(json, new Version(0, 1, 1)));
    }

    [TestMethod]
    public void MultipleNewerReleases_CombineNotesNewestFirst()
    {
        var json = $$"""
        [
          {"tag_name":"v0.1.2","prerelease":false,"draft":false,"body":"- fix: a",
           "assets":[{"name":"MediaTrace-0.1.2-win-x64.zip","browser_download_url":"{{Zip}}"}]},
          {"tag_name":"v0.2.0","prerelease":false,"draft":false,"body":"- feat: b",
           "assets":[{"name":"MediaTrace-0.2.0-win-x64.zip","browser_download_url":"{{Zip}}"}]}
        ]
        """;

        var info = UpdateService.SelectUpdate(json, new Version(0, 1, 1));

        Assert.IsNotNull(info);
        Assert.AreEqual(new Version(0, 2, 0), info.Version);
        var idxLatest = info.ReleaseNotes.IndexOf("## v0.2.0", StringComparison.Ordinal);
        var idxOlder = info.ReleaseNotes.IndexOf("## v0.1.2", StringComparison.Ordinal);
        Assert.IsTrue(idxLatest >= 0 && idxOlder > idxLatest, "Newest release notes must come first.");
    }
}
