namespace MediaTrace.FixtureServer;

/// <summary>
/// Finds the repo root and dev-machine tools (ffmpeg/ffprobe/PowerShell) the same way
/// <c>WorkerSupervisor.LocateWorker</c> and the PythonBridge integration tests locate the
/// worker venv: walk up from the running assembly to the checked-out repo, then fall back
/// to a PATH scan. Returns null instead of throwing when a tool is missing - a fixture
/// server must degrade to "serve what's already on disk", never crash on startup.
/// </summary>
internal static class FixtureToolLocator
{
    public static string? FindRepoRoot(string startDirectory)
    {
        var dir = new DirectoryInfo(startDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir?.FullName;
    }

    public static string? LocateOnPath(string exeName)
    {
        string pathVariable = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
        string[] extensions = OperatingSystem.IsWindows() ? [".exe", ".cmd", ".bat"] : [string.Empty];
        foreach (string directory in pathVariable.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            foreach (string extension in extensions)
            {
                string candidate = Path.Combine(directory, exeName + extension);
                if (File.Exists(candidate))
                    return candidate;
            }
        }

        return null;
    }

    public static string? LocatePowerShell() => LocateOnPath("pwsh") ?? LocateOnPath("powershell");
}
