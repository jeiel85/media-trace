using System;
using MediaTrace.Domain.Ids;
using MediaTrace.Domain.Models;
using MediaTrace.Domain.Enums;
using MediaTrace.Domain.ValueObjects;
using MediaTrace.Domain.StateMachines;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Domain.Tests;

[TestClass]
public sealed class BootstrapSmokeTests
{
    [TestMethod]
    public void ProjectLoads() => Assert.IsNotNull(GetType());

    [TestMethod]
    public void TypedIds_CreateUniqueInstances()
    {
        var id1 = AnalysisJobId.New();
        var id2 = AnalysisJobId.New();

        Assert.AreNotEqual(id1, id2);
        Assert.AreNotEqual(id1.ToString(), id2.ToString());
    }

    [TestMethod]
    public void TypedIds_CanRoundTrip()
    {
        var guid = Guid.NewGuid();
        var id = new AnalysisJobId(guid);

        Assert.AreEqual(guid, id.Value);
        Assert.AreEqual(guid.ToString("D"), id.ToString());
    }

    [TestMethod]
    public void SafeFileName_RejectsTraversal()
    {
        Assert.ThrowsExactly<ArgumentException>(() => new SafeFileName("../secret.txt"));
        Assert.ThrowsExactly<ArgumentException>(() => new SafeFileName("a/b.txt"));
    }

    [TestMethod]
    public void SafeFileName_RejectsReservedNames()
    {
        Assert.ThrowsExactly<ArgumentException>(() => new SafeFileName("CON.txt"));
        Assert.ThrowsExactly<ArgumentException>(() => new SafeFileName("NUL"));
    }

    [TestMethod]
    public void CanonicalHost_LowercasesHost()
    {
        var host = new CanonicalHost("Example.COM");
        Assert.AreEqual("example.com", host.Host);
    }

    [TestMethod]
    public void CandidateScore_StoresReasons()
    {
        var score = new CandidateScore(30, ["MIME match", "URL extension"]);
        Assert.AreEqual(30, score.Points);
        Assert.AreEqual(2, score.Reasons.Count);
    }

    [TestMethod]
    public void Enums_HaveExpectedValues()
    {
        Assert.AreEqual(0, (int)AnalysisState.Created);
        Assert.AreEqual(0, (int)DownloadState.Queued);
        Assert.AreEqual(0, (int)ProtectionStatus.None);
        Assert.AreEqual(7, (int)MediaSourceType.BrowserCapture);
    }
}
