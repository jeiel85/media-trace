using System.Xml.Linq;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

/// <summary>
/// NFR-017 (10-ui-ux-specification.md section 10: "Korean initial resources and English
/// fallback") - the two ResourceDictionary files must declare the same set of x:Key values,
/// or a DynamicResource lookup silently falls through to nothing in whichever culture is
/// missing a key. Parses each file as plain XML rather than loading it as a XAML
/// ResourceDictionary, since these are simple s:String lists with no need for the WPF XAML
/// loader (and no App/Dispatcher context exists in a unit test to load one against).
/// </summary>
[TestClass]
public sealed class LocalizationParityTests
{
    private static readonly XNamespace XNs = "http://schemas.microsoft.com/winfx/2006/xaml";

    private static string RepoRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
                dir = dir.Parent;
            if (dir is null)
                throw new InvalidOperationException("Could not locate repo root from test base directory.");
            return dir.FullName;
        }
    }

    private static string EnglishResourcesPath =>
        Path.Combine(RepoRoot, "src", "MediaTrace.App", "Resources", "Strings.en.xaml");

    private static string KoreanResourcesPath =>
        Path.Combine(RepoRoot, "src", "MediaTrace.App", "Resources", "Strings.ko.xaml");

    private static HashSet<string> LoadKeys(string path)
    {
        XDocument document = XDocument.Load(path);
        return document.Root!
            .Elements()
            .Select(element => element.Attribute(XNs + "Key")?.Value
                ?? throw new InvalidOperationException($"Element without x:Key in {path}: {element}"))
            .ToHashSet(StringComparer.Ordinal);
    }

    [TestMethod]
    public void EnglishAndKoreanResources_HaveIdenticalKeySets()
    {
        HashSet<string> englishKeys = LoadKeys(EnglishResourcesPath);
        HashSet<string> koreanKeys = LoadKeys(KoreanResourcesPath);

        var missingFromKorean = englishKeys.Except(koreanKeys).OrderBy(key => key, StringComparer.Ordinal).ToList();
        var missingFromEnglish = koreanKeys.Except(englishKeys).OrderBy(key => key, StringComparer.Ordinal).ToList();

        Assert.IsTrue(missingFromKorean.Count == 0,
            $"Keys present in Strings.en.xaml but missing from Strings.ko.xaml: {string.Join(", ", missingFromKorean)}");
        Assert.IsTrue(missingFromEnglish.Count == 0,
            $"Keys present in Strings.ko.xaml but missing from Strings.en.xaml: {string.Join(", ", missingFromEnglish)}");
    }

    [TestMethod]
    public void EnglishResources_HaveNoDuplicateKeys()
    {
        XDocument document = XDocument.Load(EnglishResourcesPath);
        List<string> keys = document.Root!
            .Elements()
            .Select(element => element.Attribute(XNs + "Key")!.Value)
            .ToList();

        Assert.AreEqual(keys.Count, keys.Distinct(StringComparer.Ordinal).Count(),
            "Strings.en.xaml declares a duplicate x:Key.");
    }

    [TestMethod]
    public void KoreanResources_HaveNoDuplicateKeys()
    {
        XDocument document = XDocument.Load(KoreanResourcesPath);
        List<string> keys = document.Root!
            .Elements()
            .Select(element => element.Attribute(XNs + "Key")!.Value)
            .ToList();

        Assert.AreEqual(keys.Count, keys.Distinct(StringComparer.Ordinal).Count(),
            "Strings.ko.xaml declares a duplicate x:Key.");
    }
}
