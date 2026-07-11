using System.Windows;
using System.Windows.Input;
using MediaTrace.App.ViewModels;

namespace MediaTrace.App;

public partial class MainWindow : Window
{
    /// <summary>Ctrl+L (10-ui-ux-specification.md section 10) - focuses the URL box, but only when the Analyze tab is the active one.</summary>
    public static readonly RoutedCommand FocusUrlCommand = new(nameof(FocusUrlCommand), typeof(MainWindow));

    /// <summary>Esc - cancels the in-flight analysis, if any.</summary>
    public static readonly RoutedCommand CancelAnalysisShortcutCommand = new(nameof(CancelAnalysisShortcutCommand), typeof(MainWindow));

    /// <summary>Ctrl+J - switches to the Queue tab.</summary>
    public static readonly RoutedCommand SwitchToQueueCommand = new(nameof(SwitchToQueueCommand), typeof(MainWindow));

    public MainWindow(AnalyzeViewModel analyzeViewModel, QueueViewModel queueViewModel, LibraryViewModel libraryViewModel, RulesViewModel rulesViewModel)
    {
        InitializeComponent();
        AnalyzeViewControl.DataContext = analyzeViewModel;
        QueueViewControl.DataContext = queueViewModel;
        LibraryViewControl.DataContext = libraryViewModel;
        RulesViewControl.DataContext = rulesViewModel;
    }

    private void AlwaysCanExecute(object sender, CanExecuteRoutedEventArgs e) => e.CanExecute = true;

    private void FocusUrl_Executed(object sender, ExecutedRoutedEventArgs e)
    {
        if (MainTabControl.SelectedItem == AnalyzeTabItem)
            AnalyzeViewControl.FocusPageUrl();
    }

    private void CancelAnalysisShortcut_Executed(object sender, ExecutedRoutedEventArgs e)
    {
        if (AnalyzeViewControl.DataContext is AnalyzeViewModel viewModel && viewModel.CancelAnalysisCommand.CanExecute(null))
            viewModel.CancelAnalysisCommand.Execute(null);
    }

    private void SwitchToQueue_Executed(object sender, ExecutedRoutedEventArgs e) =>
        MainTabControl.SelectedItem = QueueTabItem;
}
