using System.Net;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.FixtureServer.Tests;

/// <summary>
/// Hosts the real fixture server in-process via WebApplicationFactory and drives it with
/// real HTTP requests (MT-120), proving first-run fixture generation and static serving
/// actually work end-to-end rather than just compiling.
/// </summary>
[TestClass]
public sealed class FixtureServerHttpTests
{
    private static bool FfmpegIsAvailable
    {
        get
        {
            string pathVariable = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
            return pathVariable
                .Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries)
                .Any(directory => File.Exists(Path.Combine(directory, "ffmpeg.exe")) || File.Exists(Path.Combine(directory, "ffmpeg")));
        }
    }

    [TestMethod]
    [Timeout(60_000)]
    public async Task Health_RespondsReadyOverRealHttp()
    {
        using var factory = new WebApplicationFactory<Program>();
        using HttpClient client = factory.CreateClient();

        using HttpResponseMessage response = await client.GetAsync("/health");

        Assert.AreEqual(HttpStatusCode.OK, response.StatusCode);
        using JsonDocument body = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.AreEqual("ready", body.RootElement.GetProperty("status").GetString());
    }

    [TestMethod]
    [Timeout(180_000)]
    public async Task Manifest_AfterFirstRunGeneration_ListsAndServesKnownFixtureWithRangeSupport()
    {
        if (!FfmpegIsAvailable)
        {
            Assert.Inconclusive("ffmpeg is not present on PATH in this environment; cannot exercise fixture generation.");
            return;
        }

        using var factory = new WebApplicationFactory<Program>();
        using HttpClient client = factory.CreateClient();

        using HttpResponseMessage manifestResponse = await client.GetAsync("/manifest.json");
        Assert.AreEqual(HttpStatusCode.OK, manifestResponse.StatusCode);

        using JsonDocument manifest = JsonDocument.Parse(await manifestResponse.Content.ReadAsStringAsync());
        JsonElement files = manifest.RootElement.GetProperty("files");
        Assert.IsTrue(files.GetArrayLength() > 0, "expected at least one generated fixture file listed in the manifest");

        bool hasSample360p = files.EnumerateArray().Any(file => file.GetProperty("path").GetString() == "sample-360p.mp4");
        Assert.IsTrue(hasSample360p, "expected sample-360p.mp4 to be listed in fixtures-manifest.json");

        using HttpResponseMessage fileResponse = await client.GetAsync("/sample-360p.mp4");
        Assert.AreEqual(HttpStatusCode.OK, fileResponse.StatusCode);
        Assert.IsTrue(fileResponse.Content.Headers.ContentLength > 0, "expected a non-empty fixture file body");
        Assert.AreEqual("bytes", fileResponse.Headers.AcceptRanges.ToString(), "static file middleware should advertise range support");
    }
}
