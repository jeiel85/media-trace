using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Documents;
using System.Windows.Media;

namespace MediaTrace.App.Views;

/// <summary>
/// "Update available" modal. Renders the combined GitHub release notes (a small Markdown subset)
/// and offers Update / Skip-this-version. The owning App wires <see cref="OnUpdateRequested"/> to
/// the download+apply flow and drives <see cref="UpdateProgress"/> / <see cref="ShowError"/>.
/// </summary>
public partial class UpdateDialog : Window
{
    private readonly Action _onSkip;

    /// <summary>Raised when the user clicks "Update now".</summary>
    public event Action? OnUpdateRequested;

    public UpdateDialog(string versionLabel, string releaseNotes, Action onSkip)
    {
        InitializeComponent();
        _onSkip = onSkip;
        VersionText.Text = versionLabel;
        RenderMarkdown(releaseNotes);
        MouseLeftButtonDown += (_, _) => DragMove();
    }

    private static readonly Color AccentLight = Color.FromRgb(0xA5, 0xB4, 0xFC);
    private static readonly Color CodeBg = Color.FromRgb(0x2A, 0x33, 0x50);
    private static readonly Color CodeFg = Color.FromRgb(0x6E, 0xE7, 0xB7);
    private static readonly Color BulletColor = Color.FromRgb(0x22, 0xD3, 0xEE);

    private void RenderMarkdown(string md)
    {
        var doc = new FlowDocument { PagePadding = new Thickness(0) };
        if (string.IsNullOrWhiteSpace(md))
        {
            NotesRichText.Document = doc;
            return;
        }

        foreach (var raw in md.Split(['\n', '\r'], StringSplitOptions.RemoveEmptyEntries))
        {
            var line = raw.Trim();
            if (line.Length == 0) continue;

            if (line.StartsWith("## ", StringComparison.Ordinal))
            {
                doc.Blocks.Add(new Paragraph(new Run(line[3..]))
                {
                    FontSize = 16,
                    FontWeight = FontWeights.Bold,
                    Foreground = Brushes.White,
                    Margin = new Thickness(0, 12, 0, 6),
                });
            }
            else if (line.StartsWith("### ", StringComparison.Ordinal))
            {
                doc.Blocks.Add(new Paragraph(new Run(line[4..]))
                {
                    FontSize = 14,
                    FontWeight = FontWeights.Bold,
                    Foreground = new SolidColorBrush(AccentLight),
                    Margin = new Thickness(0, 8, 0, 4),
                });
            }
            else if (line.StartsWith("* ", StringComparison.Ordinal) || line.StartsWith("- ", StringComparison.Ordinal))
            {
                var p = new Paragraph { Margin = new Thickness(10, 0, 0, 3) };
                p.Inlines.Add(new Run("• ") { Foreground = new SolidColorBrush(BulletColor) });
                AddInlines(p, line[2..]);
                doc.Blocks.Add(p);
            }
            else
            {
                var p = new Paragraph();
                AddInlines(p, line);
                doc.Blocks.Add(p);
            }
        }

        NotesRichText.Document = doc;
    }

    private static void AddInlines(Paragraph p, string text)
    {
        foreach (var part in Regex.Split(text, @"(\*\*.*?\*\*|`.*?`)").Where(s => !string.IsNullOrEmpty(s)))
        {
            if (part.StartsWith("**", StringComparison.Ordinal) && part.EndsWith("**", StringComparison.Ordinal) && part.Length >= 4)
            {
                p.Inlines.Add(new Bold(new Run(part[2..^2])));
            }
            else if (part.StartsWith('`') && part.EndsWith('`') && part.Length >= 2)
            {
                p.Inlines.Add(new Run(part[1..^1])
                {
                    Background = new SolidColorBrush(CodeBg),
                    Foreground = new SolidColorBrush(CodeFg),
                    FontFamily = new FontFamily("Cascadia Code, Consolas, Courier New"),
                });
            }
            else
            {
                p.Inlines.Add(new Run(part));
            }
        }
    }

    /// <summary>Switches to the progress view and updates the bar. Safe to call from any thread.</summary>
    public void UpdateProgress(int percent, string status) => Dispatcher.Invoke(() =>
    {
        ActionPanel.Visibility = Visibility.Collapsed;
        ErrorText.Visibility = Visibility.Collapsed;
        ProgressPanel.Visibility = Visibility.Visible;
        Bar.Value = percent;
        PercentText.Text = $"{percent}%";
        StatusText.Text = status;
    });

    /// <summary>Returns to the action view and shows an error. Safe to call from any thread.</summary>
    public void ShowError(string message) => Dispatcher.Invoke(() =>
    {
        ProgressPanel.Visibility = Visibility.Collapsed;
        ActionPanel.Visibility = Visibility.Visible;
        ErrorText.Text = message;
        ErrorText.Visibility = Visibility.Visible;
    });

    private void Update_Click(object sender, RoutedEventArgs e)
    {
        ActionPanel.Visibility = Visibility.Collapsed;
        ProgressPanel.Visibility = Visibility.Visible;
        OnUpdateRequested?.Invoke();
    }

    private void Skip_Click(object sender, RoutedEventArgs e)
    {
        _onSkip.Invoke();
        Close();
    }

    private void Close_Click(object sender, RoutedEventArgs e) => Close();
}
