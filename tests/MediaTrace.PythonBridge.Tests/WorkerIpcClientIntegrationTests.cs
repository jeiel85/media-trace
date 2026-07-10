using MediaTrace.Contracts;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

/// <summary>
/// Exercises WorkerIpcClient's request/response correlation and event dispatch against
/// the real Python worker process - the layer ViewModels will actually depend on.
/// </summary>
[TestClass]
public sealed class WorkerIpcClientIntegrationTests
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
    public async Task InitializeThenHealth_ReturnsRealWorkerState()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await supervisor.StartAsync(cts.Token);

        await using var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
        client.Start();

        try
        {
            WorkerHandshakeV1 handshake = await client.InitializeAsync("MediaTrace.PythonBridge.Tests", "ko-KR", cts.Token);
            Assert.AreEqual("1.0", handshake.SelectedProtocol);
            Assert.AreEqual("1.0", client.SelectedProtocol);
            Assert.IsTrue(handshake.Capabilities.Count > 0);

            IDictionary<string, object?> health = await client.SendAsync("worker.health", null, null, cts.Token);
            Assert.AreEqual("ready", health["status"]?.ToString());
        }
        finally
        {
            await supervisor.ShutdownAsync(cts.Token);
        }
    }

    [TestMethod]
    public async Task SendAsync_DownloadStartWithMalformedParams_ThrowsRpc400()
    {
        // download.start was the last mandatory method still unimplemented (RPC-501)
        // when this test was first written in GOAL 8; GOAL 9 wired it up for real
        // (protocol/server.py's _download_start), so malformed/empty params now fail
        // real pydantic validation (RPC-400) instead of the old blanket "not
        // implemented" response - see python/tests/test_server.py's
        // test_server_mandatory_methods_are_recognized for the equivalent worker-side
        // assertion, updated the same way.
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await supervisor.StartAsync(cts.Token);

        await using var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
        client.Start();

        try
        {
            await client.InitializeAsync("MediaTrace.PythonBridge.Tests", "ko-KR", cts.Token);

            WorkerRpcException ex = await Assert.ThrowsExactlyAsync<WorkerRpcException>(
                () => client.SendAsync("download.start", null, null, cts.Token));
            Assert.AreEqual("RPC-400", ex.Code);
        }
        finally
        {
            await supervisor.ShutdownAsync(cts.Token);
        }
    }

    [TestMethod]
    public async Task AnalysisStart_StreamsEventsAndCompletes()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await supervisor.StartAsync(cts.Token);

        await using var client = new WorkerIpcClient(supervisor.StandardInput, supervisor.StandardOutput);
        client.Start();

        var events = new List<WorkerEvent>();
        var completed = new TaskCompletionSource<WorkerEvent>(TaskCreationOptions.RunContinuationsAsynchronously);
        client.EventReceived += (_, evt) =>
        {
            events.Add(evt);
            if (evt.Event is "analysis.completed" or "analysis.failed" or "analysis.cancelled")
                completed.TrySetResult(evt);
        };

        try
        {
            await client.InitializeAsync("MediaTrace.PythonBridge.Tests", "ko-KR", cts.Token);

            string operationId = Guid.NewGuid().ToString("D");
            IDictionary<string, object?> started = await client.SendAsync(
                "analysis.start",
                new Dictionary<string, object?>
                {
                    ["operationId"] = operationId,
                    // A host that will never resolve: proves the whole start -> stream ->
                    // terminal-event pipeline completes even on a failed analysis, without
                    // depending on real network reachability from the test environment.
                    ["pageUrl"] = "https://mediatrace-integration-test.invalid/watch",
                },
                operationId,
                cts.Token);
            Assert.AreEqual(true, started["accepted"]);
            Assert.AreEqual(operationId, started["operationId"]?.ToString());

            WorkerEvent terminal = await completed.Task.WaitAsync(TimeSpan.FromSeconds(20), cts.Token);
            Assert.IsTrue(events.TrueForAll(e => e.OperationId == operationId));
            Assert.IsTrue(events.Select(e => e.Sequence).SequenceEqual(events.Select(e => e.Sequence).OrderBy(s => s)));
            Assert.IsTrue(terminal.Payload.ContainsKey("state"));
        }
        finally
        {
            await supervisor.ShutdownAsync(cts.Token);
        }
    }
}
