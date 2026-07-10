# 35. Python Adapter Implementation Blueprint

This document is the coding handoff for GOAL 4 through GOAL 9. It identifies the open-source API used by each adapter, the MediaTrace-owned policy around it and the tests required before enabling the capability.

## 1. Common adapter contract

Every analyzer receives an immutable `AnalyzerContext` and yields normalized evidence. Third-party objects never cross the worker protocol.

```python
class Analyzer(Protocol):
    id: str

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]: ...
```

Shared responsibilities implemented once:

- operation cancellation and timeout;
- secret-lease resolution;
- URL/header/text redaction;
- bounded output and evidence count;
- engine timing/provenance;
- typed exception mapping;
- protection-signal escalation;
- deterministic candidate fingerprinting.

## 2. yt-dlp adapter

### Reused capability

- mature site extractor registry;
- format, subtitle and metadata enumeration;
- signed request/context handling;
- HLS/DASH/direct downloads;
- progress hooks and post-processing.

### Integration shape

Use `yt_dlp.YoutubeDL` directly, not CLI JSON parsing. Construct options in application code and explicitly disable machine/user configuration influence.

```python
options = {
    "skip_download": True,
    "noplaylist": True,
    "ignoreconfig": True,
    "quiet": True,
    "no_warnings": False,
    "logger": RedactingYtDlpLogger(event_sink),
    "progress_hooks": [progress_hook],
}

with yt_dlp.YoutubeDL(options) as ydl:
    raw = await asyncio.to_thread(ydl.extract_info, page_url, download=False)
    safe = ydl.sanitize_info(raw)
```

The production adapter must verify actual option behavior against the locked release. It maps only approved fields into Pydantic models. Raw dictionaries are bounded, redacted and discarded after mapping.

### Error policy

- unsupported/recoverable extractor error → emit typed failure and continue to Streamlink/static analysis;
- cancellation → terminal cancelled;
- detected DRM/protected media → emit protection signal and stop download planning for that candidate;
- unexpected internal error → fail this engine, not the whole pipeline, unless worker integrity is compromised.

### EJS

Private v1 excludes `yt-dlp-ejs` and Deno. A future need requires a new ADR and separate security review.

## 3. Streamlink adapter

### Reused capability

- independent plugin ecosystem;
- live-stream resolution;
- stream quality enumeration;
- HLS/DASH stream abstractions;
- recording/progress behavior.

### Integration shape

```python
session = streamlink.Streamlink()
session.set_option("http-headers", approved_headers)
streams = await asyncio.to_thread(session.streams, page_url)
```

Create one session per operation. Do not mutate process-global Streamlink options. Map stream objects to the common candidate model and retain plugin name/version as provenance.

## 4. Controlled HTTP and static analysis

### Reused capability

- HTTPX async streaming, redirects, proxies and HTTP/2;
- truststore-backed Windows certificate validation;
- Brotli/Zstandard response decoding through installed HTTPX extras;
- selectolax Lexbor HTML parsing;
- lxml fallback for documents selectolax rejects;
- ijson incremental parsing for large JSON;
- JMESPath for declarative JSON rules.

### Required bounds

- scheme allowlist: HTTP/HTTPS;
- redirect count and final-host recording;
- connect/read/write/pool timeouts;
- compressed and decompressed byte limits;
- content-type allowlist plus conservative sniffing;
- no automatic credential forwarding across origin changes;
- no file/data/javascript/blob root URLs;
- parser depth/item/candidate limits.

The response body is streamed into a bounded buffer or ijson pipeline. A parser never receives an unbounded `read()` from an untrusted response.

## 5. HLS adapter

Use `m3u8.loads(text, uri=base_uri)` for syntax/model parsing. MediaTrace code maps:

- master/media playlists;
- variants, bandwidth, codecs and resolution;
- audio/subtitle groups;
- live/VOD/endlist state;
- init/media segment patterns;
- discontinuities and byte ranges.

Any `EXT-X-KEY` or session-key declaration is a protection signal. The worker records the safe method/key-format metadata but never fetches the key URI.

## 6. DASH adapter

Use a hardened XML parser with:

- input byte limit;
- DTD/entity/network resolution disabled;
- `huge_tree=False`;
- namespace-aware element iteration;
- element/attribute/depth limits;
- `isodate` for ISO-8601 durations.

Map MPD type, periods, adaptation sets, representations, codecs, bandwidth, dimensions, frame rate, language, roles, subtitle types and segment addressing. Any `ContentProtection` element marks the candidate protected before URL template expansion or transfer planning.

## 7. Playwright browser analyzer

Use `playwright.async_api` and a MediaTrace-owned persistent Chromium profile.

```python
context = await playwright.chromium.launch_persistent_context(
    user_data_dir=profile_path,
    headless=not request.headed,
    downloads_path=download_staging_path,
)
```

Attach listeners before navigation for page/popup/frame/request/response/download/crash/close evidence. Inject a small init script only for protection/media observation owned by the product; do not inject stealth or fingerprint-spoofing scripts.

Browser evidence includes:

- request/response URL, method, resource type and safe headers;
- frame/page provenance;
- media element current source/source children;
- MSE/blob evidence without treating blob URLs as downloadable resources;
- EME API use, `encrypted` events and recognizable license traffic;
- user-triggered playback/rescan timestamps.

## 8. Candidate fusion

Use deterministic identifiers first: normalized safe URL, manifest identity, engine format ID, codecs, resolution and track group. RapidFuzz is used only as a secondary title/label similarity feature; it must never merge two candidates solely because titles are similar.

Every merged candidate preserves all engine evidence and records the exact merge rule. Scores are explainable weighted features, not an opaque ML model.

## 9. Download engine selection

| Source/requirement | Preferred engine | Fallback |
|---|---|---|
| direct file with proven range semantics | HTTPX downloader | yt-dlp |
| site extractor requiring cookies/signatures | yt-dlp API | browser reanalysis then yt-dlp |
| live stream resolved by Streamlink plugin | Streamlink API | FFmpeg when plan is explicit |
| ordinary HLS/DASH | yt-dlp or Streamlink according to evidence | FFmpeg |
| separate compatible audio/video | selected transfer engine + FFmpeg stream copy | fail with explanation |
| protected/encrypted | none | blocked |

The engine selector returns both decision and reasons. External tool arguments are built from typed fields; no shell string or user-supplied free-form flags exist.

## 10. FFmpeg/FFprobe runner

Use `asyncio.create_subprocess_exec` with a host-verified absolute executable path. Capture bounded stdout/stderr, parse machine-readable progress and terminate owned children on cancellation. Successful transfer is not completion until FFprobe validates expected streams, duration/container readability and non-zero media content.

## 11. Adapter test matrix

Each adapter must have:

- happy-path synthetic fixture;
- malformed/truncated/oversized input;
- cancellation and timeout;
- secret redaction canary;
- dependency-version assertion;
- protected-media regression where applicable;
- mapping contract snapshot;
- fallback behavior test;
- packaged-worker smoke test for dynamic imports.

Real-site tests are opt-in compatibility checks and never replace local fixtures.

## v4.0 mandatory adapter rules

- Import yt-dlp only after `YTDLP_NO_PLUGINS=1`; assert zero external plugin modules in self-test.
- Create HTTPX clients with `trust_env=False` and manual redirects.
- Apply `NetworkTargetPolicy` before each request, after each DNS resolution and redirect, and to every nested media URL.
- Treat `EXT-X-KEY:METHOD=NONE` as key-state reset; block unknown/non-NONE encryption without fetching keys.
- Browser contexts use the secure option builder and ephemeral profile by default.
- FFmpeg sees only rewritten/validated manifests and generated protocol allowlists.
