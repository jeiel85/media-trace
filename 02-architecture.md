# 02. Architecture

## 1. Architectural style

MediaTrace uses a **hybrid process architecture**.

- The .NET host is the trusted product process.
- The Python worker is a supervised, replaceable capability process.
- FFmpeg and FFprobe are supervised descendants of the worker; Deno is absent from private v1.
- Chromium is launched by Playwright Python with a MediaTrace-owned profile.
- SQLite is accessed only by the .NET host.

```text
┌──────────────────────────────────────────────────────────────┐
│ MediaTrace.App — WPF / Generic Host                         │
│ UI · navigation · localization · composition                │
├──────────────────────────────────────────────────────────────┤
│ Application / Domain / Contracts                            │
│ use cases · policy · state machines · immutable plans       │
├───────────────┬───────────────────┬──────────────────────────┤
│ Persistence   │ Security          │ Downloads                │
│ SQLite only   │ DPAPI/redaction   │ queue + finalization     │
├───────────────┴─────────┬─────────┴──────────────────────────┤
│ PythonBridge            │ Tooling                            │
│ supervisor + framed IPC │ hashes + process lifecycle        │
└─────────────────────────┼────────────────────────────────────┘
                          │ framed stdio protocol
┌─────────────────────────▼────────────────────────────────────┐
│ MediaTrace Python Worker                                    │
│ orchestration adapters · extraction · browser · manifests   │
├───────────┬────────────┬────────────┬────────────────────────┤
│ yt-dlp    │ Streamlink │ Playwright │ HTTPX/static parsers   │
├───────────┴────────────┴────────────┴────────────────────────┤
│ FFmpeg / FFprobe; Deno absent                     │
└──────────────────────────────────────────────────────────────┘
```

## 2. Repository layout

```text
MediaTrace.slnx
├─ src/
│  ├─ MediaTrace.App/
│  ├─ MediaTrace.Domain/
│  ├─ MediaTrace.Application/
│  ├─ MediaTrace.Contracts/
│  ├─ MediaTrace.Persistence/
│  ├─ MediaTrace.PythonBridge/
│  ├─ MediaTrace.Downloads/
│  ├─ MediaTrace.Security/
│  └─ MediaTrace.Tooling/
├─ tests/
│  ├─ MediaTrace.*.Tests/
│  ├─ MediaTrace.Architecture.Tests/
│  ├─ MediaTrace.App.UiTests/
│  └─ MediaTrace.FixtureServer/
├─ python/
│  ├─ .python-version
│  ├─ pyproject.toml
│  ├─ uv.lock                         # generated and committed at GOAL 0
│  ├─ src/mediatrace_worker/
│  └─ tests/
├─ contracts/
├─ build/
├─ fixtures/generated/
└─ docs/design/
```

## 3. .NET dependency rules

| Project | Allowed references |
|---|---|
| Domain | none |
| Contracts | Domain only |
| Application | Domain, Contracts |
| Persistence | Application, Domain, Contracts |
| Security | Application, Domain, Contracts |
| Tooling | Application, Domain, Contracts |
| PythonBridge | Application, Domain, Contracts, Tooling, Security |
| Downloads | Application, Domain, Contracts, PythonBridge, Security, Tooling |
| App | all implementation projects; composition root only |

No project outside `MediaTrace.PythonBridge` may speak the worker protocol. No Python code may open the application SQLite database.

## 4. Responsibility split

### .NET host owns

- UX and user consent
- domain state machines
- immutable analysis snapshots and download plans
- SQLite migrations and repositories
- DPAPI secret records and secure temporary leases
- queue scheduling, startup recovery and final file registration
- worker process supervision and capability gating
- release policy and protected-media final decision

### Python worker owns

- yt-dlp and Streamlink library calls
- controlled HTTP retrieval and static document inspection
- Playwright Chromium lifecycle and network evidence
- HLS and DASH parsing
- candidate normalization, engine provenance and preliminary score features
- download engine execution and progress normalization
- FFmpeg/FFprobe command execution through an allowlisted runner
- plugin discovery from the locked allowlist

### Shared contract owns

- request and response DTOs
- event DTOs
- error envelopes
- protocol version and capabilities
- analysis result and download execution result schemas

## 5. Worker lifecycle

1. Host verifies worker executable hash.
2. Host starts worker with shell disabled and dedicated working directory.
3. Worker writes no human text to protocol stdout; diagnostics use stderr.
4. Host sends `worker.initialize` with protocol version and limits.
5. Worker returns version, package inventory hash and capabilities.
6. Host enables only supported UI capabilities.
7. Every operation receives an operation ID and cancellation route.
8. On protocol violation, timeout or crash, host marks operations interrupted and recycles the worker.

## 6. Open-source isolation rule

Every external library is wrapped by a MediaTrace adapter. Public application contracts never expose yt-dlp dictionaries, Streamlink stream objects, Playwright objects, lxml elements or FFmpeg-specific progress structures.

## 7. Concurrency

- one active analysis job in release 1.0;
- two global download jobs, one per host by default;
- one persistent browser context per profile;
- worker uses `asyncio.TaskGroup` for child operations;
- each operation has a bounded event queue;
- UI progress is throttled to 10 Hz per job;
- Python CPU-heavy parsing is moved to bounded threads only when profiling proves necessary;
- third-party source builds are disabled in release dependency sync;
- selectolax is the primary HTML parser, with a maintained lxml fallback if the approved Windows wheel gate fails.

## 8. Recovery

The host remains authoritative. On startup it converts active jobs to Interrupted, validates database and worker health, cleans stale temp leases, then starts the queue. The worker is stateless across restarts except for MediaTrace-owned browser profiles and explicitly persisted non-secret rule files.

## 9. Decisions requiring ADR

Replacing WPF, removing the process boundary, allowing Python direct database access, allowing arbitrary plugins, changing protected-media policy, using a local HTTP IPC port, or changing worker packaging requires a superseding ADR.

## v4.0 private-v1 trust-boundary corrections

- `MediaTrace.PythonBridge`, `MediaTrace.Downloads` and their tests target `net10.0-windows`; no `net10.0` project references a Windows-specific implementation.
- The Python worker is a crash/dependency isolation boundary, **not** a same-user security sandbox. It may technically discover user-readable files; secrets are minimized and leases are short-lived.
- The .NET host owns SQLite, DPAPI, final destination paths, network approval policy, diagnostics, worker integrity validation and Windows Job Object supervision.
- The worker receives only job-directory and secret lease descriptors. It never receives the user's final output root.
- Private v1 has no external Python plugin discovery, no Deno runtime, no dynamic installation and no automatic extractor update.
- Runtime integrity has two layers: host verifies the complete onedir file manifest before launch; handshake compares package metadata and capability inventory after launch.
