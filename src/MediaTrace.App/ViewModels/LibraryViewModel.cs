using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Windows.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using MediaTrace.Persistence.PersistenceModels;
using MediaTrace.Persistence.Repositories;

namespace MediaTrace.App.ViewModels;

/// <summary>Polls <see cref="ILibraryItemRepository"/> and lets the user reveal a completed file in Explorer.</summary>
public sealed partial class LibraryViewModel : ObservableObject, IDisposable
{
    private readonly ILibraryItemRepository _libraryRepository;
    private readonly DispatcherTimer _refreshTimer;
    private bool _disposed;

    public LibraryViewModel(ILibraryItemRepository libraryRepository)
    {
        _libraryRepository = libraryRepository;
        _refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _refreshTimer.Tick += async (_, _) => await RefreshAsync().ConfigureAwait(true);
        _refreshTimer.Start();
        _ = RefreshAsync();
    }

    public ObservableCollection<LibraryItemViewModel> Items { get; } = [];

    [RelayCommand]
    private async Task RefreshAsync()
    {
        IReadOnlyList<LibraryItemRow> rows = await _libraryRepository
            .GetAllAsync(limit: 200, offset: 0, titleSearch: null, CancellationToken.None).ConfigureAwait(true);

        var freshIds = new HashSet<string>(rows.Select(r => r.Id));
        for (int i = Items.Count - 1; i >= 0; i--)
        {
            if (!freshIds.Contains(Items[i].Id))
                Items.RemoveAt(i);
        }

        LibraryItemRow[] ordered = [.. rows.OrderByDescending(r => r.CompletedAtUtc, StringComparer.Ordinal)];
        for (int i = 0; i < ordered.Length; i++)
        {
            string id = ordered[i].Id;
            int currentIndex = -1;
            for (int j = 0; j < Items.Count; j++)
            {
                if (Items[j].Id == id)
                {
                    currentIndex = j;
                    break;
                }
            }

            if (currentIndex < 0)
                Items.Insert(i, new LibraryItemViewModel(ordered[i]));
            else if (currentIndex != i)
                Items.Move(currentIndex, i);
        }
    }

    /// <summary>
    /// Opens Windows Explorer with the completed file pre-selected - a normal file-manager
    /// reveal action on a file this app itself downloaded, not execution of untrusted content.
    /// </summary>
    [RelayCommand]
    private static void OpenContainingFolder(LibraryItemViewModel? item)
    {
        if (item is null || !File.Exists(item.OutputPath))
            return;
        Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{item.OutputPath}\"")
        {
            UseShellExecute = true,
        });
    }

    public void Dispose()
    {
        if (_disposed)
            return;
        _disposed = true;
        _refreshTimer.Stop();
    }
}
