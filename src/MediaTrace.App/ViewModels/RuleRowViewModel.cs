using System.Text.Json;
using MediaTrace.Persistence.PersistenceModels;

namespace MediaTrace.App.ViewModels;

/// <summary>A display-oriented wrapper around a persisted <see cref="SiteRuleRow"/>.</summary>
public sealed class RuleRowViewModel(SiteRuleRow row)
{
    public string Id => row.Id;

    public string Version => row.Version;

    public int Priority => row.Priority;

    public bool Enabled => row.Enabled;

    public string SourcePath => row.SourcePath;

    public string? ValidationError => row.ValidationError;

    public string LoadedAtUtc => row.LoadedAtUtc;

    public bool HasValidationError => !string.IsNullOrEmpty(ValidationError);

    public IReadOnlyList<string> HostPatterns => ExtractHostPatterns(row.RuleJson);

    public string HostPatternsDisplay => HostPatterns.Count > 0 ? string.Join(", ", HostPatterns) : "-";

    /// <summary>
    /// RuleJson stores the flat rules.reload summary (id/version/priority/hostPatterns/...)
    /// rather than the rule file's full content - hostPatterns has no dedicated site_rules
    /// column, so this is the only place it survives a reload/refresh round trip.
    /// </summary>
    private static IReadOnlyList<string> ExtractHostPatterns(string ruleJson)
    {
        try
        {
            using JsonDocument document = JsonDocument.Parse(ruleJson);
            if (!document.RootElement.TryGetProperty("hostPatterns", out JsonElement hostPatterns) || hostPatterns.ValueKind != JsonValueKind.Array)
                return [];
            return [.. hostPatterns.EnumerateArray().Select(e => e.GetString()).OfType<string>()];
        }
        catch (JsonException)
        {
            return [];
        }
    }
}
