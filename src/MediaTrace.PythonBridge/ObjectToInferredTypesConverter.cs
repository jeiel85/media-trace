using System.Text.Json;
using System.Text.Json.Serialization;

namespace MediaTrace.PythonBridge;

/// <summary>
/// Deserializes JSON scalar values into their natural CLR types (bool, long/double,
/// string, null) instead of <see cref="JsonElement"/>, when the target type is
/// <c>object</c> (e.g. every value inside a <c>Dictionary&lt;string, object?&gt;</c>
/// such as <see cref="MediaTrace.Contracts.WorkerResponse.Result"/>). Without this,
/// System.Text.Json's default behavior boxes every dictionary value as a
/// <see cref="JsonElement"/> - so <c>response.Result["accepted"]</c> would be a
/// <c>JsonElement</c> with <c>ValueKind == True</c>, not a C# <c>bool</c>, breaking
/// straightforward equality checks and casts throughout any code that reads worker
/// responses. Nested JSON objects/arrays are intentionally left as <see cref="JsonElement"/>
/// (cloned, so they remain valid after the reader advances) - callers that need a
/// strongly-typed nested shape (e.g. an <c>AnalysisResultV1</c> payload) call
/// <c>JsonElement.Deserialize&lt;T&gt;()</c> explicitly, which is the idiomatic
/// System.Text.Json pattern for "known scalar shape, ad-hoc nested shape" payloads
/// like this IPC protocol's envelopes.
/// </summary>
public sealed class ObjectToInferredTypesConverter : JsonConverter<object?>
{
    public override object? Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options) =>
        reader.TokenType switch
        {
            JsonTokenType.True => true,
            JsonTokenType.False => false,
            JsonTokenType.Number when reader.TryGetInt64(out long longValue) => longValue,
            JsonTokenType.Number => reader.GetDouble(),
            JsonTokenType.String => reader.GetString(),
            JsonTokenType.Null => null,
            _ => JsonDocument.ParseValue(ref reader).RootElement.Clone(),
        };

    public override void Write(Utf8JsonWriter writer, object? value, JsonSerializerOptions options) =>
        JsonSerializer.Serialize(writer, value, value?.GetType() ?? typeof(object), options);
}
