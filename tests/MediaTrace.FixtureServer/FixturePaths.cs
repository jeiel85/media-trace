namespace MediaTrace.FixtureServer;

/// <summary>
/// Resolves the fixture directory and listen port from environment variables, so a test
/// harness can point multiple fixture servers at isolated directories/ports without code
/// changes. Defaults keep a bare `dotnet run` self-contained: fixtures live next to the
/// built assembly rather than in a shared/ambiguous location.
/// </summary>
internal static class FixturePaths
{
    internal const string FixtureDirectoryEnvironmentVariable = "MEDIATRACE_FIXTURE_SERVER_DIR";
    internal const string PortEnvironmentVariable = "MEDIATRACE_FIXTURE_SERVER_PORT";
    internal const int DefaultPort = 8089;

    public static string ResolveFixtureDirectory()
    {
        string? overridePath = Environment.GetEnvironmentVariable(FixtureDirectoryEnvironmentVariable);
        return string.IsNullOrWhiteSpace(overridePath)
            ? Path.Combine(AppContext.BaseDirectory, "fixtures")
            : Path.GetFullPath(overridePath);
    }

    public static int ResolvePort()
    {
        string? portValue = Environment.GetEnvironmentVariable(PortEnvironmentVariable);
        return int.TryParse(portValue, out int port) && port is > 0 and <= 65535 ? port : DefaultPort;
    }
}
