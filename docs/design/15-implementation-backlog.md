# 15. Implementation Backlog

The machine-readable backlog is `backlog/implementation-backlog.csv`. Implement in dependency order.

## GOAL 0

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-001 | Create revised .NET solution and dependency graph | — | buildable WPF solution |
| MT-002 | Add Python uv project and pinned interpreter baseline | MT-001 | Python workspace |
| MT-003 | Configure NuGet and Python lock workflows | MT-002 | lock workflow |
| MT-004 | Create WPF Generic Host shell and localization | MT-003 | desktop shell |
| MT-005 | Create Python worker bootstrap scaffold | MT-004 | worker shell |
| MT-006 | Add dual-language CI quality skeleton | MT-005 | CI baseline |

## GOAL 1

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-010 | Implement typed IDs and value objects | MT-006 | domain primitives |
| MT-011 | Implement analysis and download state machines | MT-010 | state machines |
| MT-012 | Implement immutable analysis snapshot and DownloadPlan hash | MT-011 | domain plans |
| MT-013 | Implement canonical JSON contracts and schema tests | MT-012 | contract library |
| MT-014 | Implement SQLite migrations and repositories | MT-013 | persistence |

## GOAL 2

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-020 | Implement centralized URL/header/text redaction | MT-014 | redaction |
| MT-021 | Implement DPAPI secret store and secret references | MT-020 | secret store |
| MT-022 | Implement ACL-restricted temp leases | MT-021 | secure temp |
| MT-023 | Implement safe output path and collision rules | MT-022 | path safety |
| MT-024 | Implement worker executable verification and process supervisor | MT-023 | worker supervisor |
| MT-025 | Implement cancellation grace and process-tree recycle | MT-024 | cancellation |

## GOAL 3

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-030 | Implement framed stdio reader/writer in Python and C# | MT-025 | IPC transport |
| MT-031 | Implement Pydantic and C# envelope validation | MT-030 | message contracts |
| MT-032 | Implement worker handshake and capability inventory | MT-031 | capability handshake |
| MT-033 | Implement operation registry, events and cancellation | MT-032 | operation runtime |
| MT-034 | Implement offline worker self-test and package inventory | MT-033 | self-test |
| MT-035 | Implement structured stderr diagnostics and protocol stdout guard | MT-034 | worker diagnostics |

## GOAL 4

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-040 | Implement yt-dlp Python API adapter | MT-035 | yt-dlp analyzer |
| MT-041 | Map yt-dlp metadata formats subtitles and errors | MT-040 | normalized yt-dlp mapping |
| MT-042 | Implement Streamlink Python API adapter | MT-041 | Streamlink analyzer |
| MT-043 | Implement engine fallback and provenance | MT-042 | extractor chain |
| MT-044 | Disable yt-dlp external plugins and verify fallback runtime | MT-043 | no-plugin extractor runtime |

## GOAL 5

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-050 | Implement bounded HTTPX fetch client | MT-044 | controlled HTTP |
| MT-051 | Implement selectolax HTML and JSON-LD extraction | MT-050 | static parser |
| MT-052 | Implement bounded JSON and JMESPath rule evaluation | MT-051 | JSON rule engine |
| MT-053 | Implement m3u8 HLS parser adapter | MT-052 | HLS analysis |
| MT-054 | Implement safe lxml/defusedxml DASH mapper | MT-053 | DASH analysis |
| MT-055 | Implement format compatibility and size estimation | MT-054 | format model |

## GOAL 6

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-060 | Implement browser profile manager | MT-055 | profile manager |
| MT-061 | Implement Playwright persistent Chromium lifecycle | MT-060 | browser lifecycle |
| MT-062 | Implement request response frame popup evidence | MT-061 | network evidence |
| MT-063 | Implement media element and playback rescan observer | MT-062 | media observer |
| MT-064 | Implement EME encrypted and license signal observer | MT-063 | protection observer |
| MT-065 | Implement browser cancellation and cleanup | MT-064 | browser cleanup |

## GOAL 7

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-070 | Implement candidate fingerprints and deterministic merge | MT-065 | candidate fusion |
| MT-071 | Implement evidence scoring and explanation | MT-070 | ranking |
| MT-072 | Implement protected-media host policy gate | MT-071 | policy gate |
| MT-073 | Implement complete analysis orchestration and early exit | MT-072 | analysis orchestrator |
| MT-074 | Persist immutable redacted analysis snapshot | MT-073 | analysis persistence |

## GOAL 8

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-080 | Build URL input and analysis progress UI | MT-074 | analysis UI |
| MT-081 | Build browser guidance and session controls | MT-080 | browser UI |
| MT-082 | Build candidate evidence and provenance UI | MT-081 | candidate UI |
| MT-083 | Build format selection and protected state UI | MT-082 | format UI |

## GOAL 9

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-090 | Implement DownloadPlan builder and engine decision | MT-083 | plan builder |
| MT-091 | Implement Python HTTPX direct downloader and resume | MT-090 | HTTP downloader |
| MT-092 | Implement yt-dlp download and progress adapter | MT-091 | yt-dlp downloader |
| MT-093 | Implement Streamlink recording adapter | MT-092 | Streamlink downloader |
| MT-094 | Implement FFmpeg mux/remux and FFprobe validation | MT-093 | media postprocess |
| MT-095 | Implement expired-resource reanalysis flow | MT-094 | refresh retry |

## GOAL 10

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-100 | Implement persisted queue scheduler and concurrency | MT-095 | queue scheduler |
| MT-101 | Implement interrupted startup recovery | MT-100 | recovery |
| MT-102 | Build queue and library pages | MT-101 | queue/library UI |
| MT-103 | Implement diagnostic snapshot and ZIP redaction | MT-102 | diagnostics |
| MT-104 | Implement retention cleanup | MT-103 | retention |

## GOAL 11

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-110 | Implement declarative site rule schema and loader | MT-104 | site rules |
| MT-111 | Implement compiled-in adapter registry and declarative rule boundary | MT-110 | private adapter registry |
| MT-112 | Disable external plugin discovery and dynamic installation | MT-111 | locked no-plugin runtime |
| MT-113 | Build first-party adapter conformance test kit | MT-112 | adapter test kit |
| MT-114 | Build site-rule and adapter status UI | MT-113 | adapter settings UI |

## GOAL 12

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-120 | Build local fixture server and synthetic media generator | MT-114 | fixtures |
| MT-121 | Add Python property tests and framing fuzz corpus | MT-120 | property tests |
| MT-122 | Add failure injection and worker crash tests | MT-121 | failure tests |
| MT-123 | Add performance, backpressure and responsiveness tests | MT-122 | performance tests |
| MT-124 | Run accessibility localization and security audits | MT-123 | quality audit |

## GOAL 13

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-130 | Build PyInstaller onedir worker | MT-124 | packaged worker |
| MT-131 | Provision and lock Chromium FFmpeg FFprobe and uv | MT-130 | runtime toolchain |
| MT-132 | Create portable package and installer | MT-131 | application package |
| MT-133 | Generate merged SBOM notices and audit report | MT-132 | compliance artifacts |
| MT-134 | Run clean VM release acceptance and tamper tests | MT-133 | release evidence |

## GOAL 14

| Issue | Title | Depends on | Output |
|---|---|---|---|
| MT-135 | Correct cross-language contracts and enum registry | MT-031 | canonical contracts |
| MT-136 | Harden IPC negotiation framing and message limits | MT-135 | hardened IPC |
| MT-137 | Implement recursive redaction and diagnostic canary gate | MT-136 | redaction gate |
| MT-138 | Implement central NetworkTargetPolicy across engines | MT-137 | SSRF policy |
| MT-139 | Harden browser profiles launch defaults and yt-dlp startup | MT-138 | secure browser and extractor startup |
| MT-140 | Validate manifests and constrain FFmpeg protocols | MT-139 | safe manifest execution |
| MT-141 | Split host plan from worker execution and enforce leases | MT-140 | lease-only worker contract |
| MT-142 | Add Job Object tree containment and final Windows gates | MT-141 | process containment evidence |
| MT-143 | Lock uv and dependencies and enforce clean deterministic bundle | MT-142 | frozen private-v1 release inputs |
| MT-144 | Run final private-v1 clean VM security acceptance | MT-143 | final acceptance evidence |
