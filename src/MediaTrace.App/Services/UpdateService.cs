using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Text.Json;

namespace MediaTrace.App.Services;

/// <summary>
/// GitHub-release-backed auto-update for the portable Windows package.
///
/// MediaTrace ships as a ~600 MB multi-file folder (host + worker + FFmpeg + Chromium), not a
/// single exe, so "apply" means: download the release ZIP, then hand a detached PowerShell helper
/// the job of waiting for this process to exit, mirroring the extracted folder over the install
/// directory (robocopy /MIR), and relaunching. State (the SQLite DB, diagnostics) lives under
/// %LOCALAPPDATA%\MediaTrace, never in the install directory, so a full mirror is safe.
///
/// The check hits the public GitHub Releases API unauthenticated. While the repository is private
/// that returns 404/403; <see cref="CheckForUpdateAsync"/> treats every failure as "no update"
/// so the feature stays dormant (never disrupts startup) until the repo/releases are public.
/// </summary>
public static class UpdateService
{
    private const string Repo = "jeiel85/media-trace";
    private const string ReleasesApiUrl = $"https://api.github.com/repos/{Repo}/releases?per_page=30";
    public const string ReleasesPage = $"https://github.com/{Repo}/releases/latest";

    // GitHub's default 100s timeout is long enough that a stalled check would look like a hang;
    // a background update probe should give up quickly and silently.
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(15) };

    static UpdateService()
    {
        Http.DefaultRequestHeaders.Add("User-Agent", "MediaTrace-Updater");
    }

    /// <summary>A release newer than the running build, with its ZIP asset and combined notes.</summary>
    public sealed record UpdateInfo(Version Version, string Tag, string ZipUrl, string ReleaseNotes);

    /// <summary>The running build's version, normalized to major.minor.build (revision dropped so a
    /// tag "0.2.0" compares cleanly against an assembly version "0.2.0.0").</summary>
    public static Version CurrentVersion
    {
        get
        {
            var v = Assembly.GetExecutingAssembly().GetName().Version ?? new Version(0, 0, 0);
            return Normalize(v);
        }
    }

    private static Version Normalize(Version v) => new(v.Major, v.Minor, v.Build < 0 ? 0 : v.Build);

    /// <summary>
    /// Returns the newest non-draft, non-prerelease release strictly newer than <paramref name="current"/>
    /// that carries a Windows ZIP asset, or null. Pure (no IO) so the version/asset selection is unit-testable.
    /// </summary>
    public static UpdateInfo? SelectUpdate(string releasesJson, Version current)
    {
        current = Normalize(current);
        using var doc = JsonDocument.Parse(releasesJson);
        if (doc.RootElement.ValueKind != JsonValueKind.Array)
            return null;

        var newer = new List<(Version ver, string tag, string body, JsonElement el)>();
        foreach (var rel in doc.RootElement.EnumerateArray())
        {
            if (rel.TryGetProperty("draft", out var d) && d.ValueKind == JsonValueKind.True) continue;
            if (rel.TryGetProperty("prerelease", out var p) && p.ValueKind == JsonValueKind.True) continue;

            var tag = rel.TryGetProperty("tag_name", out var t) ? t.GetString() ?? "" : "";
            if (!Version.TryParse(tag.TrimStart('v', 'V'), out var ver)) continue;
            ver = Normalize(ver);
            if (ver <= current) continue;

            var body = rel.TryGetProperty("body", out var b) ? b.GetString() ?? "" : "";
            newer.Add((ver, tag, body, rel));
        }

        if (newer.Count == 0) return null;
        newer.Sort((a, b) => b.ver.CompareTo(a.ver)); // newest first

        var latest = newer[0];
        var zipUrl = SelectZipAsset(latest.el);
        if (zipUrl is null) return null;

        var notes = new StringBuilder();
        foreach (var (_, tag, body, _) in newer)
        {
            if (string.IsNullOrWhiteSpace(body)) continue;
            if (notes.Length > 0) notes.AppendLine();
            notes.Append("## ").AppendLine(tag);
            notes.AppendLine(body.Trim());
        }

        return new UpdateInfo(latest.ver, latest.tag, zipUrl, notes.ToString().TrimEnd());
    }

    private static string? SelectZipAsset(JsonElement release)
    {
        if (!release.TryGetProperty("assets", out var assets) || assets.ValueKind != JsonValueKind.Array)
            return null;

        string? anyZip = null;
        foreach (var asset in assets.EnumerateArray())
        {
            var name = asset.TryGetProperty("name", out var n) ? n.GetString() ?? "" : "";
            var url = asset.TryGetProperty("browser_download_url", out var u) ? u.GetString() ?? "" : "";
            if (string.IsNullOrEmpty(url) || !name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase)) continue;

            // Prefer the win-x64 portable asset; keep any .zip as a fallback.
            if (name.Contains("win-x64", StringComparison.OrdinalIgnoreCase))
                return url;
            anyZip ??= url;
        }
        return anyZip;
    }

    /// <summary>Checks GitHub for a newer release. Returns null on "up to date" and on any failure
    /// (network, timeout, private-repo 404) so the caller can silently do nothing.</summary>
    public static async Task<UpdateInfo?> CheckForUpdateAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var response = await Http.GetAsync(ReleasesApiUrl, cancellationToken).ConfigureAwait(false);
            if (!response.IsSuccessStatusCode) return null;
            var json = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
            return SelectUpdate(json, CurrentVersion);
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException or IOException)
        {
            Debug.WriteLine($"[UpdateService] check failed: {ex.Message}");
            return null;
        }
    }

    /// <summary>Downloads the release ZIP to a temp file, reporting 0-100% download progress.</summary>
    public static async Task<string> DownloadZipAsync(string zipUrl, Action<int> onProgress, CancellationToken cancellationToken = default)
    {
        var tempZip = Path.Combine(Path.GetTempPath(), $"MediaTrace_update_{Guid.NewGuid():N}.zip");

        using var response = await Http.GetAsync(zipUrl, HttpCompletionOption.ResponseHeadersRead, cancellationToken).ConfigureAwait(false);
        response.EnsureSuccessStatusCode();
        var total = response.Content.Headers.ContentLength ?? 0;

        await using (var http = await response.Content.ReadAsStreamAsync(cancellationToken).ConfigureAwait(false))
        await using (var file = new FileStream(tempZip, FileMode.Create, FileAccess.Write, FileShare.None, 81920, useAsync: true))
        {
            var buffer = new byte[81920];
            long read = 0;
            int n;
            var lastReported = -1;
            while ((n = await http.ReadAsync(buffer, cancellationToken).ConfigureAwait(false)) > 0)
            {
                await file.WriteAsync(buffer.AsMemory(0, n), cancellationToken).ConfigureAwait(false);
                read += n;
                if (total > 0)
                {
                    var pc = (int)(read * 100 / total);
                    if (pc != lastReported) { lastReported = pc; onProgress(pc); }
                }
            }
        }

        return tempZip;
    }

    /// <summary>
    /// Launches a detached PowerShell helper that waits for this app (and its worker) to exit, extracts
    /// the downloaded ZIP, mirrors the new folder over the install directory, and relaunches - then shuts
    /// this instance down so its files unlock. Mirrors the reference project's swap approach, adapted from
    /// a single-exe replace to a robocopy /MIR of the whole portable folder.
    /// </summary>
    public static void ApplyUpdateAndRestart(string zipPath)
    {
        var installDir = AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        var appExe = Environment.ProcessPath
            ?? Process.GetCurrentProcess().MainModule?.FileName
            ?? Path.Combine(installDir, "MediaTrace.App.exe");
        var extractDir = Path.Combine(Path.GetTempPath(), $"MediaTrace_extract_{Guid.NewGuid():N}");
        var ps1Path = Path.Combine(Path.GetTempPath(), $"MediaTrace_swap_{Guid.NewGuid():N}.ps1");
        var logPath = Path.Combine(Path.GetTempPath(), "mediatrace_update.log");

        static string Esc(string s) => s.Replace("'", "''");

        var script = SwapScriptTemplate
            .Replace("{LOG}", Esc(logPath))
            .Replace("{ZIP}", Esc(zipPath))
            .Replace("{EXTRACT}", Esc(extractDir))
            .Replace("{INSTALL}", Esc(installDir))
            .Replace("{APPEXE}", Esc(appExe))
            .Replace("{PS1}", Esc(ps1Path));

        // UTF-8 with BOM so Windows PowerShell 5.1 reads non-ASCII (Korean) install paths correctly.
        File.WriteAllText(ps1Path, script, new UTF8Encoding(encoderShouldEmitUTF8Identifier: true));

        _ = Process.Start(new ProcessStartInfo("powershell.exe")
        {
            Arguments = $"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{ps1Path}\"",
            UseShellExecute = false,
            CreateNoWindow = true,
            // Run from TEMP, never the install dir, so the helper holds no handle on the folder it mirrors.
            WorkingDirectory = Path.GetTempPath(),
        });

        System.Windows.Application.Current.Dispatcher.Invoke(() => System.Windows.Application.Current.Shutdown());
    }

    private const string SwapScriptTemplate = @"
$ErrorActionPreference = 'Stop'
$log = '{LOG}'
function Log($m) { ""$(Get-Date -Format 'HH:mm:ss') - $m"" | Out-File -LiteralPath $log -Append -Encoding utf8 }
""Update started $(Get-Date)"" | Out-File -LiteralPath $log -Encoding utf8

$zip = '{ZIP}'
$extract = '{EXTRACT}'
$install = '{INSTALL}'
$appExe = '{APPEXE}'

try {
    Log 'Waiting for MediaTrace to exit...'
    $t = 30
    while ($t -gt 0 -and (Get-Process -Name 'MediaTrace.App' -ErrorAction SilentlyContinue)) { Start-Sleep -Seconds 1; $t-- }
    foreach ($n in @('MediaTrace.App','MediaTrace.Worker')) {
        Get-Process -Name $n -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2

    Log 'Extracting update...'
    if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force }
    Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force

    # The release ZIP contains a top-level 'MediaTrace' folder; fall back to the sole extracted dir.
    $src = Join-Path $extract 'MediaTrace'
    if (-not (Test-Path -LiteralPath $src)) {
        $only = Get-ChildItem -LiteralPath $extract -Directory | Select-Object -First 1
        if ($only) { $src = $only.FullName }
    }

    Log ""Mirroring $src -> $install""
    robocopy $src $install /MIR /R:3 /W:2 /NFL /NDL /NJH /NJS | Out-Null
    if ($LASTEXITCODE -ge 8) { throw ""robocopy failed with exit code $LASTEXITCODE"" }

    Log 'Restarting MediaTrace...'
    Start-Process -FilePath $appExe -WorkingDirectory $install
    Log 'Update complete.'
}
catch {
    Log ""ERROR: $($_.Exception.Message)""
}
finally {
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath '{PS1}' -Force -ErrorAction SilentlyContinue
}
";

    // ---- Skip-this-version persistence ------------------------------------------------------

    private static string StateFilePath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "MediaTrace", "update-state.json");

    private sealed class UpdateState
    {
        public string? SkippedVersion { get; set; }
    }

    /// <summary>The version the user chose to skip, or null.</summary>
    public static string? GetSkippedVersion()
    {
        try
        {
            var path = StateFilePath;
            if (!File.Exists(path)) return null;
            return JsonSerializer.Deserialize<UpdateState>(File.ReadAllText(path))?.SkippedVersion;
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    /// <summary>Persists a version the user does not want to be reminded about again.</summary>
    public static void SkipVersion(string version)
    {
        try
        {
            var path = StateFilePath;
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, JsonSerializer.Serialize(new UpdateState { SkippedVersion = version }));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            Debug.WriteLine($"[UpdateService] could not persist skipped version: {ex.Message}");
        }
    }
}
