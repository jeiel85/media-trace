using System.Diagnostics;

namespace MediaTrace.FixtureServer;

/// <summary>
/// Runs scripts/generate-test-fixtures.ps1 to populate a fixture directory on first run.
/// Every failure path (no repo checkout, no ffmpeg, no PowerShell, script exits non-zero)
/// logs a warning and returns false rather than throwing, because a missing dev toolchain
/// must never stop the fixture server from starting and serving whatever already exists.
/// </summary>
internal static class FixtureGenerator
{
    public static bool TryGenerate(string fixtureDirectory, ILogger logger)
    {
        string? repoRoot = FixtureToolLocator.FindRepoRoot(AppContext.BaseDirectory);
        if (repoRoot is null)
        {
            logger.LogWarning(
                "Could not locate the repo checkout (MediaTrace.slnx) above {BaseDirectory}; skipping fixture generation.",
                AppContext.BaseDirectory);
            return false;
        }

        string scriptPath = Path.Combine(repoRoot, "scripts", "generate-test-fixtures.ps1");
        if (!File.Exists(scriptPath))
        {
            logger.LogWarning("Fixture generation script not found at {ScriptPath}; skipping fixture generation.", scriptPath);
            return false;
        }

        string? ffmpegPath = FixtureToolLocator.LocateOnPath("ffmpeg");
        string? ffprobePath = FixtureToolLocator.LocateOnPath("ffprobe");
        if (ffmpegPath is null || ffprobePath is null)
        {
            logger.LogWarning(
                "ffmpeg/ffprobe not found on PATH; fixture server will serve whatever already exists in {FixtureDirectory} (possibly nothing).",
                fixtureDirectory);
            return false;
        }

        string? shellPath = FixtureToolLocator.LocatePowerShell();
        if (shellPath is null)
        {
            logger.LogWarning("Neither pwsh nor powershell was found on PATH; skipping fixture generation.");
            return false;
        }

        var psi = new ProcessStartInfo
        {
            FileName = shellPath,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
        };
        psi.ArgumentList.Add("-NoLogo");
        psi.ArgumentList.Add("-NoProfile");
        psi.ArgumentList.Add("-NonInteractive");
        psi.ArgumentList.Add("-File");
        psi.ArgumentList.Add(scriptPath);
        psi.ArgumentList.Add("-FfmpegPath");
        psi.ArgumentList.Add(ffmpegPath);
        psi.ArgumentList.Add("-FfprobePath");
        psi.ArgumentList.Add(ffprobePath);
        psi.ArgumentList.Add("-OutputDirectory");
        psi.ArgumentList.Add(fixtureDirectory);
        psi.ArgumentList.Add("-Force");

        logger.LogInformation("Generating synthetic media fixtures into {FixtureDirectory} via {ScriptPath}...", fixtureDirectory, scriptPath);
        using Process? process = Process.Start(psi);
        if (process is null)
        {
            logger.LogWarning("Failed to start the fixture generation process ({ShellPath}).", shellPath);
            return false;
        }

        string stderr = process.StandardError.ReadToEnd();
        process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode != 0)
        {
            logger.LogWarning(
                "Fixture generation script exited with code {ExitCode}; fixture server will serve whatever already exists. stderr: {Stderr}",
                process.ExitCode,
                stderr);
            return false;
        }

        logger.LogInformation("Fixture generation complete.");
        return true;
    }
}
