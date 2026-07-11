using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using MediaTrace.Contracts;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;
using MediaTrace.PythonBridge;

namespace MediaTrace.App.ViewModels;

/// <summary>
/// Displays the locally persisted declarative site rules and lets the user re-trigger the
/// worker's SiteRuleLoader via "rules.reload" (10-ui-ux-specification.md section 5 - list
/// rules, enabled state, validation result, matched hosts, priority/version; no in-app
/// rule editor). Rules change infrequently, so unlike QueueViewModel/LibraryViewModel this
/// has no polling timer - only an explicit refresh/reload.
/// </summary>
public sealed partial class RulesViewModel : ObservableObject
{
    private readonly ISiteRuleRepository _siteRuleRepository;
    private readonly WorkerConnection _connection;

    public RulesViewModel(ISiteRuleRepository siteRuleRepository, WorkerConnection connection)
    {
        _siteRuleRepository = siteRuleRepository;
        _connection = connection;
        _ = RefreshAsync();
    }

    public ObservableCollection<RuleRowViewModel> Rules { get; } = [];

    [ObservableProperty]
    private string? _statusMessage;

    [RelayCommand]
    private async Task RefreshAsync()
    {
        IReadOnlyList<SiteRuleRow> rows = await _siteRuleRepository.GetAllAsync(CancellationToken.None).ConfigureAwait(true);
        Rules.Clear();
        foreach (SiteRuleRow row in rows)
            Rules.Add(new RuleRowViewModel(row));
    }

    /// <summary>
    /// Round-trips through the worker's SiteRuleLoader and replaces the persisted rule set.
    /// If the IPC call itself fails, ReplaceAllAsync is never reached - a worker that can't
    /// be reached must not wipe out the rules from the last successful reload.
    /// </summary>
    [RelayCommand]
    private async Task ReloadRulesAsync(CancellationToken ct)
    {
        try
        {
            WorkerIpcClient client = await _connection.EnsureConnectedAsync(ct).ConfigureAwait(true);
            IDictionary<string, object?> result = await client.SendAsync("rules.reload", null, null, ct).ConfigureAwait(true);
            RulesReloadResultV1 reloaded = WorkerIpcClient.Deserialize<RulesReloadResultV1>(result);

            List<SiteRuleRow> rows = [.. reloaded.Rules.Select(r => new SiteRuleRow
            {
                Id = r.Id,
                Version = r.Version,
                SourcePath = r.SourcePath,
                Enabled = r.Enabled,
                Priority = r.Priority,
                RuleJson = JsonSerializer.Serialize(r),
                ValidationError = r.ValidationError,
                LoadedAtUtc = r.LoadedAtUtc,
            })];

            await _siteRuleRepository.ReplaceAllAsync(rows, ct).ConfigureAwait(true);
            await RefreshAsync().ConfigureAwait(true);

            int invalidCount = rows.Count(r => r.ValidationError is not null);
            StatusMessage = $"{rows.Count} rule(s) loaded, {invalidCount} with validation error(s).";
        }
        catch (Exception ex)
        {
            StatusMessage = $"Could not reload rules: {ex.Message}";
        }
    }

    /// <summary>
    /// Opens Windows Explorer with the rule's source file pre-selected - a normal
    /// file-manager reveal action, not execution of the file (10-ui-ux-specification.md's
    /// "No in-app arbitrary script editor" applies to editing, not to locating the file).
    /// </summary>
    [RelayCommand]
    private static void OpenContainingFolder(RuleRowViewModel? row)
    {
        if (row is null || !File.Exists(row.SourcePath))
            return;
        Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{row.SourcePath}\"")
        {
            UseShellExecute = true,
        });
    }
}
