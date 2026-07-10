# 01. Requirements

## 1. Scope rule

MUST requirements are release-blocking. SHOULD requirements require an ADR waiver when omitted. Open-source reuse does not relax security or protected-media policy.

## URL and job creation

| ID | Requirement |
|---|---|
| FR-001 | The app MUST accept one HTTP/HTTPS page URL per analysis job. |
| FR-002 | The app MUST reject file:, javascript:, data:, and blob: as user-entered root URLs. |
| FR-003 | The app MUST normalize Unicode host names for display while retaining the original URL. |
| FR-004 | The app MUST preserve the original page URL as the job immutable source. |
| FR-005 | The app SHOULD support clipboard auto-detection without reading clipboard history in the background. |

## Analysis orchestration

| ID | Requirement |
|---|---|
| FR-010 | The analysis pipeline MUST run URL validation → rule preflight → yt-dlp API → Streamlink API → static analysis → browser analysis → candidate fusion → manifest inspection, while allowing policy-approved early completion. |
| FR-011 | A successful earlier stage MAY skip later expensive stages when confidence exceeds the configured threshold and browser analysis is not forced. |
| FR-012 | The user MUST be able to force headed browser analysis. |
| FR-013 | Every stage MUST emit typed start, progress, evidence, completion, failure and cancellation events. |
| FR-014 | Analysis MUST support cancellation without leaving worker tasks, child tools or browser profiles locked. |
| FR-015 | Analysis MUST never mutate the user default browser profile. |

## Open-source extractors

| ID | Requirement |
|---|---|
| FR-020 | yt-dlp MUST be embedded through its Python API with application-owned options; machine-global yt-dlp configuration MUST NOT be loaded. |
| FR-021 | yt-dlp probe mode MUST use download=false extraction and record the library version, extractor name and normalized metadata. |
| FR-022 | Playlist expansion MUST be disabled by default. |
| FR-023 | yt-dlp warnings and failures MUST be mapped to typed, redacted worker errors. |
| FR-024 | yt-dlp failure MUST fall through unless the operation is cancelled or protected-media policy blocks the candidate. |
| FR-025 | Streamlink MUST be attempted as an independent live-stream and plugin fallback and its results MUST be normalized to the same candidate model. |
| FR-026 | The analysis result MUST identify which open-source engine produced each evidence item. |

## Static analysis

| ID | Requirement |
|---|---|
| FR-030 | Static analysis MUST inspect video/source tags, Open Graph video tags, JSON-LD, common initial-state blocks and absolute or relative media URLs. |
| FR-031 | Static analysis MUST inspect bounded JSON payloads obtained through the controlled request pipeline. |
| FR-032 | Relative URLs MUST resolve against the final response URL after redirects. |
| FR-033 | Static HTML, JSON and decompressed-body parsing MUST enforce byte, depth and item limits. |
| FR-034 | Declarative extraction rules MAY use CSS selectors and JMESPath expressions but MUST NOT execute arbitrary code. |

## Browser analysis

| ID | Requirement |
|---|---|
| FR-040 | Browser analysis MUST use Playwright Python with a MediaTrace-owned persistent Chromium profile. |
| FR-041 | Browser analysis MUST support a headed login/manual playback mode. |
| FR-042 | The worker MUST observe page, popup, frame, request, response, download and media-element evidence. |
| FR-043 | The worker MUST inspect nested frames reachable through Playwright frame APIs. |
| FR-044 | The user MUST be able to signal that playback has started and request a bounded rescan. |
| FR-045 | The worker MUST NOT automatically solve CAPTCHA, spoof unsupported fingerprints or load stealth plugins. |
| FR-046 | Protected-media evidence MUST disable download eligibility for the affected candidate. |
| FR-047 | Browser profiles MUST be explicitly removable from Settings. |

## Candidate and manifest analysis

| ID | Requirement |
|---|---|
| FR-050 | Candidates MUST be classified as DirectFile, HlsMaster, HlsMedia, DashManifest, ApiPayload, BlobEvidence or Unknown. |
| FR-051 | Candidate ranking MUST expose weighted evidence and engine provenance. |
| FR-052 | Exact request URLs MAY exist only in secret-scoped memory or protected leases; UI, logs and exported contracts MUST use redacted forms. |
| FR-053 | HLS parsing MUST expose variants, audio groups, subtitles, codecs, bandwidth, resolution and live/VOD status when present. |
| FR-054 | DASH parsing MUST expose periods, adaptation sets, representations, codecs, bandwidth, resolution, frame rate, language and subtitles when present. |
| FR-055 | HLS encryption, DASH ContentProtection, browser EME calls, media encrypted events or license traffic MUST mark the candidate protected. |
| FR-056 | Output planning MUST distinguish container compatibility from codec compatibility. |
| FR-057 | Estimated size MUST be labeled as an estimate and include its calculation basis. |
| FR-058 | Equivalent candidates from multiple engines MUST merge deterministically while preserving all provenance. |
| FR-060 | A download MUST start only from an immutable DownloadPlan snapshot. |

## Download planning and execution

| ID | Requirement |
|---|---|
| FR-061 | The plan MUST include source, candidate, tracks, protected request-context reference, engine, tool versions, output template and post-processing steps. |
| FR-062 | Direct files SHOULD use the Python HTTPX downloader when validated range resume semantics are available. |
| FR-063 | HLS/DASH SHOULD use yt-dlp, Streamlink or FFmpeg according to an explainable engine decision. |
| FR-064 | Separate compatible video/audio streams MUST be muxed with stream copy. |
| FR-065 | Transcoding MUST be opt-in and hidden from the release 1.0 standard UI. |
| FR-066 | Temporary files MUST use a job-specific directory on the output volume when possible. |
| FR-067 | Final filenames MUST be safe for Windows reserved names, invalid characters, path length and collisions. |
| FR-068 | Completed output MUST pass FFprobe validation before completion. |
| FR-069 | Pause MUST be shown only for engines with safe semantics; otherwise expose cancel and retry. |
| FR-070 | Expired signed-resource failures SHOULD offer reanalysis and rebuilt planning. |
| FR-071 | Worker download progress MUST include bytes, rate, ETA when known, stage and engine-specific detail without exposing secrets. |
| FR-080 | The queue MUST persist pending, running, completed, failed, cancelled and interrupted states. |
| FR-081 | Jobs active during abnormal shutdown MUST become Interrupted at next launch. |

## Queue, history and diagnostics

| ID | Requirement |
|---|---|
| FR-082 | History MUST store output path, size, duration, format summary, source and timestamps. |
| FR-083 | History deletion and downloaded-file deletion MUST remain separate confirmed operations. |
| FR-084 | Diagnostic export MUST be opt-in and redacted before ZIP creation. |
| FR-085 | Logs MUST never contain raw Cookie, Authorization, Set-Cookie, signed query values or decrypted secret material. |
| FR-086 | Worker health, capability and crash history MUST be visible in Settings without exposing sensitive payloads. |
| FR-090 | Private v1 MUST use only compiled-in first-party site adapters selected by explicit host/pattern, capability and priority. |
| FR-091 | Declarative site rules MUST load without rebuilding the application. |

## Plugins and worker control

| ID | Requirement |
|---|---|
| FR-092 | Private v1 MUST NOT discover or load external Python entry-point plugins, arbitrary wheels or user modules. |
| FR-093 | A first-party adapter failure MUST not prevent generic analyzers from running. |
| FR-094 | Rules and adapters MUST NOT expose eval, exec, shell command or arbitrary JavaScript execution entry points. |
| FR-095 | The WPF host MUST perform a versioned worker handshake before enabling analysis or download commands. |
| FR-096 | The host MUST be able to cancel a worker operation and forcibly recycle the worker after a bounded grace period. |
| FR-097 | The worker MUST publish a capability inventory containing extractor, browser, manifest, downloader and external-tool availability. |
| FR-098 | The worker MUST provide an offline self-test command covering protocol framing, plugin discovery and synthetic manifest parsing. |
| FR-099 | No feature may depend on the operator system Python installation. |

## Private-v1 security controls

| ID | Requirement |
|---|---|
| FR-100 | Browser analysis MUST default to an ephemeral MediaTrace-owned profile; saved login profiles require explicit opt-in and a clear-data action. |
| FR-101 | Chromium MUST launch with downloads disabled, sandbox enabled, service workers blocked by default, no ambient proxy/debug flags and no normal-browser profile. |
| FR-102 | A central NetworkTargetPolicy MUST validate every initial URL, DNS result, redirect and nested manifest/media URL across all engines. |
| FR-103 | FFmpeg and FFprobe MUST receive only validated inputs and a plan-specific minimal protocol allowlist. |
| FR-104 | yt-dlp external plugin discovery MUST be disabled before import and verified by offline self-test. |
| FR-105 | The worker MUST write only to a host-created leased job directory; the trusted host performs the final destination move. |
| FR-106 | Diagnostics MUST recursively redact sensitive keys and all URL values/userinfo/fragments and MUST pass a final canary scan. |
| FR-107 | Raw credentials MUST use only purpose-bound, expiring, ACL-restricted file leases; no secret-frame transport is permitted. |
| FR-108 | Deno, external code plugins, dynamic installation and automatic extractor updates MUST be absent from private v1. |
| FR-109 | Users MUST be able to clear saved browser profiles, history and diagnostics independently. |
| FR-110 | HLS `METHOD=NONE` MUST clear active encryption state; non-`NONE`/unknown encryption MUST fail closed without fetching keys. |
| FR-111 | The .NET host MUST supervise the worker and descendants in a kill-on-close Windows Job Object without breakaway. |

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-001 | Windows 11 x64 is the supported release environment. |
| NFR-002 | The WPF shell MUST remain responsive during all I/O, IPC and child-process operations. |
| NFR-003 | No application service may block synchronously on async work using .Result or .Wait(). |
| NFR-004 | All externally initiated operations MUST be cancellable. |
| NFR-005 | Persisted timestamps MUST use UTC ISO-8601; UI converts to local time. |
| NFR-006 | Domain and Application MUST have no WPF, SQLite, Python process, Playwright or concrete HTTP dependencies. |
| NFR-007 | Database changes MUST use numbered forward migrations. |
| NFR-008 | A corrupted individual job MUST not prevent startup. |
| NFR-009 | The app MUST operate without telemetry, analytics, registration or backend. |
| NFR-010 | Secrets MUST use DPAPI CurrentUser, Chromium profile protection or bounded ACL-restricted leases. |
| NFR-011 | Diagnostic evidence retention MUST default to 7 days. |
| NFR-012 | All output and temp paths MUST be canonicalized and traversal-checked. |
| NFR-013 | Bundled binaries and browser revisions MUST be versioned and integrity checked. |
| NFR-014 | Child processes MUST launch without a shell and with redirected streams or explicit inherited handles. |
| NFR-015 | Unit and contract tests MUST not require internet access. |
| NFR-016 | External-site smoke tests MUST be manually triggered and not be the sole release blocker. |
| NFR-017 | Korean and English resources SHOULD remain in parity; Korean is initial UI language. |
| NFR-018 | UI controls MUST expose accessible names and logical tab order. |
| NFR-019 | The release worker MUST use a pinned CPython 3.13 patch version and MUST be bundled with the app. |
| NFR-020 | Python dependencies MUST be resolved by uv and committed in uv.lock; CI and release builds MUST use frozen sync. |
| NFR-021 | IPC MUST be versioned, length-framed, bounded, correlation-aware and reject unknown incompatible major versions. |
| NFR-022 | A worker crash MUST not terminate the WPF host or write directly to SQLite. |
| NFR-023 | The worker MUST have bounded memory-facing inputs, response sizes, queues and operation timeouts. |
| NFR-024 | Python production code MUST pass Ruff formatting/linting, Pyright strict checking and pytest. |
| NFR-025 | Property-based tests MUST cover URL redaction, framing, candidate merge, manifest limits and filename rules. |
| NFR-026 | Every runtime open-source component MUST have source, version, license, integration mode and replacement owner recorded. |
| NFR-027 | Release artifacts MUST include NuGet, Python and external-binary SBOMs plus third-party notices. |
| NFR-028 | NuGet audit and pip-audit MUST fail release builds at the approved severity threshold unless a time-bounded waiver exists. |
| NFR-029 | The Python worker MUST be packaged as PyInstaller onedir, not onefile, for deterministic startup and inspectable contents. |
| NFR-030 | Dynamic package installation, eval, exec and user-supplied Python modules MUST be disabled in release builds. |
| NFR-031 | The host and worker protocol schemas MUST be generated or validated from one canonical contract source. |
| NFR-032 | The application MUST produce enough redacted structured telemetry locally to diagnose engine choice and worker failure without a remote service. |
| NFR-033 | Release dependency sync MUST refuse third-party source builds; all bundled Python dependencies MUST resolve to reviewed wheels for Windows x64. |

| NFR-034 | The application source MAY remain private, but an internal exact dependency/license/hash inventory MUST be maintained. |
| NFR-035 | Documentation MUST NOT describe the same-user Python worker as a security sandbox or as unable to read user-readable files. |
| NFR-036 | Repository bootstrap and release scripts MUST require PowerShell 7.4 or newer and the pinned uv version. |
| NFR-037 | HTTP clients, browsers and tools MUST not inherit ambient proxy, certificate, Python-path or plugin environment variables. |
| NFR-038 | Design/release ZIPs MUST exclude caches, virtual environments, build outputs and transient local state. |
| NFR-039 | Final approval MUST include Windows 11 x64 bootstrap, locked restore/build/test, PyInstaller onedir smoke test and clean-VM process-tree/security tests. |

## Verification policy

A requirement is verified only when the mapped backlog issue is complete, mapped acceptance tests pass, release evidence exists and no unresolved defect invalidates the behavior. The authoritative mapping is `21-traceability-matrix.md`.