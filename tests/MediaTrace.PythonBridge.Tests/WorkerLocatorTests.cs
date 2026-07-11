using System;
using System.IO;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

[TestClass]
public sealed class WorkerLocatorTests
{
    [TestMethod]
    public void LocateWorker_PackagedWorkerPresent_ReturnsPackagedExe()
    {
        // The packaged release stages the worker at <app>/worker/MediaTrace.Worker.exe;
        // LocateWorker must find it (this is what makes the portable build actually run,
        // instead of falling through to a system "python" that portable users lack).
        string root = Path.Combine(Path.GetTempPath(), "mt-locate-" + Guid.NewGuid().ToString("N"));
        string workerDir = Path.Combine(root, "worker");
        Directory.CreateDirectory(workerDir);
        string exe = Path.Combine(workerDir, "MediaTrace.Worker.exe");
        File.WriteAllText(exe, "stub");
        try
        {
            var (fileName, arguments) = WorkerSupervisor.LocateWorker(root);
            Assert.AreEqual(exe, fileName);
            Assert.IsNull(arguments);
        }
        finally
        {
            Directory.Delete(root, recursive: true);
        }
    }

    [TestMethod]
    public void LocateWorker_NoWorkerAnywhere_FallsBackToSystemPython()
    {
        string root = Path.Combine(Path.GetTempPath(), "mt-locate-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var (fileName, arguments) = WorkerSupervisor.LocateWorker(root);
            Assert.AreEqual("python", fileName);
            Assert.AreEqual("-m mediatrace_worker", arguments);
        }
        finally
        {
            Directory.Delete(root, recursive: true);
        }
    }
}
