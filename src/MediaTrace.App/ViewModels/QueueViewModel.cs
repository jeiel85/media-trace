using System.Collections.ObjectModel;
using System.IO;
using System.Windows.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using MediaTrace.Contracts;
using MediaTrace.Downloads.Diagnostics;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;

namespace MediaTrace.App.ViewModels;

/// <summary>
/// Polls <see cref="IDownloadJobRepository"/> on a UI-thread timer and reconciles
/// <see cref="Jobs"/> in place. Polling (rather than an event feed from
/// DownloadQueueScheduler) keeps this view model decoupled from the scheduler's
/// internals; a 1-second interval is frequent enough for progress display without
/// meaningfully loading the local SQLite database.
/// </summary>
public sealed partial class QueueViewModel : ObservableObject, IDisposable
{
    private readonly IDownloadJobRepository _jobRepository;
    private readonly DiagnosticPackageBuilder _diagnosticPackageBuilder;
    private readonly DispatcherTimer _refreshTimer;
    private bool _disposed;

    public QueueViewModel(IDownloadJobRepository jobRepository, DiagnosticPackageBuilder diagnosticPackageBuilder)
    {
        _jobRepository = jobRepository;
        _diagnosticPackageBuilder = diagnosticPackageBuilder;
        _refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _refreshTimer.Tick += async (_, _) => await RefreshAsync().ConfigureAwait(true);
        _refreshTimer.Start();
        _ = RefreshAsync();
    }

    public ObservableCollection<QueueJobViewModel> Jobs { get; } = [];

    [ObservableProperty]
    private string? _diagnosticsStatusMessage;

    [RelayCommand]
    private async Task RefreshAsync()
    {
        IReadOnlyList<DownloadJobRow> rows = await _jobRepository
            .GetAllAsync(limit: 200, offset: 0, CancellationToken.None).ConfigureAwait(true);
        Sync(rows);
    }

    private void Sync(IReadOnlyList<DownloadJobRow> rows)
    {
        var rowsById = rows.ToDictionary(r => r.Id);
        for (int i = Jobs.Count - 1; i >= 0; i--)
        {
            if (!rowsById.ContainsKey(Jobs[i].Id))
                Jobs.RemoveAt(i);
        }

        DownloadJobRow[] ordered = [.. rows.OrderByDescending(r => r.CreatedAtUtc, StringComparer.Ordinal)];
        for (int i = 0; i < ordered.Length; i++)
        {
            DownloadJobRow row = ordered[i];
            int currentIndex = IndexOf(row.Id);
            if (currentIndex < 0)
            {
                Jobs.Insert(i, new QueueJobViewModel(row));
            }
            else
            {
                Jobs[currentIndex].Apply(row);
                if (currentIndex != i)
                    Jobs.Move(currentIndex, i);
            }
        }
    }

    private int IndexOf(string id)
    {
        for (int i = 0; i < Jobs.Count; i++)
        {
            if (Jobs[i].Id == id)
                return i;
        }
        return -1;
    }

    /// <summary>
    /// Builds a redacted diagnostic ZIP for one job (MT-103) - useful when a download
    /// failed and the user wants to attach evidence to a support request. The scanner
    /// inside DiagnosticPackageBuilder fails closed (DiagnosticExportBlockedException) if
    /// it finds anything unredacted, so a blocked export is reported, not silently dropped.
    /// </summary>
    [RelayCommand]
    private async Task ExportDiagnosticsAsync(QueueJobViewModel? job)
    {
        if (job is null)
            return;
        string diagnosticsDirectory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MediaTrace", "Diagnostics");
        try
        {
            DiagnosticPackageManifestV1 manifest = await _diagnosticPackageBuilder.BuildAsync(new BuildDiagnosticPackageRequest
            {
                DownloadJobId = Guid.Parse(job.Id),
                OutputDirectory = diagnosticsDirectory,
            }, CancellationToken.None).ConfigureAwait(true);
            DiagnosticsStatusMessage = $"Diagnostic package saved: {Path.Combine(diagnosticsDirectory, $"{manifest.PackageId:N}.zip")}";
        }
        catch (DiagnosticExportBlockedException ex)
        {
            DiagnosticsStatusMessage = $"Diagnostic export blocked: {ex.CanaryMatches} potential secret(s) detected.";
        }
        catch (Exception ex)
        {
            DiagnosticsStatusMessage = $"Could not build diagnostic package: {ex.Message}";
        }
    }

    public void Dispose()
    {
        if (_disposed)
            return;
        _disposed = true;
        _refreshTimer.Stop();
    }
}
