# ADR 0002: Isolate yt-dlp and FFmpeg as child processes

**Status:** Accepted

## Decision

Use official/approved executables through one hardened process runner. Do not embed yt-dlp Python runtime or FFmpeg native APIs in release 1.0.

## Rationale

Updates and crashes remain isolated; command behavior is reproducible; licensing/tool versions can be tracked independently.

## Consequences

Progress parsing and temporary request-context transfer require explicit contracts. Tool integrity and cancellation are release-critical.
