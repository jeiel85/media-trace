# 22. Threat Model

## Trust zones

1. WPF host and host-owned SQLite.
2. DPAPI/ACL secret storage.
3. Supervised Python worker.
4. Worker child tools: Chromium, FFmpeg and FFprobe. Deno is absent.
5. Untrusted websites and media payloads.
6. Operator-reviewed plugins and declarative rules.

The worker boundary is for crash/dependency isolation, not a sandbox against malicious approved Python code.

## Primary threats and controls

| Threat | Control |
|---|---|
| protocol injection/desync | length framing, schema validation, single writer, size caps |
| worker compromise reads DB | worker receives no DB path/API and process token is not elevated |
| secret leakage | secret references, one-operation leases, centralized redaction, no payload logging |
| malicious manifest/XML | bounded fetch, defusedxml, no entity/network resolution, depth/item limits |
| path traversal | host canonicalization and final move authority |
| child command injection | typed argument lists, no shell, allowlisted executable paths |
| dependency substitution | uv/NuGet locks, hashes, package inventory handshake, SBOM |
| malicious plugin | locked allowlist, reviewed wheels, no user install, narrow hooks |
| browser profile theft | per-user ACL, Chromium protection, explicit delete, no external import |
| DRM circumvention | multi-signal detection and fail-closed host policy |
| event flood | bounded queue, progress coalescing, evidence batching |
| hung worker/tool | deadlines, cancellation, process-tree kill and worker recycle |
| update regression | offline fixture suite and manual opt-in site smoke matrix |

## Residual risks

Same-user malware can inspect process memory/profile data. Websites may change unexpectedly. Child networking is not a full OS sandbox. Open-source vulnerabilities may emerge between maintenance builds. These are documented and mitigated, not claimed eliminated.

## v4.0 residual-risk correction

A compromised worker under the same user token may access user-readable local files despite not being given a database API. The worker boundary is classified as availability/dependency isolation. Private v1 does not claim AppContainer or restricted-token isolation. Mitigations are minimal leases, ephemeral profiles, no final-output path, locked binaries, no external plugins, bounded inputs and immediate Job Object termination.

Additional threats covered: SSRF/DNS rebinding across all engines, FFmpeg protocol confusion/local-file access, ambient proxy/certificate injection, yt-dlp plugin auto-discovery, IPC partial/concurrent writes, diagnostic secret leakage, path reparse/hard-link races and dependency substitution.
