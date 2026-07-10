using System.Windows;
using MediaTrace.App.ViewModels;

namespace MediaTrace.App;

public partial class MainWindow : Window
{
    public MainWindow(AnalyzeViewModel analyzeViewModel)
    {
        InitializeComponent();
        DataContext = analyzeViewModel;
    }
}
