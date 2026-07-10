# 00. Project Charter

## Product intent

MediaTrace is a local-only Windows desktop tool that discovers, explains and saves eligible media resources from web pages. It is designed for one operator and one Windows account, without telemetry, cloud backend, ads or account registration.

## Product boundary

Eligible media must be playable by the user in a MediaTrace-owned browser profile and must not show protected-media evidence. The product does not bypass access controls, DRM, CAPTCHA, paywalls, anti-bot systems or authentication requirements.

## Architecture objective

The product SHALL minimize custom media/web code by composing mature open-source dependency components behind replaceable ports. The WPF host owns durable state and policy. The Python worker owns change-heavy extraction and media integration. Neither side may bypass the versioned contract.

## Success criteria

- A developer can create the repository and begin GOAL 0 without redesign.
- A coding agent can implement one backlog issue using explicit inputs, outputs and tests.
- Core analysis works through more than one independent extractor path.
- A worker crash cannot corrupt the WPF process or SQLite database.
- Secrets are absent from logs, persisted public contracts and diagnostics.
- All runtime dependencies have a lock, source record, license record and SBOM entry.
- DRM/protected media is blocked before download planning.

## Non-goals for release 1.0

- DRM or encryption decryption
- CAPTCHA or anti-bot bypass
- browser credential import
- arbitrary Python package installation from the UI
- remote API/server mode
- playlist crawling by default
- transcoding presets in the standard UI
- macOS/Linux/mobile support
- browser extension
- distributed worker execution


## Repository and release posture

The MediaTrace application repository and application code remain private for the initial phase. Open-source libraries are reused under their licenses, but MediaTrace is not presented as an open-source project. A later source-release decision requires a separate license, security and distribution review.
