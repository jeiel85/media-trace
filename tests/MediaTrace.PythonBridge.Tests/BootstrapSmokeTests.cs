using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

[TestClass]
public sealed class BootstrapSmokeTests
{
    [TestMethod]
    public void ProjectLoads() => Assert.IsNotNull(GetType());

    [TestMethod]
    public void LocateWorker_WithNonExistentRoot_FallsBackToSystemPython()
    {
        var (fileName, arguments) = WorkerSupervisor.LocateWorker(@"C:\nonexistent\path");
        Assert.AreEqual("python", fileName);
        Assert.AreEqual("-m mediatrace_worker", arguments);
    }

    [TestMethod]
    public void WorkerState_DefaultIsNotStarted()
    {
        using var supervisor = new WorkerSupervisor(@"C:\nonexistent");
        Assert.AreEqual(WorkerState.NotStarted, supervisor.State);
    }
}
