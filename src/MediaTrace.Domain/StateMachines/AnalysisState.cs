namespace MediaTrace.Domain.StateMachines;

public enum AnalysisState
{
    Created,
    Validating,
    Probing,
    StaticInspecting,
    BrowserInspecting,
    Ranking,
    ManifestInspecting,
    Completed,
    Failed,
    Cancelled,
    ProtectedMediaDetected,
    Interrupted
}
