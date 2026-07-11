using System.Windows.Controls;
using System.Windows.Input;
using MediaTrace.App.ViewModels;

namespace MediaTrace.App.Views;

public partial class AnalyzeView : UserControl
{
    /// <summary>Backs the URL TextBox's Enter-to-analyze KeyBinding (see AnalyzeView.xaml) - a
    /// RoutedCommand rather than a direct {Binding StartAnalysisCommand} so the KeyBinding
    /// doesn't need this UserControl's DataContext (set by MainWindow, after InitializeComponent)
    /// to already be resolved when the XAML is parsed.</summary>
    public static readonly RoutedCommand StartAnalysisShortcut = new(nameof(StartAnalysisShortcut), typeof(AnalyzeView));

    public AnalyzeView()
    {
        InitializeComponent();
    }

    /// <summary>MainWindow's Ctrl+L KeyBinding calls this to move focus into the URL box.</summary>
    public void FocusPageUrl()
    {
        PageUrlTextBox.Focus();
        Keyboard.Focus(PageUrlTextBox);
    }

    private void AlwaysCanExecute(object sender, CanExecuteRoutedEventArgs e) => e.CanExecute = true;

    private void StartAnalysisShortcut_Executed(object sender, ExecutedRoutedEventArgs e)
    {
        if (DataContext is AnalyzeViewModel viewModel && viewModel.StartAnalysisCommand.CanExecute(null))
            viewModel.StartAnalysisCommand.Execute(null);
    }
}
