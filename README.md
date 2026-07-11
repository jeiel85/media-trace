<div align="center">

![MediaTrace](docs/assets/social-preview.png)

# MediaTrace

**Discover, explain, and save the media you're authorized to access.**

A local-only Windows 11 desktop app that finds eligible **non-DRM** media on a web page,
explains what it found and why, and saves it — running several independent extractors
behind one auditable, protected-media-aware pipeline.

![Platform](https://img.shields.io/badge/platform-Windows%2011%20x64-0078D6?logo=windows11&logoColor=white)
![.NET](https://img.shields.io/badge/.NET-10-512BD4?logo=dotnet&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Local-only](https://img.shields.io/badge/local--only-no%20cloud%20·%20no%20telemetry-06B6D4)
![Status](https://img.shields.io/badge/status-v0.1.0%20·%20unsigned-7C3AED)

[한국어 README](README.ko.md) · [Download](https://github.com/jeiel85/media-trace/releases/latest) · [Design docs](docs/design)

</div>

---

## What it is

MediaTrace is a **single-operator, single-account** desktop tool. It runs entirely on your
machine — no cloud backend, no telemetry, no ads, and no account registration. It is designed
to help you save media you can already legitimately play in a MediaTrace-owned browser profile.

The core idea: **no single library sees everything.** MediaTrace fuses evidence from multiple
independent engines (yt-dlp, Streamlink, static parsing, a Playwright-driven browser) and tells
you exactly which engine produced each candidate, so an analysis result is explainable rather
than a black box.

## Scope

MediaTrace has a deliberately narrow boundary.

| ✓ It does | ✕ It does not |
|---|---|
| Analyze media you're authorized to access | Bypass DRM or decrypt protected media |
| Explain each candidate's source, evidence & provenance | Solve CAPTCHA or defeat anti-bot systems |
| Save eligible non-DRM direct files, HLS and DASH | Circumvent paywalls, auth or access controls |
| Keep everything local, redacted and auditable | Import browser credentials or crawl playlists by default |

Protected-media evidence — HLS encryption, DASH `ContentProtection`, EME calls, `encrypted`
media events or license traffic — marks a candidate **protected** and disables its download
eligibility. Use MediaTrace only with media you are authorized to access.

## Features

- **Multi-engine analysis** — yt-dlp and Streamlink run through their Python APIs with
  application-owned options (no machine-global config), plus bounded static HTML/JSON parsing.
- **Browser-assisted discovery** — an optional headed Playwright session with a MediaTrace-owned
  persistent Chromium profile observes page, popup, frame, request, response, download and
  media-element evidence while you play the target.
- **Manifest inspection** — HLS and DASH manifests are expanded into variants, audio groups,
  subtitles, codecs, bandwidth, resolution and live/VOD status.
- **Deterministic candidate fusion** — equivalent candidates from multiple engines merge with
  full provenance preserved; ranking exposes weighted evidence.
- **Protected-media aware** — DRM is never bypassed; protected candidates are blocked before
  download planning.
- **Local, private & redacted** — durable state in local SQLite; exact request URLs stay in
  secret-scoped memory and are redacted from UI, logs and exported contracts.
- **Portable** — a self-contained package bundles the worker, FFmpeg, Chromium and uv. Unzip
  and run — nothing else to install.

## How it works

```text
URL → validation → yt-dlp probe → Streamlink → static analysis
    → browser analysis → candidate fusion → manifest inspection → download plan
```

1. **Validate & preflight** — one HTTP/HTTPS page URL per job; `file:`, `javascript:`, `data:`
   and `blob:` roots are rejected; the original URL is preserved as the immutable source.
2. **Probe with open-source engines** — yt-dlp (`download=false`) then Streamlink run as
   independent extractor paths; a failure falls through instead of aborting the job.
3. **Static + browser analysis** — bounded static parsing inspects `<video>`/`<source>`,
   Open Graph, JSON-LD and initial-state blocks; an optional headed browser watches live
   playback for what static analysis can't reach.
4. **Fuse, rank & inspect manifests** — candidates merge deterministically with provenance,
   then HLS/DASH manifests are parsed into variants and tracks.
5. **Plan & download** — a download starts only from an immutable `DownloadPlan` snapshot;
   FFmpeg finalizes the output, and container vs. codec compatibility is shown up front.

Every stage emits typed start, progress, evidence, completion, failure and cancellation events,
and any stage can be cancelled without leaving worker tasks, child tools or browser profiles locked.

## Architecture

MediaTrace uses a **hybrid process architecture**: a trusted .NET host and a supervised,
replaceable Python worker communicating over a versioned, framed stdio IPC contract. A worker
crash cannot corrupt the host process or the SQLite database.

```text
┌─ MediaTrace.App — WPF / Generic Host ───────────────────────┐
│  UI · navigation · localization · composition               │
├─ Application / Domain / Contracts ──────────────────────────┤
│  use cases · policy · state machines · immutable plans      │
├─ Persistence ── Security ──────── Downloads ────────────────┤
│  SQLite only    DPAPI/redaction   queue + finalization      │
├─ PythonBridge ───────────── Tooling ───────────────────────┤
│  supervisor + framed IPC    hashes + process lifecycle      │
└──────────────────────────── framed stdio protocol ─────────┘
                                     │
┌─ MediaTrace Python Worker ─────────▼────────────────────────┐
│  orchestration · extraction · browser · manifests           │
│  yt-dlp · Streamlink · Playwright · HTTPX/static parsers    │
│  FFmpeg / FFprobe (supervised descendants)                  │
└─────────────────────────────────────────────────────────────┘
```

**Tech stack:** WPF/.NET 10 · Python 3.13 · yt-dlp · Streamlink · Playwright (Chromium) ·
FFmpeg/FFprobe · SQLite · framed stdio IPC · DPAPI + redaction.

## Download & run

1. Download the latest **[portable ZIP release](https://github.com/jeiel85/media-trace/releases/latest)**
   (`MediaTrace-<version>-win-x64.zip`).
2. Unzip it anywhere.
3. Run **`MediaTrace.App.exe`**.

No Python, installer or extra tools are required — the worker, FFmpeg, Chromium and uv are bundled.

> [!NOTE]
> **Requirements:** Windows 11 x64.
> The build is **unsigned** (no code-signing certificate), so Windows SmartScreen may warn on
> first run. See [Release status](#release-status) for the current caveats.

## Build from source

Building the portable package requires Windows 11 x64, PowerShell 7.4+, .NET SDK 10.0.301,
Python 3.13 and uv 0.10.0, plus externally-provisioned FFmpeg, Chromium and uv binaries.

- Build the PyInstaller worker: [`scripts/build-python-worker.ps1`](scripts/build-python-worker.ps1)
- Assemble the release layout: [`scripts/build-portable-package.ps1`](scripts/build-portable-package.ps1)

The end-to-end pipeline (build → package → publish) is automated in
[`.github/workflows/release.yml`](.github/workflows/release.yml), triggered by pushing a
`vX.Y.Z` tag. See [`docs/design/13-packaging-and-toolchain.md`](docs/design/13-packaging-and-toolchain.md)
for the exact toolchain and layout.

## Release status

This is an early, unsigned build. Known caveats for the current release:

- **Unsigned** — no code-signing certificate; SmartScreen may warn on first run.
- **FFmpeg licensing** — the bundled FFmpeg is the GPL full build (gyan.dev). Per ADR-0009, an
  LGPL/shared build is required before any public redistribution.
- **`THIRD_PARTY_NOTICES.txt`** — currently a placeholder pending merged SBOM notices (MT-133).
- **Platform** — Windows 11 x64 only; macOS/Linux/mobile are non-goals for 1.0.

## Documentation

The full design bundle lives in [`docs/design/`](docs/design) — requirements, architecture,
domain model, analysis/download pipelines, security & privacy baseline, threat model, testing
strategy, packaging, and the traceability matrix. Start with
[`23-implementation-start-guide.md`](docs/design/23-implementation-start-guide.md).

A static landing page is prepared under [`docs/`](docs/index.html) (not yet published).

## License & notices

MediaTrace reuses mature open-source components under their respective licenses (yt-dlp,
Streamlink, Playwright, FFmpeg, and others); see the design bundle's OSS reuse and SBOM notes
in [`docs/design/28-open-source-reuse-catalog.md`](docs/design/28-open-source-reuse-catalog.md)
and [`docs/design/32-oss-compliance-and-sbom.md`](docs/design/32-oss-compliance-and-sbom.md).
The MediaTrace application itself is **proprietary** and is not currently released under an
open-source license — see [`LICENSE`](LICENSE). A source-release or public redistribution
decision requires a separate license, security and distribution review.
