using System.Collections.ObjectModel;
using System.IO;
using System.Text;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using MediaTrace.Contracts;
using MediaTrace.Downloads;
using MediaTrace.PythonBridge;
using MediaTrace.Security;

namespace MediaTrace.App.ViewModels;

/// <summary>
/// Drives a single page-URL analysis: sends <c>analysis.start</c>, listens for this
/// operation's <see cref="WorkerIpcClient.EventReceived"/> events until a terminal
/// event arrives, and projects the resulting <see cref="AnalysisResultV1"/> into
/// <see cref="Candidates"/> for the view to bind against. Also owns the "Download"
/// action per candidate, since only this view model has the in-memory
/// candidate-to-source-url secret mapping (<see cref="_candidateSourceUrlLeases"/>)
/// a download needs.
/// </summary>
public sealed partial class AnalyzeViewModel : ObservableObject
{
    private readonly WorkerConnection _connection;
    private readonly SecretStore _secretStore;
    private readonly DownloadQueueScheduler _downloadScheduler;
    private readonly Dictionary<Guid, string> _candidateSourceUrlLeases = [];
    private string? _activeOperationId;
    private Guid? _lastAnalysisJobId;
    private string? _lastSourcePageDisplayUrl;
    private string? _lastMetadataTitle;
    private bool? _lastIsLive;
    private IReadOnlyDictionary<string, string> _lastToolVersions = new Dictionary<string, string>();

    public AnalyzeViewModel(WorkerConnection connection, SecretStore secretStore, DownloadQueueScheduler downloadScheduler)
    {
        _connection = connection;
        _secretStore = secretStore;
        _downloadScheduler = downloadScheduler;
    }

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(StartAnalysisCommand))]
    private string _pageUrl = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(StartAnalysisCommand))]
    [NotifyCanExecuteChangedFor(nameof(CancelAnalysisCommand))]
    private bool _isAnalyzing;

    [ObservableProperty]
    private string _statusMessage = string.Empty;

    [ObservableProperty]
    private string? _errorMessage;

    [ObservableProperty]
    private bool _hasProtectedCandidates;

    [ObservableProperty]
    private string? _downloadStatusMessage;

    public ObservableCollection<CandidateViewModel> Candidates { get; } = [];

    private bool CanStartAnalysis() => !IsAnalyzing && !string.IsNullOrWhiteSpace(PageUrl);

    private bool CanCancelAnalysis() => IsAnalyzing;

    [RelayCommand(CanExecute = nameof(CanStartAnalysis))]
    private async Task StartAnalysisAsync(CancellationToken ct)
    {
        ErrorMessage = null;
        Candidates.Clear();
        _candidateSourceUrlLeases.Clear();
        HasProtectedCandidates = false;
        IsAnalyzing = true;
        StatusMessage = "Connecting to the analysis worker...";

        string operationId = Guid.NewGuid().ToString("N");
        _activeOperationId = operationId;
        var completion = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        WorkerIpcClient client;
        try
        {
            client = await _connection.EnsureConnectedAsync(ct).ConfigureAwait(true);
        }
        catch (Exception ex)
        {
            ErrorMessage = ex.Message;
            StatusMessage = "Failed to connect to the analysis worker.";
            IsAnalyzing = false;
            _activeOperationId = null;
            return;
        }

        void OnEvent(object? sender, WorkerEvent evt)
        {
            if (evt.OperationId == operationId)
                HandleEvent(evt, completion);
        }

        client.EventReceived += OnEvent;
        try
        {
            await client.SendAsync(
                "analysis.start",
                new Dictionary<string, object?>
                {
                    ["operationId"] = operationId,
                    ["pageUrl"] = PageUrl,
                    ["forceBrowser"] = false,
                },
                operationId,
                ct).ConfigureAwait(true);

            StatusMessage = "Analyzing...";
            using (ct.Register(() => completion.TrySetCanceled(ct)))
            {
                await completion.Task.ConfigureAwait(true);
            }
        }
        catch (OperationCanceledException)
        {
            StatusMessage = "Analysis cancelled.";
        }
        catch (WorkerRpcException ex)
        {
            ErrorMessage = ex.Message;
            StatusMessage = "The worker rejected the analysis request.";
        }
        catch (Exception ex)
        {
            ErrorMessage = ex.Message;
            StatusMessage = "Analysis failed unexpectedly.";
        }
        finally
        {
            client.EventReceived -= OnEvent;
            _activeOperationId = null;
            IsAnalyzing = false;
        }
    }

    [RelayCommand(CanExecute = nameof(CanCancelAnalysis))]
    private async Task CancelAnalysisAsync()
    {
        if (_activeOperationId is not { } operationId)
            return;
        try
        {
            WorkerIpcClient client = await _connection.EnsureConnectedAsync(CancellationToken.None).ConfigureAwait(true);
            await client.CancelAsync(operationId, "user requested cancellation", CancellationToken.None).ConfigureAwait(true);
        }
        catch (Exception)
        {
            // Best-effort: StartAnalysisAsync's own token registration or the worker's
            // eventual terminal event still unblocks the in-flight command either way.
        }
    }

    // internal (not private): AnalyzeViewModelTests exercises event handling directly
    // with hand-built WorkerEvent payloads, since driving a real worker to a
    // candidate-producing analysis.evidence stream needs a network fixture this test
    // project doesn't have yet - see AnalyzeViewModelTests for what this covers.
    internal void HandleEvent(WorkerEvent evt, TaskCompletionSource completion)
    {
        switch (evt.Event)
        {
            case "analysis.evidence":
                ApplyProgressEvidence(evt.Payload);
                break;
            case "analysis.completed":
            case "analysis.failed":
            case "analysis.cancelled":
                ApplyFinalResult(evt.Payload);
                completion.TrySetResult();
                break;
        }
    }

    internal void ApplyProgressEvidence(IDictionary<string, object?> payload)
    {
        string? engine = payload.TryGetValue("engine", out object? engineValue) ? engineValue as string : null;
        string? kind = payload.TryGetValue("kind", out object? kindValue) ? kindValue as string : null;

        if (kind == "candidate.sourceUrl")
        {
            CaptureCandidateSourceUrl(payload);
            return;
        }

        if (engine is not null && kind is not null)
            StatusMessage = $"{engine}: {kind}";
    }

    /// <summary>
    /// The raw candidate URL crosses the wire only in this transient evidence event -
    /// the persisted AnalysisResultV1.candidates[].displayUrl is always redacted (see
    /// orchestrator.py's candidate.sourceUrl evidence and 03-domain-model.md section 13).
    /// Storing it here, keyed by the same candidate id the terminal event will report,
    /// lets ApplyFinalResult enrich each AnalysisCandidate with a real
    /// RequestUrlSecretReferenceId - Python always sends that field as null by design.
    /// </summary>
    private void CaptureCandidateSourceUrl(IDictionary<string, object?> payload)
    {
        if (!payload.TryGetValue("fields", out object? fieldsValue) || fieldsValue is not JsonElement fields)
            return;
        if (!fields.TryGetProperty("candidateId", out JsonElement candidateIdElement))
            return;
        if (!fields.TryGetProperty("sourceUrl", out JsonElement sourceUrlElement))
            return;
        if (!Guid.TryParse(candidateIdElement.GetString(), out Guid candidateId))
            return;
        string? sourceUrl = sourceUrlElement.GetString();
        if (string.IsNullOrEmpty(sourceUrl))
            return;

        string leaseId = _secretStore.StoreSecret(Encoding.UTF8.GetBytes(sourceUrl), TimeSpan.FromMinutes(30));
        _candidateSourceUrlLeases[candidateId] = leaseId;
    }

    internal void ApplyFinalResult(IDictionary<string, object?> payload)
    {
        AnalysisResultV1 result;
        try
        {
            result = WorkerIpcClient.Deserialize<AnalysisResultV1>(payload);
        }
        catch (Exception ex)
        {
            ErrorMessage = ex.Message;
            StatusMessage = "Could not parse the analysis result.";
            return;
        }

        foreach (AnalysisCandidate candidate in result.Candidates.OrderByDescending(c => c.Score))
        {
            AnalysisCandidate enriched = _candidateSourceUrlLeases.TryGetValue(candidate.Id, out string? leaseId)
                ? candidate with { RequestUrlSecretReferenceId = Guid.Parse(leaseId) }
                : candidate;
            Candidates.Add(new CandidateViewModel(enriched, result.RecommendedCandidateId == candidate.Id));
        }

        HasProtectedCandidates = result.ProtectionStatus != ProtectionStatus.None;

        _lastAnalysisJobId = result.AnalysisJobId;
        _lastSourcePageDisplayUrl = result.SourcePage.DisplayUrl;
        _lastMetadataTitle = result.Metadata?.Title;
        _lastIsLive = result.Metadata?.IsLive;
        _lastToolVersions = result.ToolVersions;

        StatusMessage = result.State switch
        {
            AnalysisState.Completed => $"Found {Candidates.Count} candidate(s).",
            AnalysisState.ProtectedMediaDetected => "Protected media detected; playback may be blocked.",
            AnalysisState.Failed => "Analysis failed.",
            AnalysisState.Cancelled => "Analysis cancelled.",
            _ => result.State.ToString(),
        };

        if (result.Error is { } error)
            ErrorMessage = error.SafeTechnicalMessage;
    }

    private bool CanDownload(CandidateViewModel? candidateViewModel) =>
        candidateViewModel is { IsProtected: false } && _lastAnalysisJobId is not null;

    /// <summary>
    /// Builds a <see cref="DownloadPlanV1"/> for the chosen candidate's best format and
    /// hands it to the shared <see cref="DownloadQueueScheduler"/>. Requires a resolvable
    /// source URL, which only exists for candidates whose candidate.sourceUrl evidence was
    /// captured during this session (see <see cref="CaptureCandidateSourceUrl"/>) - a job
    /// recovered after a restart has no such mapping, which is why the scheduler itself
    /// also fails closed with DL-003 for that case (see DownloadQueueScheduler remarks).
    /// </summary>
    [RelayCommand(CanExecute = nameof(CanDownload))]
    private async Task DownloadAsync(CandidateViewModel? candidateViewModel)
    {
        if (candidateViewModel is null || _lastAnalysisJobId is null)
            return;
        AnalysisCandidate candidate = candidateViewModel.Candidate;

        if (candidate.RequiresSession)
        {
            DownloadStatusMessage = "This source requires a signed-in session; session-aware downloads are not yet supported.";
            return;
        }
        if (candidate.RequestUrlSecretReferenceId is not { } secretReferenceId)
        {
            DownloadStatusMessage = "No resolvable source was captured for this candidate; re-run analysis.";
            return;
        }
        MediaFormat? format = SelectDefaultFormat(candidate);
        if (format is null)
        {
            DownloadStatusMessage = "This candidate has no downloadable format.";
            return;
        }

        string outputDirectory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "MediaTrace");
        Directory.CreateDirectory(outputDirectory);
        string title = string.IsNullOrWhiteSpace(_lastMetadataTitle) ? DeriveTitleFromUrl(candidate.DisplayUrl) : _lastMetadataTitle!;
        string fileName = $"{SanitizeFileName(title)}.{format.Container ?? "mp4"}";

        try
        {
            DownloadPlanV1 plan = DownloadPlanBuilder.Build(new CreateDownloadPlanRequest
            {
                AnalysisJobId = _lastAnalysisJobId.Value,
                Candidate = candidate,
                SourcePageDisplayUrl = _lastSourcePageDisplayUrl ?? candidate.DisplayUrl,
                IsLive = _lastIsLive,
                OutputRootDirectory = outputDirectory,
                OutputRelativeFileName = fileName,
                SelectedFormatKeys = [format.FormatKey],
                ToolVersions = _lastToolVersions,
            });

            await _downloadScheduler.EnqueueAsync(new EnqueueDownloadRequest
            {
                Plan = plan,
                Candidate = candidate,
                ResolvedUrlSecretReferenceId = secretReferenceId,
                FinalOutputPath = Path.Combine(outputDirectory, fileName),
                Title = title,
                SourceHost = TryGetHost(candidate.DisplayUrl) ?? TryGetHost(_lastSourcePageDisplayUrl) ?? "unknown",
                SourcePageDisplayUrl = _lastSourcePageDisplayUrl ?? candidate.DisplayUrl,
            }, CancellationToken.None).ConfigureAwait(true);

            DownloadStatusMessage = $"Queued for download: {fileName}";
        }
        catch (ProtectedMediaException ex)
        {
            DownloadStatusMessage = ex.Message;
        }
        catch (Exception ex)
        {
            DownloadStatusMessage = $"Could not queue this download: {ex.Message}";
        }
    }

    private static MediaFormat? SelectDefaultFormat(AnalysisCandidate candidate) => candidate.Formats
        .OrderByDescending(f => f.Height ?? 0)
        .ThenByDescending(f => f.Bitrate ?? 0)
        .FirstOrDefault();

    private static string? TryGetHost(string? url) =>
        Uri.TryCreate(url, UriKind.Absolute, out Uri? uri) ? uri.Host : null;

    private static string DeriveTitleFromUrl(string url) =>
        Uri.TryCreate(url, UriKind.Absolute, out Uri? uri) ? Path.GetFileNameWithoutExtension(uri.LocalPath) is { Length: > 0 } name ? name : uri.Host : "download";

    private static string SanitizeFileName(string name)
    {
        foreach (char invalid in Path.GetInvalidFileNameChars())
            name = name.Replace(invalid, '_');
        return string.IsNullOrWhiteSpace(name) ? "download" : name.Trim();
    }
}
