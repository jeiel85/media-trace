using MediaTrace.App.ViewModels;
using MediaTrace.Contracts;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class CandidateViewModelTests
{
    private static AnalysisCandidate MakeCandidate(
        ProtectionStatus protection = ProtectionStatus.None,
        IReadOnlyList<MediaFormat>? formats = null) => new()
        {
            Id = Guid.NewGuid(),
            SourceType = SourceType.DirectFile,
            DisplayUrl = "https://example.invalid/video",
            RequiresSession = false,
            ProtectionStatus = protection,
            Score = 250,
            Evidence = [],
            Formats = formats ?? [],
            Subtitles = [],
            ObservedAtUtc = DateTimeOffset.UtcNow,
        };

    [TestMethod]
    public void IsRecommended_ReflectsConstructorArgument()
    {
        var vm = new CandidateViewModel(MakeCandidate(), isRecommended: true);
        Assert.IsTrue(vm.IsRecommended);

        var vm2 = new CandidateViewModel(MakeCandidate(), isRecommended: false);
        Assert.IsFalse(vm2.IsRecommended);
    }

    [TestMethod]
    public void ProtectionSummary_None_ReportsPlayable()
    {
        var vm = new CandidateViewModel(MakeCandidate(ProtectionStatus.None), isRecommended: false);
        Assert.IsFalse(vm.IsProtected);
        Assert.AreEqual("Playable", vm.ProtectionSummary);
    }

    [TestMethod]
    public void ProtectionSummary_Protected_ReportsBlockedWithStatus()
    {
        var vm = new CandidateViewModel(MakeCandidate(ProtectionStatus.EmeApiObserved), isRecommended: false);
        Assert.IsTrue(vm.IsProtected);
        StringAssert.Contains(vm.ProtectionSummary, "EmeApiObserved");
    }

    [TestMethod]
    public void FormatSummary_NoFormats_ReturnsPlaceholder()
    {
        var vm = new CandidateViewModel(MakeCandidate(), isRecommended: false);
        Assert.AreEqual("no formats reported", vm.FormatSummary);
    }

    [TestMethod]
    public void FormatSummary_SingleFormat_DescribesHeightCodecContainer()
    {
        MediaFormat[] formats =
        [
            new()
            {
                FormatKey = "f1",
                TrackKind = TrackKind.Muxed,
                Container = "mp4",
                VideoCodec = "avc1",
                Height = 1080,
            },
        ];
        var vm = new CandidateViewModel(MakeCandidate(formats: formats), isRecommended: false);
        StringAssert.Contains(vm.FormatSummary, "1080p");
        StringAssert.Contains(vm.FormatSummary, "avc1");
        StringAssert.Contains(vm.FormatSummary, "mp4");
    }

    [TestMethod]
    public void FormatSummary_MultipleFormats_PicksHighestHeightAsBest()
    {
        MediaFormat[] formats =
        [
            new() { FormatKey = "low", TrackKind = TrackKind.Muxed, Height = 360 },
            new() { FormatKey = "high", TrackKind = TrackKind.Muxed, Height = 1080 },
        ];
        var vm = new CandidateViewModel(MakeCandidate(formats: formats), isRecommended: false);
        Assert.AreEqual("2 formats (best: 1080p)", vm.FormatSummary);
    }
}
