using System.Globalization;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.App.ViewModels;

/// <summary>A display-oriented wrapper around a polled <see cref="LibraryItemRow"/>.</summary>
public sealed class LibraryItemViewModel(LibraryItemRow row)
{
    public string Id => row.Id;

    public string Title => row.Title;

    public string SourceHost => row.SourceHost;

    public string OutputPath => row.OutputPath;

    public string CompletedAtUtc => row.CompletedAtUtc;

    public string FileSizeDisplay => FormatBytes(row.FileSize);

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
