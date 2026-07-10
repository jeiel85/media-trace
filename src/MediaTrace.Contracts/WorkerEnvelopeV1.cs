using System.Text.Json;
using System.Text.Json.Serialization;

namespace MediaTrace.Contracts;

[JsonConverter(typeof(WorkerEnvelopeJsonConverter))]
public abstract record WorkerEnvelope
{
    [JsonPropertyName("protocol")]
    [JsonRequired]
    public string Protocol { get; init; } = default!;

    [JsonPropertyName("kind")]
    [JsonRequired]
    public WorkerMessageKind Kind { get; init; }
}

public sealed record WorkerRequest : WorkerEnvelope
{
    [JsonPropertyName("id")]
    [JsonRequired]
    public string Id { get; init; } = default!;

    [JsonPropertyName("method")]
    [JsonRequired]
    public string Method { get; init; } = default!;

    [JsonPropertyName("operationId")]
    public string? OperationId { get; init; }

    [JsonPropertyName("params")]
    [JsonRequired]
    public IDictionary<string, object?> Params { get; init; } = new Dictionary<string, object?>();
}

public sealed record WorkerResponse : WorkerEnvelope
{
    [JsonPropertyName("id")]
    [JsonRequired]
    public string Id { get; init; } = default!;

    [JsonPropertyName("result")]
    public IDictionary<string, object?>? Result { get; init; }

    [JsonPropertyName("error")]
    public IDictionary<string, object?>? Error { get; init; }
}

public sealed record WorkerEvent : WorkerEnvelope
{
    [JsonPropertyName("event")]
    [JsonRequired]
    public string Event { get; init; } = default!;

    [JsonPropertyName("operationId")]
    [JsonRequired]
    public string OperationId { get; init; } = default!;

    [JsonPropertyName("sequence")]
    [JsonRequired]
    public long Sequence { get; init; }

    [JsonPropertyName("payload")]
    [JsonRequired]
    public IDictionary<string, object?> Payload { get; init; } = new Dictionary<string, object?>();
}

public sealed record WorkerCancel : WorkerEnvelope
{
    [JsonPropertyName("operationId")]
    [JsonRequired]
    public string OperationId { get; init; } = default!;

    [JsonPropertyName("reason")]
    public string? Reason { get; init; }
}

[JsonConverter(typeof(JsonStringEnumConverter))]
public enum WorkerMessageKind
{
    [JsonStringEnumMemberName("request")]
    Request,
    [JsonStringEnumMemberName("response")]
    Response,
    [JsonStringEnumMemberName("event")]
    Event,
    [JsonStringEnumMemberName("cancel")]
    Cancel
}

public sealed class WorkerEnvelopeJsonConverter : JsonConverter<WorkerEnvelope>
{
    public override WorkerEnvelope? Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        var doc = JsonDocument.ParseValue(ref reader);
        if (!doc.RootElement.TryGetProperty("kind", out var kindElement))
            return null;

        var kind = kindElement.GetString();
        var raw = doc.RootElement.GetRawText();

        return kind switch
        {
            "request" => JsonSerializer.Deserialize<WorkerRequest>(raw, options),
            "response" => JsonSerializer.Deserialize<WorkerResponse>(raw, options),
            "event" => JsonSerializer.Deserialize<WorkerEvent>(raw, options),
            "cancel" => JsonSerializer.Deserialize<WorkerCancel>(raw, options),
            _ => null
        };
    }

    public override void Write(Utf8JsonWriter writer, WorkerEnvelope value, JsonSerializerOptions options)
    {
        JsonSerializer.Serialize(writer, value, value.GetType(), options);
    }
}
