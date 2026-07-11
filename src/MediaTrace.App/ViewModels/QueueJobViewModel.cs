using System.Globalization;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.App.ViewModels;

/// <summary>A display-oriented, mutable-in-place wrapper around a polled <see cref="DownloadJobRow"/>.</summary>
public sealed partial class QueueJobViewModel : ObservableObject
{
    public QueueJobViewModel(DownloadJobRow row)
    {
        Id = row.Id;
        Apply(row);
    }

    public string Id { get; }

    [ObservableProperty]
    private string _state = string.Empty;

    [ObservableProperty]
    private string? _phase;

    [ObservableProperty]
    private string _outputPath = string.Empty;

    [ObservableProperty]
    private long? _bytesDownloaded;

    [ObservableProperty]
    private long? _totalBytes;

    [ObservableProperty]
    private string _createdAtUtc = string.Empty;

    [ObservableProperty]
    private string? _errorMessage;

    public string ProgressSummary => TotalBytes is > 0 && BytesDownloaded is { } downloaded
        ? $"{FormatBytes(downloaded)} / {FormatBytes(TotalBytes.Value)} ({downloaded * 100 / TotalBytes.Value}%)"
        : BytesDownloaded is { } bytesOnly ? FormatBytes(bytesOnly) : "-";

    /// <summary>Updates every field in place from a fresh row, so bound list selection/scroll position survives a poll.</summary>
    internal void Apply(DownloadJobRow row)
    {
        State = row.State;
        Phase = row.Phase;
        OutputPath = row.OutputPath;
        BytesDownloaded = row.BytesDownloaded;
        TotalBytes = row.TotalBytes;
        CreatedAtUtc = row.CreatedAtUtc;
        ErrorMessage = ExtractErrorMessage(row.ErrorJsonRedacted);
        OnPropertyChanged(nameof(ProgressSummary));
    }

    private static string? ExtractErrorMessage(string? errorJsonRedacted)
    {
        if (string.IsNullOrEmpty(errorJsonRedacted))
            return null;
        try
        {
            using JsonDocument document = JsonDocument.Parse(errorJsonRedacted);
            return document.RootElement.TryGetProperty("message", out JsonElement messageElement)
                ? messageElement.GetString()
                : errorJsonRedacted;
        }
        catch (JsonException)
        {
            return errorJsonRedacted;
        }
    }

    private static string FormatBytes(long bytes)
    {
        double value = bytes;
        string[] units = ["B", "KB", "MB", "GB"];
        var unitIndex = 0;
        while (value >= 1024 && unitIndex < units.Length - 1)
        {
            value /= 1024;
            unitIndex++;
        }
        return string.Create(CultureInfo.InvariantCulture, $"{value:0.#} {units[unitIndex]}");
    }
}
