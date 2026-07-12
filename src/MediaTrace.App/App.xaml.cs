using System.Globalization;
using System.IO;
using System.Reflection;
using System.Windows;
using MediaTrace.App.Services;
using MediaTrace.App.ViewModels;
using MediaTrace.App.Views;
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

        // Startup initialization runs before any window is shown, so an unhandled exception here
        // (e.g. a missing bundled migrations directory) terminates the process silently - the user
        // sees nothing happen. Surface any startup failure in a dialog instead of dying quietly.
        try
        {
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

            // Non-blocking: probe GitHub for a newer release and, if found, prompt. Never allowed to
            // disrupt startup, so it runs after the window is up and swallows its own failures.
            _ = CheckForUpdatesAsync(mainWindow);
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                $"MediaTrace failed to start / 시작에 실패했습니다.\n\n{ex.Message}\n\n{ex}",
                "MediaTrace",
                MessageBoxButton.OK,
                MessageBoxImage.Error);
            Shutdown(1);
        }
    }

    /// <summary>
    /// Checks GitHub for a newer release and shows the update modal if one is available and not skipped.
    /// The whole flow is best-effort: any failure (offline, private-repo 404, etc.) is swallowed so the
    /// app keeps running normally. Wired to the download+apply flow only when the user opts in.
    /// </summary>
    private static async Task CheckForUpdatesAsync(Window owner)
    {
        try
        {
            // Let the main window settle before competing for the network/UI thread.
            await Task.Delay(TimeSpan.FromSeconds(2)).ConfigureAwait(true);

            var info = await UpdateService.CheckForUpdateAsync().ConfigureAwait(true);
            if (info is null) return;
            if (string.Equals(UpdateService.GetSkippedVersion(), info.Tag, StringComparison.OrdinalIgnoreCase)) return;

            string Str(string key, string fallback) =>
                Current.TryFindResource(key) as string ?? fallback;

            var dialog = new UpdateDialog(
                $"MediaTrace {info.Tag}",
                info.ReleaseNotes,
                onSkip: () => UpdateService.SkipVersion(info.Tag))
            {
                Owner = owner,
            };

            dialog.OnUpdateRequested += async () =>
            {
                try
                {
                    dialog.UpdateProgress(0, Str("UpdateStatusDownloading", "Downloading…"));
                    var zip = await UpdateService.DownloadZipAsync(info.ZipUrl,
                        pc => dialog.UpdateProgress(pc, Str("UpdateStatusDownloading", "Downloading…"))).ConfigureAwait(true);
                    dialog.UpdateProgress(100, Str("UpdateStatusPreparing", "Preparing to install…"));
                    UpdateService.ApplyUpdateAndRestart(zip);
                }
                catch (Exception ex)
                {
                    System.Diagnostics.Debug.WriteLine($"[update] apply failed: {ex}");
                    dialog.ShowError(Str("UpdateErrorGeneric", "Update failed. Please try again later."));
                }
            };

            _ = dialog.ShowDialog();
        }
        catch (Exception ex)
        {
            System.Diagnostics.Debug.WriteLine($"[update] check failed: {ex}");
        }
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
        // Packaged release: the PyInstaller worker sits at <app>/worker/MediaTrace.Worker.exe.
        // Return the app base directory so WorkerSupervisor.LocateWorker's packaged probe finds
        // it. Checked first so a package unzipped inside a source checkout still uses its own
        // bundled worker rather than the repo's dev worker.
        if (File.Exists(Path.Combine(AppContext.BaseDirectory, "worker", "MediaTrace.Worker.exe")))
            return AppContext.BaseDirectory;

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
        // Packaged release: build-portable-package.ps1 stages database/migrations into
        // <app>/migrations. Prefer that when present (checked first so a package unzipped inside
        // a source checkout still uses its own bundled migrations, not the repo's).
        string packaged = Path.Combine(AppContext.BaseDirectory, "migrations");
        if (Directory.Exists(packaged))
            return packaged;

        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
            dir = dir.Parent;
        return dir is not null
            ? Path.Combine(dir.FullName, "database", "migrations")
            : packaged;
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
