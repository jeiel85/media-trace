using MediaTrace.FixtureServer;
using Microsoft.AspNetCore.StaticFiles;
using Microsoft.Extensions.FileProviders;

WebApplicationBuilder builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls($"http://localhost:{FixturePaths.ResolvePort()}");

WebApplication app = builder.Build();

string fixtureDirectory = FixturePaths.ResolveFixtureDirectory();
Directory.CreateDirectory(fixtureDirectory);

string manifestPath = Path.Combine(fixtureDirectory, "fixtures-manifest.json");
if (!File.Exists(manifestPath))
    FixtureGenerator.TryGenerate(fixtureDirectory, app.Logger);

var contentTypeProvider = new FileExtensionContentTypeProvider();
// HLS/DASH/subtitle extensions real players and downloader engines expect specific
// content types for; not all are guaranteed present in the framework's built-in map.
contentTypeProvider.Mappings[".m3u8"] = "application/vnd.apple.mpegurl";
contentTypeProvider.Mappings[".mpd"] = "application/dash+xml";
contentTypeProvider.Mappings[".ts"] = "video/mp2t";
contentTypeProvider.Mappings[".vtt"] = "text/vtt";
contentTypeProvider.Mappings[".m4a"] = "audio/mp4";
contentTypeProvider.Mappings[".mp4"] = "video/mp4";
contentTypeProvider.Mappings[".json"] = "application/json";

app.UseStaticFiles(new StaticFileOptions
{
    FileProvider = new PhysicalFileProvider(fixtureDirectory),
    ContentTypeProvider = contentTypeProvider,
    ServeUnknownFileTypes = true,
});

app.MapGet("/manifest.json", () =>
{
    if (!File.Exists(manifestPath))
        return Results.NotFound(new { error = "fixtures-manifest.json is not present; fixtures were not generated." });
    return Results.Content(File.ReadAllText(manifestPath), "application/json");
});

app.MapGet("/health", () => Results.Json(new { status = "ready" }));

app.Run();

/// <summary>Marker so WebApplicationFactory&lt;Program&gt; can host this top-level-statement app in tests.</summary>
public partial class Program
{
}
