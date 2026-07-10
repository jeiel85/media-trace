# 37. Optional Python Capability Packs

## Purpose

The core worker stays focused on locating, classifying and safely saving media. Python is also a practical extension surface for post-download analysis, but large native libraries and ML models must not be forced into every installation. Optional capabilities therefore ship as **reviewed, separately locked worker packs** rather than arbitrary runtime packages.

A pack is enabled only when it has:

- an independent `uv.lock` and Windows x64 wheel audit;
- a PyInstaller spec and packaged smoke test;
- a declared disk/RAM/VRAM budget;
- an offline fixture suite;
- SPDX/license records and SBOM;
- a host capability flag and versioned IPC contract;
- no automatic model or executable download at runtime.

## Pack A — Subtitle toolkit

**Target:** first optional pack after release 1.0.

Potential reusable projects:

- `webvtt-py` for WebVTT parsing and segment handling;
- `pysubs2` for SRT/ASS/SSA/WebVTT conversion and timing operations;
- `charset-normalizer` for bounded text-encoding detection.

Capabilities:

- preserve original subtitle files;
- normalize selected tracks to UTF-8 SRT or WebVTT;
- offset/retime subtitles by an explicit user value;
- detect malformed cues and overlap;
- merge segmented WebVTT after validating cue order;
- attach compatible subtitle tracks through FFmpeg without altering the video stream.

The pack must never silently rewrite the only source subtitle. Original and normalized files remain distinguishable.

## Pack B — Thumbnail and duplicate inspection

Potential reusable projects:

- Pillow for bounded image decoding and normalization;
- ImageHash for perceptual thumbnail hashes;
- `blake3` or the standard `hashlib` implementation for file fingerprints.

Capabilities:

- validate and normalize downloaded thumbnails;
- generate a contact sheet through FFmpeg, with Pillow used only for bounded composition;
- detect likely duplicate downloads using exact file hash plus perceptual thumbnail similarity;
- expose evidence and thresholds instead of automatically deleting files.

Image decoding runs with pixel-count, dimensions and input-byte limits to avoid decompression bombs.

## Pack C — Scene and chapter analysis

Potential reusable projects:

- PySceneDetect for content-aware and threshold scene detection;
- OpenCV only when the locked wheel and bundled native libraries pass the compatibility gate;
- FFmpeg/FFprobe as the preferred decode/probe path when equivalent functionality exists.

Capabilities:

- generate candidate chapter markers;
- create scene thumbnails;
- export chapter JSON and optional FFmetadata;
- allow the user to review and edit detections before embedding chapters.

This pack is not part of the critical download path. Failure never invalidates an otherwise verified download.

## Pack D — Local transcription

Potential reusable projects:

- faster-whisper with CTranslate2 for local transcription;
- Silero VAD or the VAD supplied by the selected transcription stack;
- pysubs2 for subtitle output.

Capabilities:

- transcribe a downloaded local file after explicit opt-in;
- generate timestamped SRT/VTT/TXT;
- choose CPU, CUDA or disabled execution based on a capability probe;
- keep source audio and transcript local.

Controls:

- model files are user-installed or shipped as a separately reviewed artifact; no silent model download;
- the UI displays model size, expected hardware, language and estimated resource use;
- transcription is a separate job class with its own cancellation, temp directory and retention policy;
- no cloud inference fallback exists.

## Pack E — Developer network diagnostics

Potential reusable project:

- mitmproxy, **developer-only and never enabled by default**.

This pack exists solely for diagnosing an owned test site when Playwright events are insufficient. It requires a dedicated disposable browser profile and explicit local CA consent. The release application does not install a root certificate and does not intercept unrelated applications.

## Optional external download accelerator

`aria2c` may be evaluated as an external, separately licensed accelerator for large direct files or segment batches. It is not selected merely because it is open source. It must outperform the HTTPX/yt-dlp path in repeatable fixtures, support cancellation and bounded logging, and satisfy GPL distribution obligations before inclusion.

## Pack isolation model

```text
MediaTrace.App
  └─ MediaTrace.PythonBridge
       ├─ Core Worker (required)
       ├─ Subtitle Worker Pack (optional)
       ├─ Inspection Worker Pack (optional)
       └─ Transcription Worker Pack (optional, large)
```

Each executable advertises capabilities during handshake. The host does not import pack code in-process and never assumes a pack is present. Jobs store the exact pack version and model/tool inventory used.

## Decision rule

A Python library is accepted when it replaces substantial protocol/domain work or provides a mature algorithm that would be expensive to validate internally. A dependency is rejected when it merely wraps an existing command, duplicates another parser, requires uncontrolled runtime downloads, lacks an auditable Windows build, or broadens the attack surface more than the feature justifies.

## v4.0 scope rule

Optional subtitle, image, scene and transcription packs remain separate, user-installed, version-locked capability bundles. Deno/EJS and external code plugins are not capability packs in private v1 and are excluded. No model or optional package downloads automatically.
