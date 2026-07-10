using System.Globalization;
using System.IO;
using System.Reflection;
using System.Windows;
using MediaTrace.App.Services;
using MediaTrace.App.ViewModels;
using MediaTrace.PythonBridge;
using MediaTrace.Security;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace MediaTrace.App;

public partial class App : Application
{
    private IHost? _host;

    private void OnStartup(object sender, StartupEventArgs e)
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

        var mainWindow = _host.Services.GetRequiredService<MainWindow>();
        mainWindow.Show();
    }

    private static void ConfigureServices(IServiceCollection services)
    {
        string pythonProjectRoot = ResolvePythonProjectRoot();
        string hostVersion = Assembly.GetExecutingAssembly().GetName().Version?.ToString() ?? "0.0.0-dev";

        services.AddSingleton<IWorkerSupervisor>(_ => new WorkerSupervisor(pythonProjectRoot));
        services.AddSingleton(sp => new WorkerConnection(sp.GetRequiredService<IWorkerSupervisor>(), hostVersion));
        services.AddSingleton<SecretStore>();
        services.AddTransient<AnalyzeViewModel>();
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

    protected override void OnExit(ExitEventArgs e)
    {
        _host?.Dispose();
        base.OnExit(e);
    }
}
