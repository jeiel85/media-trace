using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

public sealed record WorkerHandshakeV1
{
    [JsonPropertyName("schemaVersion")]
    [JsonRequired]
    public int SchemaVersion { get; init; } = 2;

    [JsonPropertyName("selectedProtocol")]
    [JsonRequired]
    public string SelectedProtocol { get; init; } = default!;

    [JsonPropertyName("workerVersion")]
    [JsonRequired]
    public string WorkerVersion { get; init; } = default!;

    [JsonPropertyName("pythonVersion")]
    [JsonRequired]
    public string PythonVersion { get; init; } = default!;

    [JsonPropertyName("packageMetadataSha256")]
    [JsonRequired]
    public string PackageMetadataSha256 { get; init; } = default!;

    [JsonPropertyName("capabilities")]
    [JsonRequired]
    public IReadOnlyList<string> Capabilities { get; init; } = [];

    [JsonPropertyName("adapters")]
    [JsonRequired]
    public IReadOnlyList<string> Adapters { get; init; } = [];

    [JsonPropertyName("tools")]
    [JsonRequired]
    public IReadOnlyList<Dictionary<string, object?>> Tools { get; init; } = [];
}
