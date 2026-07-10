namespace MediaTrace.Domain.StateMachines;

public enum DownloadState
{
    Queued,
    Preparing,
    ResolvingFreshSource,
    Downloading,
    PostProcessing,
    Validating,
    Completed,
    Paused,
    Failed,
    Cancelled,
    Interrupted
}
