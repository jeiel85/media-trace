using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record AppErrorV1
{
    [JsonPropertyName("contractVersion")]
    [JsonRequired]
    public int ContractVersion { get; init; } = 1;

    [JsonPropertyName("code")]
    [JsonRequired]
    public string Code { get; init; } = default!;

    [JsonPropertyName("severity")]
    [JsonRequired]
    public ErrorSeverity Severity { get; init; }

    [JsonPropertyName("userMessageKey")]
    [JsonRequired]
    public string UserMessageKey { get; init; } = default!;

    [JsonPropertyName("safeTechnicalMessage")]
    [JsonRequired]
    public string SafeTechnicalMessage { get; init; } = default!;

    [JsonPropertyName("isRetryable")]
    [JsonRequired]
    public bool IsRetryable { get; init; }

    [JsonPropertyName("recommendedAction")]
    [JsonRequired]
    public RecommendedAction RecommendedAction { get; init; }

    [JsonPropertyName("safeContext")]
    [JsonRequired]
    public IReadOnlyDictionary<string, string> SafeContext { get; init; } = new Dictionary<string, string>();
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum ErrorSeverity
{
    Information,
    Warning,
    Error,
    Fatal
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum RecommendedAction
{
    None,
    Retry,
    Reanalyze,
    OpenBrowser,
    RepairToolchain,
    ChooseOutput,
    ReviewSettings,
    ExportDiagnostics,
    RestartApplication
}
