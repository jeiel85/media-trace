using System.Text;
using System.Text.Json;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.PythonBridge.Tests;

/// <summary>
/// Launches the REAL Python worker (via the repo's checked-in .venv, same as a
/// developer machine) and speaks the framed IPC protocol against its actual
/// stdin/stdout - not a mock, not a fixture. This is the strongest available proof
/// that WorkerSupervisor's stdin redirection and WorkerFrameReader/Writer are
/// correctly wired together end-to-end.
/// </summary>
[TestClass]
public sealed class WorkerIpcIntegrationTests
{
    private static string PythonProjectRoot
    {
        get
        {
            // AppContext.BaseDirectory: .../tests/MediaTrace.PythonBridge.Tests/bin/Debug/net10.0-windows/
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
    public async Task StartAsync_RealWorker_RespondsToFramedInitializeOverStdio()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));

        await supervisor.StartAsync(cts.Token);
        try
        {
            Assert.AreEqual(WorkerState.Running, supervisor.State);

            var writer = new WorkerFrameWriter(supervisor.StandardInput);
            var reader = new WorkerFrameReader(supervisor.StandardOutput);

            byte[] requestJson = JsonSerializer.SerializeToUtf8Bytes(new
            {
                protocol = "1.0",
                kind = "request",
                id = "integration-init",
                method = "worker.initialize",
                @params = new
                {
                    supportedProtocolMin = "1.0",
                    supportedProtocolMax = "1.0",
                    hostVersion = "MediaTrace.PythonBridge.Tests",
                    locale = "ko-KR",
                },
            });
            await writer.WriteAsync(requestJson, cts.Token);

            byte[]? responseBytes = await reader.ReadAsync(cts.Token);
            Assert.IsNotNull(responseBytes, "worker closed stdout before responding");

            using JsonDocument response = JsonDocument.Parse(responseBytes);
            JsonElement root = response.RootElement;
            Assert.AreEqual("response", root.GetProperty("kind").GetString());
            Assert.AreEqual("integration-init", root.GetProperty("id").GetString());
            Assert.IsFalse(root.TryGetProperty("error", out JsonElement errorEl) && errorEl.ValueKind != JsonValueKind.Null);

            JsonElement result = root.GetProperty("result");
            Assert.AreEqual("1.0", result.GetProperty("selectedProtocol").GetString());
            Assert.IsTrue(result.TryGetProperty("workerVersion", out _));
            Assert.IsTrue(result.TryGetProperty("capabilities", out JsonElement capabilities));
            Assert.IsTrue(capabilities.GetArrayLength() > 0);
        }
        finally
        {
            await supervisor.ShutdownAsync(cts.Token);
        }
    }

    [TestMethod]
    public async Task StartAsync_RealWorker_HealthCheckRespondsReady()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));

        await supervisor.StartAsync(cts.Token);
        try
        {
            var writer = new WorkerFrameWriter(supervisor.StandardInput);
            var reader = new WorkerFrameReader(supervisor.StandardOutput);

            await SendInitializeAsync(writer, reader, cts.Token);

            byte[] healthRequest = JsonSerializer.SerializeToUtf8Bytes(new
            {
                protocol = "1.0",
                kind = "request",
                id = "integration-health",
                method = "worker.health",
                @params = new { },
            });
            await writer.WriteAsync(healthRequest, cts.Token);

            byte[]? responseBytes = await reader.ReadAsync(cts.Token);
            Assert.IsNotNull(responseBytes);
            using JsonDocument response = JsonDocument.Parse(responseBytes);
            Assert.AreEqual("ready", response.RootElement.GetProperty("result").GetProperty("status").GetString());
        }
        finally
        {
            await supervisor.ShutdownAsync(cts.Token);
        }
    }

    private static async Task SendInitializeAsync(WorkerFrameWriter writer, WorkerFrameReader reader, CancellationToken ct)
    {
        byte[] requestJson = JsonSerializer.SerializeToUtf8Bytes(new
        {
            protocol = "1.0",
            kind = "request",
            id = "init",
            method = "worker.initialize",
            @params = new
            {
                supportedProtocolMin = "1.0",
                supportedProtocolMax = "1.0",
                hostVersion = "MediaTrace.PythonBridge.Tests",
                locale = "ko-KR",
            },
        });
        await writer.WriteAsync(requestJson, ct);
        await reader.ReadAsync(ct);
    }
}
