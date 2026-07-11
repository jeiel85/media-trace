using System.Diagnostics;

namespace MediaTrace.FixtureServer;

/// <summary>
/// Runs scripts/generate-test-fixtures.ps1 to populate a fixture directory on first run.
/// Every failure path (no repo checkout, no ffmpeg, no PowerShell, script exits non-zero)
/// logs a warning and returns false rather than throwing, because a missing dev toolchain
/// must never stop the fixture server from starting and serving whatever already exists.
/// </summary>
internal static partial class FixtureGenerator
{
    public static bool TryGenerate(string fixtureDirectory, ILogger logger)
    {
        string? repoRoot = FixtureToolLocator.FindRepoRoot(AppContext.BaseDirectory);
        if (repoRoot is null)
        {
            logger.LogRepoRootNotFound(AppContext.BaseDirectory);
            return false;
        }

        string scriptPath = Path.Combine(repoRoot, "scripts", "generate-test-fixtures.ps1");
        if (!File.Exists(scriptPath))
        {
            logger.LogScriptNotFound(scriptPath);
            return false;
        }

        string? ffmpegPath = FixtureToolLocator.LocateOnPath("ffmpeg");
        string? ffprobePath = FixtureToolLocator.LocateOnPath("ffprobe");
        if (ffmpegPath is null || ffprobePath is null)
        {
            logger.LogFfmpegNotFound(fixtureDirectory);
            return false;
        }

        string? shellPath = FixtureToolLocator.LocatePowerShell();
        if (shellPath is null)
        {
            logger.LogPowerShellNotFound();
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

        logger.LogGeneratingFixtures(fixtureDirectory, scriptPath);
        using Process? process = Process.Start(psi);
        if (process is null)
        {
            logger.LogProcessStartFailed(shellPath);
            return false;
        }

        string stderr = process.StandardError.ReadToEnd();
        process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode != 0)
        {
            logger.LogScriptExitedNonZero(process.ExitCode, stderr);
            return false;
        }

        logger.LogGenerationComplete();
        return true;
    }

    [LoggerMessage(EventId = 1, Level = LogLevel.Warning, Message = "Could not locate the repo checkout (MediaTrace.slnx) above {BaseDirectory}; skipping fixture generation.")]
    private static partial void LogRepoRootNotFound(this ILogger logger, string baseDirectory);

    [LoggerMessage(EventId = 2, Level = LogLevel.Warning, Message = "Fixture generation script not found at {ScriptPath}; skipping fixture generation.")]
    private static partial void LogScriptNotFound(this ILogger logger, string scriptPath);

    [LoggerMessage(EventId = 3, Level = LogLevel.Warning, Message = "ffmpeg/ffprobe not found on PATH; fixture server will serve whatever already exists in {FixtureDirectory} (possibly nothing).")]
    private static partial void LogFfmpegNotFound(this ILogger logger, string fixtureDirectory);

    [LoggerMessage(EventId = 4, Level = LogLevel.Warning, Message = "Neither pwsh nor powershell was found on PATH; skipping fixture generation.")]
    private static partial void LogPowerShellNotFound(this ILogger logger);

    [LoggerMessage(EventId = 5, Level = LogLevel.Information, Message = "Generating synthetic media fixtures into {FixtureDirectory} via {ScriptPath}...")]
    private static partial void LogGeneratingFixtures(this ILogger logger, string fixtureDirectory, string scriptPath);

    [LoggerMessage(EventId = 6, Level = LogLevel.Warning, Message = "Failed to start the fixture generation process ({ShellPath}).")]
    private static partial void LogProcessStartFailed(this ILogger logger, string shellPath);

    [LoggerMessage(EventId = 7, Level = LogLevel.Warning, Message = "Fixture generation script exited with code {ExitCode}; fixture server will serve whatever already exists. stderr: {Stderr}")]
    private static partial void LogScriptExitedNonZero(this ILogger logger, int exitCode, string stderr);

    [LoggerMessage(EventId = 8, Level = LogLevel.Information, Message = "Fixture generation complete.")]
    private static partial void LogGenerationComplete(this ILogger logger);
}
