using System.Globalization;
using System.IO;
using System.Reflection;
using System.Windows;
using MediaTrace.App.ViewModels;
using MediaTrace.Downloads;
using MediaTrace.Downloads.Diagnostics;
using MediaTrace.Persistence;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace MediaTrace.App;

public partial class App : Application
{
    private IHost? _host;

    private async void OnStartup(object sender, StartupEventArgs e)
    {
        var culture = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName switch
        {
            "ko" => "ko-KR",
            _ => "en-US"
        };
        Thread.CurrentThread.CurrentUICulture = new CultureInfo(culture);
        Thread.CurrentThread.CurrentCulture = new CultureInfo(culture);

        // Strings.en.xaml is always merged (App.xaml) as the complete fallback set;
        // layering Strings.ko.xaml on top here - before any window is resolved from DI
        // and its XAML parsed - overrides just the localized values for ko-KR.
        if (culture == "ko-KR")
        {
            Resources.MergedDictionaries.Add(new ResourceDictionary
            {
                Source = new Uri("Resources/Strings.ko.xaml", UriKind.Relative),
            });
        }

        var builder = Host.CreateApplicationBuilder();
        ConfigureServices(builder.Services);
        _host = builder.Build();

        var migrationRunner = new MigrationRunner(_host.Services.GetRequiredService<SqliteConnectionFactory>());
        await migrationRunner.RunMigrationsAsync(ResolveMigrationsDirectory()).ConfigureAwait(true);

        var scheduler = _host.Services.GetRequiredService<DownloadQueueScheduler>();
        await scheduler.RecoverInterruptedJobsAsync(CancellationToken.None).ConfigureAwait(true);

        // MT-104 retention cleanup (09-storage-security-privacy.md section 11) - a quick,
        // idempotent sweep on every launch is sufficient for a single-user desktop app;
        // no separate scheduled-task infrastructure is needed.
        var retentionCleanup = _host.Services.GetRequiredService<RetentionCleanupService>();
        await retentionCleanup.RunAsync(CancellationToken.None).ConfigureAwait(true);

        var mainWindow = _host.Services.GetRequiredService<MainWindow>();
        mainWindow.Show();
    }

    private static void ConfigureServices(IServiceCollection services)
    {
        string pythonProjectRoot = ResolvePythonProjectRoot();
        string hostVersion = Assembly.GetExecutingAssembly().GetName().Version?.ToString() ?? "0.0.0-dev";

        // %LOCALAPPDATA%\MediaTrace\Data\mediatrace.db and \Diagnostics per
        // 09-storage-security-privacy.md section 1's directory layout.
        string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string dataDirectory = Path.Combine(localAppData, "MediaTrace", "Data");
        Directory.CreateDirectory(dataDirectory);
        string dbPath = Path.Combine(dataDirectory, "mediatrace.db");
        string diagnosticsDirectory = Path.Combine(localAppData, "MediaTrace", "Diagnostics");

        services.AddSingleton<IWorkerSupervisor>(_ => new WorkerSupervisor(pythonProjectRoot));
        services.AddSingleton(sp => new WorkerConnection(sp.GetRequiredService<IWorkerSupervisor>(), hostVersion));
        services.AddSingleton<SecretStore>();
        services.AddSingleton<LeaseManager>();
        services.AddSingleton(_ => new SqliteConnectionFactory($"Data Source={dbPath}"));
        services.AddSingleton<IAnalysisJobRepository>(sp => new AnalysisJobRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<IMediaCandidateRepository>(sp => new MediaCandidateRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<IDownloadPlanRepository>(sp => new DownloadPlanRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<IDownloadJobRepository>(sp => new DownloadJobRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<IDownloadAttemptRepository>(sp => new DownloadAttemptRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<ILibraryItemRepository>(sp => new LibraryItemRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<IDiagnosticPackageRepository>(sp => new DiagnosticPackageRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton<ISiteRuleRepository>(sp => new SiteRuleRepository(sp.GetRequiredService<SqliteConnectionFactory>()));
        services.AddSingleton(sp => new DiagnosticPackageBuilder(
            sp.GetRequiredService<IAnalysisJobRepository>(),
            sp.GetRequiredService<IMediaCandidateRepository>(),
            sp.GetRequiredService<IDownloadPlanRepository>(),
            sp.GetRequiredService<IDownloadJobRepository>(),
            sp.GetRequiredService<IDownloadAttemptRepository>(),
            sp.GetRequiredService<IDiagnosticPackageRepository>()));
        services.AddSingleton(sp => new RetentionCleanupService(
            sp.GetRequiredService<IDiagnosticPackageRepository>(),
            sp.GetRequiredService<IDownloadJobRepository>(),
            diagnosticsDirectory));
        services.AddSingleton(sp => new DownloadQueueScheduler(
            sp.GetRequiredService<IDownloadJobRepository>(),
            sp.GetRequiredService<IDownloadPlanRepository>(),
            sp.GetRequiredService<IDownloadAttemptRepository>(),
            sp.GetRequiredService<ILibraryItemRepository>(),
            sp.GetRequiredService<IAnalysisJobRepository>(),
            sp.GetRequiredService<IMediaCandidateRepository>(),
            sp.GetRequiredService<WorkerConnection>(),
            sp.GetRequiredService<LeaseManager>(),
            sp.GetRequiredService<SecretStore>()));
        services.AddTransient<AnalyzeViewModel>();
        services.AddTransient<QueueViewModel>();
        services.AddTransient<LibraryViewModel>();
        services.AddTransient<RulesViewModel>();
        services.AddTransient<MainWindow>();
    }

    /// <summary>
    /// Locates the Python worker project by walking up from the app's base directory to
    /// the repo root (identified by MediaTrace.slnx) and appending "python" - the same
    /// convention the PythonBridge integration tests use. A packaged release build is
    /// expected to ship the PyInstaller-built worker under its own base directory instead
    /// (see WorkerSupervisor.LocateWorker's dist/ probe), so this dev-time fallback only
    /// matters when no such build is present alongside the app.
    /// </summary>
    private static string ResolvePythonProjectRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir is not null
            ? Path.Combine(dir.FullName, "python")
            : AppContext.BaseDirectory;
    }

    /// <summary>
    /// Locates database/migrations the same dev-time way <see cref="ResolvePythonProjectRoot"/>
    /// locates the worker; a packaged release build is expected to bundle migrations
    /// alongside the app instead (deferred to the GOAL 13 packaging work).
    /// </summary>
    private static string ResolveMigrationsDirectory()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir is not null
            ? Path.Combine(dir.FullName, "database", "migrations")
            : Path.Combine(AppContext.BaseDirectory, "migrations");
    }

    protected override async void OnExit(ExitEventArgs e)
    {
        // DownloadQueueScheduler is IAsyncDisposable-only; the synchronous IHost.Dispose()
        // throws for a singleton that has no synchronous Dispose. DisposeAsync on the host
        // itself disposes the underlying ServiceProvider asynchronously, which supports
        // async-only singletons correctly.
        if (_host is not null)
        {
            await _host.StopAsync().ConfigureAwait(false);
            if (_host is IAsyncDisposable asyncDisposableHost)
                await asyncDisposableHost.DisposeAsync().ConfigureAwait(false);
            else
                _host.Dispose();
        }
        base.OnExit(e);
    }
}
