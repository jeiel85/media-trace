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

    [TestMethod]
    public void BuildStartInfo_PinsLocalAppDataToHostKnownFolder()
    {
        // Regression: the worker's leases_root() reads LOCALAPPDATA (env var) while the
        // host's LeaseManager default root uses the known-folder API. BuildStartInfo must
        // pin the child's LOCALAPPDATA to the host's resolved known-folder value so both
        // derive the identical %LOCALAPPDATA%\MediaTrace\leases root and the job-directory
        // lease does not fail closed with SEC-001 when the two mechanisms disagree.
        var psi = WorkerSupervisor.BuildStartInfo("python", "-m mediatrace_worker", @"C:\work");

        Assert.AreEqual(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            psi.EnvironmentVariables["LOCALAPPDATA"]);
        Assert.IsFalse(psi.UseShellExecute);
        Assert.IsTrue(psi.RedirectStandardInput);
        Assert.IsTrue(psi.RedirectStandardOutput);
        Assert.AreEqual(@"C:\work", psi.WorkingDirectory);
    }
}
