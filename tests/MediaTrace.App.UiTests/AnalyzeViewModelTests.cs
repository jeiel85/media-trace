using MediaTrace.App.Services;
using MediaTrace.App.ViewModels;
using MediaTrace.PythonBridge;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.App.UiTests;

[TestClass]
public sealed class AnalyzeViewModelTests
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

    private static AnalyzeViewModel MakeViewModel() =>
        new(new WorkerConnection(new NeverStartedWorkerSupervisor(), "MediaTrace.App.UiTests"));

    [TestMethod]
    public void StartAnalysisCommand_BlankPageUrl_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Assert.IsFalse(vm.StartAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public void StartAnalysisCommand_NonBlankPageUrl_CanExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        vm.PageUrl = "https://example.invalid/watch";
        Assert.IsTrue(vm.StartAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public void CancelAnalysisCommand_NotAnalyzing_CannotExecute()
    {
        AnalyzeViewModel vm = MakeViewModel();
        Assert.IsFalse(vm.CancelAnalysisCommand.CanExecute(null));
    }

    [TestMethod]
    public async Task StartAnalysisAsync_UnreachableHost_EndsInFailedStateWithErrorMessage()
    {
        if (!RealWorkerIsAvailable)
        {
            Assert.Inconclusive("Real worker .venv is not present in this environment.");
            return;
        }

        using var supervisor = new WorkerSupervisor(PythonProjectRoot);
        await using var connection = new WorkerConnection(supervisor, "MediaTrace.App.UiTests");
        var vm = new AnalyzeViewModel(connection)
        {
            // Same unresolvable host the PythonBridge integration tests use - proven to
            // drive a full start -> stream -> terminal-event pipeline without depending
            // on real network reachability from the test environment.
            PageUrl = "https://mediatrace-integration-test.invalid/watch",
        };

        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30));
        await vm.StartAnalysisCommand.ExecuteAsync(null).WaitAsync(cts.Token);

        Assert.IsFalse(vm.IsAnalyzing);
        Assert.AreEqual(0, vm.Candidates.Count);
        Assert.IsFalse(string.IsNullOrWhiteSpace(vm.ErrorMessage));
    }

    private sealed class NeverStartedWorkerSupervisor : IWorkerSupervisor
    {
        public WorkerState State => WorkerState.NotStarted;

        public Stream StandardInput => throw new InvalidOperationException("not started");

        public Stream StandardOutput => throw new InvalidOperationException("not started");

        public Task<WorkerProcess> StartAsync(CancellationToken ct) =>
            throw new InvalidOperationException("not expected to be started by this test");

        public Task ShutdownAsync(CancellationToken ct) => Task.CompletedTask;
    }
}
