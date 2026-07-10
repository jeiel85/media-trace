# 04. Analysis Pipeline

## 1. Pipeline stages

```text
Validate URL
  → declarative/site-plugin preflight
  → yt-dlp Python API probe
  → Streamlink Python API probe
  → bounded static HTTP/HTML/JSON analysis
  → headed Playwright analysis when required
  → candidate fingerprint + deterministic merge
  → HLS/DASH inspection
  → protected-media policy
  → host-side immutable snapshot
```

Each stage returns candidates, protection signals, safe diagnostics, provenance and timing. Stages do not persist directly.

## 2. Why two extractor engines

`yt-dlp` is the broad primary extractor. `Streamlink` is retained as an independent implementation for live streams and sites where its plugin model performs better. Their outputs are normalized and merged; one is not treated as a subprocess wrapper around the other.

## 3. yt-dlp adapter

The worker uses `yt_dlp.YoutubeDL` with application-owned options:

- `download=False` for probe;
- ignore user configuration and netrc unless an explicit protected lease is supplied;
- playlist disabled by default;
- quiet custom logger routed through redaction;
- progress hooks converted to typed worker events;
- `sanitize_info` before mapping;
- no yt-dlp object crosses IPC.

The adapter records version, extractor key, webpage URL, formats, subtitles and expected request context. Unknown keys remain in a bounded redacted diagnostic map only.

## 4. Streamlink adapter

The worker creates an isolated `Streamlink` session per operation, applies approved headers/cookies through secret leases, resolves streams and maps HLS/DASH/direct streams into the common candidate model. Plugin exceptions are recoverable unless cancellation or protected-media policy applies.

## 5. Static analyzer

- HTTPX async client with explicit redirects, timeout, decompression and byte limits;
- selectolax DOM parsing;
- JSON-LD `VideoObject` parsing;
- bounded extraction of known initial-state script blocks;
- JMESPath only for declarative rules;
- content-type sniffing and final-URL resolution;
- no JavaScript execution.

## 6. Browser analyzer

Playwright Python observes requests, responses, frames, popups, downloads, media elements, EME and encrypted events. Browser analysis may be interactive but remains bounded by a user-visible session and operation deadline.

## 7. Candidate fusion

Candidate fingerprint inputs, in order:

1. canonical manifest/media URL with secret query components removed;
2. origin host and normalized path;
3. media type and representation identifiers;
4. codec/resolution/bandwidth tuple;
5. engine-specific stable ID when available.

Merged candidates preserve every evidence source. Conflicting properties become explicit alternatives; they are never silently overwritten.

## 8. Protection decision

Any positive signal from HLS keys, DASH ContentProtection, EME API instrumentation, media encrypted events or license-like traffic makes the candidate ineligible. The host performs the final fail-closed decision even when the worker already marks it protected.

## 9. Limits

Defaults are defined in `24-frozen-defaults.md`. All limits are sent in `worker.initialize`; the worker may choose stricter limits but not looser ones.
