using System.Windows;
using MediaTrace.App.ViewModels;

namespace MediaTrace.App;

public partial class MainWindow : Window
{
    public MainWindow(AnalyzeViewModel analyzeViewModel, QueueViewModel queueViewModel, LibraryViewModel libraryViewModel)
    {
        InitializeComponent();
        AnalyzeViewControl.DataContext = analyzeViewModel;
        QueueViewControl.DataContext = queueViewModel;
        LibraryViewControl.DataContext = libraryViewModel;
    }
}
