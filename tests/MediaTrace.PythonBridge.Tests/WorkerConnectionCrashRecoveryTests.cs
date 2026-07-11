using System.Diagnostics;

using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

/// <summary>
/// MT-122 (15-implementation-backlog.md): proves a real worker-process crash recycles
/// cleanly on the next <see cref="WorkerConnection.EnsureConnectedAsync"/> call, rather
/// than forever handing out a client whose read loop already exited
/// (NFR-022: a worker crash must not terminate the WPF host).
/// </summary>
[TestClass]
public sealed class WorkerConnectionCrashRecoveryTests
{
    private static string PythonProjectRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MediaTrace.slnx")))
                dir = dir.Parent;
            if (dir is null)
                throw new InvalidOperationException("Could not locate repo root from test base directory.");
            return Path.Combine(dir.FullName, "python");
        }
    }

    private static bool RealWorkerIsAvailable =>
        File.Exists(Path.Combine(PythonProjectRoot, ".venv", "Scripts", "mediatrace-worker.exe"));

    [TestMethod]
    public async Task EnsureConnectedAsync_AfterProcessKilled_RecyclesAndServesFreshRequests()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(60));

        // Start the supervisor directly first (rather than letting WorkerConnection do
        // it) purely to capture the real OS process id WorkerProcess.ProcessId reports -
        // WorkerConnection then sees the supervisor already Running and reuses it as-is.
        var supervisor = new WorkerSupervisor(PythonProjectRoot);
        WorkerProcess started = await supervisor.StartAsync(cts.Token);

        await using var connection = new WorkerConnection(supervisor, "MediaTrace.PythonBridge.Tests");
        WorkerIpcClient firstClient = await connection.EnsureConnectedAsync(cts.Token);
        var healthBefore = await firstClient.SendAsync("worker.health", null, null, cts.Token);
        Assert.AreEqual("ready", healthBefore["status"]);

        var readLoopFaulted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        firstClient.ReadLoopFaulted += (_, _) => readLoopFaulted.TrySetResult();

        // Kill the real OS process out from under the client - simulates a genuine
        // worker crash (unhandled exception, OOM-kill, etc.), not an intentional
        // shutdown, so ReadLoopFaulted must fire (DisposeAsync's own cancellation path
        // deliberately does not raise it).
        Process.GetProcessById(started.ProcessId).Kill(entireProcessTree: true);
        await readLoopFaulted.Task.WaitAsync(TimeSpan.FromSeconds(10), cts.Token);

        // A request against the now-dead client must fail promptly, not hang forever -
        // writing to the killed process's closed stdin pipe fails immediately with a
        // broken-pipe IOException (faster and cleaner than waiting for a response that
        // will never arrive).
        await Assert.ThrowsExactlyAsync<IOException>(async () =>
            await firstClient.SendAsync("worker.health", null, null, cts.Token).WaitAsync(TimeSpan.FromSeconds(5), cts.Token));

        WorkerIpcClient secondClient = await connection.EnsureConnectedAsync(cts.Token);
        Assert.AreNotSame(firstClient, secondClient, "a faulted client must be recycled, not reused");

        var healthAfter = await secondClient.SendAsync("worker.health", null, null, cts.Token);
        Assert.AreEqual("ready", healthAfter["status"]);
    }
}
