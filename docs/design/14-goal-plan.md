# 14. Sequential GOAL Plan

## GOAL 0 — Dual-toolchain repository shell

Create WPF solution, Python uv project, architecture tests, reviewed lock workflow and CI skeleton. Exit: both shells build/test, Windows wheel-only frozen sync passes, and no feature network calls occur.

## GOAL 1 — Domain, contracts and persistence

Implement typed IDs, state machines, canonical contracts, migrations and repositories. Exit: host state is deterministic and worker-independent.

## GOAL 2 — Security, redaction and worker supervision

Implement DPAPI, secure leases, path safety, process tree control and `IPythonWorkerSupervisor`. Exit: synthetic worker can start/cancel/crash/recycle safely.

## GOAL 3 — IPC and Python worker foundation

Implement framing, Pydantic envelopes, handshake, capabilities, operation registry, self-test and structured stderr. Exit: unpackaged and PyInstaller-packaged worker contract/smoke tests pass without system Python.

## GOAL 4 — yt-dlp and Streamlink adapters

Embed both Python APIs, normalize candidates/errors/progress and prove independent fallback fixtures. Exit: no CLI JSON parsing required for primary path.

## GOAL 5 — Static, HLS and DASH analysis

Implement HTTPX/selectolax, JSON-LD/JMESPath, m3u8 and safe DASH mapping. Exit: synthetic direct/HLS/DASH fixtures pass and encryption is blocked.

## GOAL 6 — Playwright Python browser analyzer

Implement ephemeral-by-default profile lifecycle, secure Chromium launch, headed flow, central network/frame/media evidence and protected-media instrumentation. Exit: fixture browser tests and cleanup/cancel pass.

## GOAL 7 — Candidate fusion and complete analysis orchestration

Merge provenance, score explainably, inspect manifests and return one immutable analysis snapshot. Exit: engine conflicts/fallbacks are deterministic.

## GOAL 8 — Analyze UI

Build URL, progress, browser guidance, candidate/evidence, format and protected-state UI. Exit: accessible Korean/English flows complete.

## GOAL 9 — Download planning and Python engines

Implement immutable plan, HTTPX resume, yt-dlp/Streamlink execution, FFmpeg mux and FFprobe validation. Exit: synthetic media downloads complete without secret leakage.

## GOAL 10 — Queue, history, recovery and diagnostics

Implement scheduler, interrupted recovery, library, retention and redacted diagnostic ZIP. Exit: crash/restart scenarios pass.

## GOAL 11 — First-party adapters and declarative rules

Implement the explicit built-in adapter registry, bounded JMESPath/CSS rules, conformance kit and status UI. Exit: external plugin discovery is absent and adapter failure cannot bypass policy or suppress generic analyzers.

## GOAL 12 — Hardening and quality

Property tests, fuzz/framing tests, performance budgets, accessibility, localization, vulnerability audits and failure injection. Exit: all quality gates pass.

## GOAL 13 — Packaging, OSS compliance and release

Build the PyInstaller onedir worker from the reviewed spec, stage local Chromium/tools, generate installer, hashes, SBOMs/notices and run clean-VM tests. Exit: release acceptance checklist complete.

## Gate rules

GOALs are sequential. A later GOAL may create a spike only when documented, but production code cannot bypass unmet security/contract gates.


## GOAL 14 — Private-v1 security closure and final acceptance

Correct cross-language contracts, harden IPC/redaction/network/browser/manifest/tool boundaries, remove external plugins and Deno, enforce lease-only worker output, implement Job Object containment, freeze uv/tool inputs and pass clean Windows 11 x64 acceptance. This GOAL is mandatory before any real logged-in website test or release candidate.
