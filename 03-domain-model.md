# 03. Domain Model

## 1. Aggregate boundaries

- `AnalysisJob`: lifecycle and immutable final analysis snapshot.
- `MediaCandidate`: discovered media source and evidence.
- `DownloadPlan`: immutable execution contract.
- `DownloadJob`: mutable execution state referencing one plan.
- `BrowserProfile`: metadata for a MediaTrace-owned persistent browser profile.
- `SiteRule`: declarative host-specific assistance.

## 2. Core identifiers

Use strongly typed GUID wrappers serialized as lowercase canonical strings.

```csharp
public readonly record struct AnalysisJobId(Guid Value);
public readonly record struct CandidateId(Guid Value);
public readonly record struct DownloadPlanId(Guid Value);
public readonly record struct DownloadJobId(Guid Value);
public readonly record struct BrowserProfileId(Guid Value);
```

IDs are generated in the application layer. Empty GUIDs are rejected by constructors.

## 3. Analysis state machine

```text
Created
  → Validating
  → Probing
  → StaticInspecting
  → BrowserInspecting
  → Ranking
  → ManifestInspecting
  → Completed

Any active state → Failed
Any active state → Cancelled
Any active state → ProtectedMediaDetected
Process exit/restart → Interrupted
```

Terminal states are immutable. A retry creates a new job linked by `RetryOfAnalysisJobId`; it does not reset the old job.

## 4. Download state machine

```text
Queued → Preparing → ResolvingFreshSource → Downloading
      → PostProcessing → Validating → Completed

Active → Paused        # only when engine supports safe resume
Active → Failed
Active → Cancelled
App restart during active → Interrupted
Interrupted → Queued   # explicit resume/retry action
Failed → Queued        # creates a new attempt record
```

## 5. MediaCandidate

```csharp
public sealed record MediaCandidate(
    CandidateId Id,
    SensitiveUriReference RequestUri,
    RedactedUri DisplayUri,
    MediaSourceType SourceType,
    string? ContentType,
    long? ContentLength,
    Uri? Referrer,
    string? FrameOrigin,
    bool RequiresSession,
    ProtectionStatus Protection,
    CandidateScore Score,
    IReadOnlyList<EvidenceItem> Evidence,
    IReadOnlyList<MediaFormat> Formats,
    IReadOnlyList<SubtitleTrack> Subtitles,
    DateTimeOffset ObservedAtUtc);
```

### Invariants

- `RequestUri` resolves to an absolute HTTP/HTTPS URI only through a short-lived secret lease.
- Persisted contracts contain the redacted display URI and optional secret-reference ID, never a raw signed media URI.
- `Protection != None` makes `IsDownloadEligible == false`.
- Candidate score is computed, never directly set by UI.
- Evidence is append-only before the final snapshot.

## 6. Protection model

```csharp
public enum ProtectionStatus
{
    None,
    SuspectedEncrypted,
    HlsKeyDeclared,
    DashContentProtection,
    EmeApiObserved,
    EncryptedMediaEventObserved,
    LicenseRequestObserved,
    UnknownProtected
}
```

Any non-`None` value blocks planning. The app may display metadata but cannot produce a `DownloadPlan`.

## 7. Evidence model

```csharp
public sealed record EvidenceItem(
    EvidenceKind Kind,
    string Summary,
    int Weight,
    string? SafeDetail,
    DateTimeOffset ObservedAtUtc);
```

Examples:

- response MIME `application/vnd.apple.mpegurl`: +30
- URL extension `.m3u8`: +25
- matches current `video.currentSrc`: +40
- master playlist with variants: +25
- duration greater than 60 seconds: +10
- ad-domain rule match: -50
- tiny media under one megabyte: -20

Weights are centrally configured and persisted in the final result so later configuration changes do not alter historical explanations.

## 8. MediaFormat

```csharp
public sealed record MediaFormat(
    string FormatKey,
    TrackKind TrackKind,
    string? Container,
    string? VideoCodec,
    string? AudioCodec,
    int? Width,
    int? Height,
    decimal? FramesPerSecond,
    long? Bitrate,
    long? EstimatedSizeBytes,
    string? Language,
    bool IsDefault,
    bool IsForced,
    Uri? DirectUri,
    string? ExtractorFormatId,
    IReadOnlyDictionary<string, string> SafeAttributes);
```

`FormatKey` must be stable inside one analysis result. It does not need to survive reanalysis of the page.

## 9. Header and cookie references

Raw headers are never part of normal domain display objects.

```csharp
public sealed record RequestContextReference(
    SecretReferenceId SecretReferenceId,
    IReadOnlyList<string> RequiredHeaderNames,
    BrowserProfileId? BrowserProfileId,
    DateTimeOffset? ExpiresAtUtc);
```

The security infrastructure resolves a reference to a short-lived `RequestContextLease` only while preparing or running a job.

## 10. DownloadPlan

```csharp
public sealed record DownloadPlan(
    DownloadPlanId Id,
    AnalysisJobId AnalysisJobId,
    CandidateId CandidateId,
    SensitivePageReference SourcePage,
    DownloadEngineKind Engine,
    IReadOnlyList<SelectedTrack> Tracks,
    OutputPlan Output,
    PostProcessPlan PostProcess,
    RequestContextReference? RequestContext,
    FreshSourcePolicy FreshSourcePolicy,
    ToolVersionSnapshot ToolVersions,
    DateTimeOffset CreatedAtUtc,
    string PlanHash);
```

`PlanHash` is SHA-256 over RFC 8785-style canonical UTF-8 JSON excluding the `planHash` member itself. Property ordering, number formatting, and null handling are fixed by `ICanonicalJsonSerializer`; a download worker verifies the hash before every attempt.

## 11. OutputPlan invariants

- Output root must be an existing or creatable user-selected directory.
- Relative filename cannot contain directory traversal.
- Absolute path is computed only at queue time.
- Reserved Windows device names are escaped.
- Final extension is derived from selected container, not trusted from title.
- Collision policy is one of `Rename`, `OverwriteAfterConfirmation`, or `Skip`; default `Rename`.

## 12. Value objects

Required value objects:

- `SafeFileName`
- `CanonicalHost`
- `ToolVersion`
- `ByteSize`
- `DurationValue`
- `CandidateScore`
- `RedactedUri`
- `SensitiveUriReference`
- `SensitivePageReference`
- `Sha256Digest`
- `UtcTimestamp`

## 13. Serialized snapshots

Domain entities are not serialized directly. `MediaTrace.Contracts` exposes versioned DTOs:

```text
AnalysisResultV1
DownloadPlanV1
DiagnosticPackageManifestV1
SiteRuleV1
ToolchainLockV1
```

Unknown JSON fields must be ignored for forward compatibility. Required fields are validated before domain conversion.


## 13. Host plan versus worker execution request

`DownloadPlan` is host-owned and may contain the final destination. The Python worker never receives this object directly. The host derives `WorkerExecutionRequestV1`, which contains only a short-lived job-directory lease, an opaque temporary relative filename, engine selection, limits and secret lease descriptors. The trusted host validates the completed artifact and performs the final move.

```csharp
public sealed record FreshSourcePolicy(bool ResolveBeforeAttempt, int RefreshWhenExpiresWithinSeconds);
```
