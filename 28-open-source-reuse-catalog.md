# 28. Open-Source Reuse Catalog

## Policy

A feature is implemented from scratch only when no maintained project satisfies the functional, security, packaging and license requirements. The objective is maximum capability reuse, not maximum dependency count. Adapters keep every component replaceable.

## Approved core components

| Component | Role | Integration | Default | License gate |
|---|---|---|---|---|
| CPython 3.13 | worker runtime | bundled | yes | PSF license record |
| uv | Python version/dependency/lock management | build-time | yes | source and binary hash |
| yt-dlp | broad site extraction and downloads | Python API | yes | Unlicense notice |
| Streamlink | live/plugin extraction fallback | Python API | yes | BSD-2-Clause notice |
| Playwright Python | browser automation and network evidence | Python API | yes | Apache-2.0 plus browser notices |
| Chromium from Playwright | controlled browser | bundled runtime | yes | generated third-party notices |
| HTTPX + Brotli/Zstandard extras | async controlled HTTP and common web encodings | Python API | yes | BSD-3-Clause plus locked transitive notices |
| truststore | Windows native certificate store for controlled HTTP | Python API | yes | MIT |
| selectolax Lexbor | primary fast HTML parsing | Python API | yes, subject to Windows wheel gate | locked wheel/license verification |
| m3u8 | HLS parser/model | Python API | yes | MIT |
| defusedxml + lxml | hardened DASH/XML parsing and HTML fallback | Python API | yes | locked metadata verification |
| isodate | DASH ISO-8601 duration parsing | Python API | yes | BSD-3-Clause |
| Pydantic + settings | worker contracts/config | Python API | yes | MIT |
| first-party adapter registry | plugin hook system | Python API | yes | MIT |
| JMESPath | declarative JSON extraction | Python API | yes | MIT |
| RapidFuzz | candidate similarity/dedup helper | Python API | yes | MIT |
| tenacity | narrow retry policies | Python API | yes | Apache-2.0 |
| structlog | structured worker diagnostics | Python API | yes | locked metadata verification |
| platformdirs | deterministic application paths | Python API | yes | locked metadata verification |
| psutil | worker child-process observation/termination fallback | Python API | yes | locked metadata verification |
| ijson | streaming large JSON inspection | Python API | yes | BSD-3-Clause |
| FFmpeg / FFprobe | media transport, mux and validation | external binary | yes | exact build license gate |
| PyInstaller | worker packaging | build-time onedir | yes | bootloader/license notice |

The final license table is generated from the locked artifacts. This design-time table is not a substitute for release-time verification.

## Approved development components

- pytest, pytest-asyncio, pytest-cov
- Hypothesis
- respx
- Ruff
- Pyright
- pip-audit
- CycloneDX Python tooling
- pip-licenses
- REUSE tooling

## Explicitly rejected or non-default

| Component/pattern | Decision | Reason |
|---|---|---|
| custom site downloader for every site | reject | duplicates mature extractor ecosystems |
| youtube-dl | reject | yt-dlp selected as maintained primary fork |
| Selenium | reject | Playwright has stronger network/frame tooling for this design |
| requests for new async pipeline | reject | HTTPX selected for async and HTTP/2 support |
| ffmpeg-python | reject | thin string wrapper adds little over typed argument builder |
| generic “m3u8 downloader” packages | reject | parsing uses m3u8; transfer uses mature engines |
| playwright-stealth / patchright | reject | conflicts with no-fingerprint-bypass policy |
| CAPTCHA solver packages | reject | outside product boundary |
| mitmproxy default runtime | defer | installing/trusting a local CA increases risk; Playwright events are default |
| arbitrary user pip install | reject | destroys reproducibility and trust boundary |
| PyInstaller onefile | reject | runtime extraction and opaque startup complicate security/diagnostics |

## Replacement rule

Every adapter documents: component-specific inputs, mapped outputs, errors, cancellation behavior, version test and fixture coverage. Replacing a component must not change public contracts without a versioned schema migration.

## Optional capability packs

Python-based subtitle conversion, thumbnail/duplicate inspection, scene detection and local transcription are specified in `37-optional-python-capability-packs.md`. They are isolated from the core download worker so large native/ML dependencies do not reduce first-release reliability. Each pack has its own lock, SBOM, resource budget and packaged smoke test.

## Host-side open-source reuse

| Component | Host role | Why retained in .NET host |
|---|---|---|
| CommunityToolkit.Mvvm | commands, observable state and validation plumbing | avoids custom WPF MVVM infrastructure |
| Microsoft.Extensions.Hosting | lifecycle, DI, configuration and coordinated shutdown | standardizes desktop service composition |
| Microsoft.Data.Sqlite | durable queue/history/settings storage | host remains sole database owner |
| Serilog | structured local logs and redaction-aware sinks | mature event pipeline with file retention controls |
| MSTest | host unit/contract/architecture tests | aligns with the selected .NET toolchain |

The host does not duplicate Python extractor/parser logic. Conversely, the worker does not duplicate host persistence, DPAPI, queue ownership or WPF state management.
