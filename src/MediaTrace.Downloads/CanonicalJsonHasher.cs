using System.Security.Cryptography;
using System.Text.Json;
using MediaTrace.Contracts;

namespace MediaTrace.Downloads;

/// <summary>
/// Computes <see cref="DownloadPlanV1.PlanHash"/>: SHA-256 over the plan's canonical
/// JSON representation (object keys sorted ordinally, no insignificant whitespace),
/// excluding the <c>planHash</c> member itself (03-domain-model.md section 10). This
/// DTO has no floating-point fields, so a full RFC 8785 number-formatting
/// implementation is unnecessary here - deterministic key ordering plus
/// System.Text.Json's own scalar serialization (already stable/correct) is enough for
/// byte-for-byte reproducibility across repeated calls with the same plan.
/// </summary>
public static class CanonicalJsonHasher
{
    /// <summary>Computes the lowercase hex SHA-256 digest to assign as the plan's <c>PlanHash</c>.</summary>
    public static string ComputePlanHash(DownloadPlanV1 plan)
    {
        DownloadPlanV1 withoutHash = plan with { PlanHash = string.Empty };
        using JsonDocument document = JsonSerializer.SerializeToDocument(withoutHash);

        using var buffer = new MemoryStream();
        using (var writer = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = false }))
        {
            WriteCanonical(writer, document.RootElement, topLevelSkipKey: "planHash");
        }

        byte[] hash = SHA256.HashData(buffer.ToArray());
        return Convert.ToHexStringLower(hash);
    }

    private static void WriteCanonical(Utf8JsonWriter writer, JsonElement element, string? topLevelSkipKey = null)
    {
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (JsonProperty property in element.EnumerateObject().OrderBy(p => p.Name, StringComparer.Ordinal))
                {
                    if (property.Name == topLevelSkipKey)
                        continue;
                    writer.WritePropertyName(property.Name);
                    WriteCanonical(writer, property.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (JsonElement item in element.EnumerateArray())
                    WriteCanonical(writer, item);
                writer.WriteEndArray();
                break;
            default:
                element.WriteTo(writer);
                break;
        }
    }
}
