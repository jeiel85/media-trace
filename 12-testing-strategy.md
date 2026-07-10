# 12. Testing Strategy

## Test layers

- C# unit/contract/persistence/architecture/UI tests
- Python unit/property/contract/adapter tests
- local fixture server and synthetic media
- packaged clean-VM smoke tests
- manually triggered external-site compatibility tests

## Acceptance tests

| ID | Acceptance criterion |
|---|---|
| AT-001 | Valid HTTP/HTTPS URL creates an analysis job; forbidden schemes fail. |
| AT-002 | Cancellation leaves no worker task/browser/tool process alive. |
| AT-003 | yt-dlp fixture maps metadata, formats and subtitles through Python API. |
| AT-004 | yt-dlp recoverable failure falls through to Streamlink/static. |
| AT-005 | Streamlink independently discovers a live fixture. |
| AT-006 | Static analyzer discovers video/source/OpenGraph/JSON-LD candidates. |
| AT-007 | HTML/JSON limits stop oversized fixture safely. |
| AT-008 | HLS master maps variants/audio/subtitles. |
| AT-009 | HLS `METHOD=NONE` clears active key state; AES-128/SAMPLE-AES/unknown non-NONE methods block eligibility without fetching keys. |
| AT-010 | DASH maps representations and languages. |
| AT-011 | DASH ContentProtection blocks eligibility. |
| AT-012 | Browser detects iframe and popup media evidence. |
| AT-013 | Browser detects EME/encrypted evidence and disables download. |
| AT-014 | Browser profile can be deleted explicitly and never uses default browser profile. |
| AT-015 | Equivalent candidates from yt-dlp/Streamlink/browser merge with provenance. |
| AT-016 | Ranking explanation is stable for a fixed fixture. |
| AT-017 | Download plan hash changes for every material field and excludes raw secrets. |
| AT-018 | HTTPX direct download completes and validates output. |
| AT-019 | HTTPX resume accepts valid validators and rejects changed resource. |
| AT-020 | yt-dlp download emits normalized progress. |
| AT-021 | Streamlink recording fixture emits normalized progress. |
| AT-022 | FFmpeg stream-copy mux passes FFprobe. |
| AT-023 | Unsupported pause is absent and cancel/retry works. |
| AT-024 | Expired signed URL prompts reanalysis path. |
| AT-025 | Interrupted jobs recover to Interrupted state. |
| AT-026 | History deletion does not delete file without separate confirmation. |
| AT-027 | Diagnostic ZIP redaction canaries find no secret values. |
| AT-028 | Declarative rule uses CSS/JMESPath and cannot execute code. |
| AT-029 | Built-in adapter registry loads only compiled-in adapters; external entry-point modules are never discovered. |
| AT-030 | First-party adapter exception does not suppress generic analyzers. |
| AT-031 | Worker handshake succeeds with matching protocol/inventory. |
| AT-032 | Major protocol mismatch disables worker features. |
| AT-033 | Oversized or malformed frame causes typed failure and recycle. |
| AT-034 | Worker crash leaves WPF host alive and job interrupted. |
| AT-035 | Cancellation grace expiry terminates and recycles worker. |
| AT-036 | Worker self-test runs offline. |
| AT-037 | System without Python can run packaged worker. |
| AT-038 | uv frozen sync reproduces locked package inventory. |
| AT-039 | Ruff, Pyright and pytest gates pass. |
| AT-040 | Hypothesis redaction/framing/filename properties pass. |
| AT-041 | NuGet and pip vulnerability audits meet threshold. |
| AT-042 | SBOM and notices include all locked runtime components. |
| AT-043 | Architecture tests enforce project dependency rules. |
| AT-044 | SQLite migration and interrupted recovery pass. |
| AT-045 | DPAPI and secure lease tests pass under current user. |
| AT-046 | WPF remains responsive under analysis/download event load. |
| AT-047 | Korean/English resources and accessibility audit pass. |
| AT-048 | Clean Windows VM installs, runs offline self-test and uninstalls. |
| AT-049 | Worker/package/tool hashes fail closed after tampering. |
| AT-050 | No raw Cookie/Authorization/signed query appears in logs or contracts. |
| AT-051 | No release source contains shell=True/eval/exec/dynamic pip install path. |
| AT-052 | Per-host and global concurrency defaults are enforced. |
| AT-053 | Engine choice and fallback are visible in redacted local diagnostics. |
| AT-054 | Deno/EJS and external code plugin runtimes are absent from the private-v1 package. |
| AT-055 | Release package includes PyInstaller onedir rather than onefile. |
| AT-056 | Frozen Windows x64 dependency sync succeeds with third-party source builds disabled. |

| AT-057 | Streamlink analysis and download engine values round-trip through JSON Schema, Python and C# contract vectors. |
| AT-058 | DownloadPlan rejects a missing FreshSourcePolicy and a material policy change changes plan hash. |
| AT-059 | IPC accepts arbitrarily short partial reads, serializes concurrent writes and rejects duplicate IDs/wrong-direction envelopes. |
| AT-060 | Protocol initialization negotiates one supported version and rejects operational calls before initialization or mismatched later envelopes. |
| AT-061 | Redaction canaries cover API keys, passwords, JWTs, cookies, URL userinfo/query/fragment/opaque path and raw tool stderr. |
| AT-062 | Playwright context snapshot enforces sandbox, downloads disabled, ephemeral default, service-worker block and environment allowlist. |
| AT-063 | SSRF tests reject loopback/private/link-local/reserved targets through literals, DNS, redirects and nested HLS/DASH references. |
| AT-064 | FFmpeg/FFprobe plans reject file/concat/data/pipe/subfile/SMB/SSH/FTP and emit only the minimal protocol whitelist. |
| AT-065 | Worker startup proves yt-dlp external plugins are disabled before import. |
| AT-066 | Worker execution contract contains only a job-directory lease and cannot express the user's final destination path. |
| AT-067 | Windows Job Object tests terminate Chromium/FFmpeg descendant trees on cancel, timeout and host crash. |
| AT-068 | Toolchain semantic validation requires exactly one worker, FFmpeg, FFprobe, Chromium and uv entry with matching kind/scope. |
| AT-069 | Bootstrap rejects PowerShell below 7.4 or non-pinned uv; release/design ZIP validation rejects cache/build/venv artifacts. |
| AT-070 | Frozen uv.lock and NuGet lock restore pass on Windows x64 with source builds disabled. |

## Internet policy

Release-blocking automated tests use local fixtures only. External website tests are opt-in compatibility checks and must never carry real secrets into recorded artifacts.