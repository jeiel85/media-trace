# ADR 0015: Centralize network targets and media-tool protocols

## Status

Accepted.

## Decision

All engines use one public-target policy for initial URLs, redirects and derived resources. Remote manifests are parsed and rewritten before FFmpeg/FFprobe use. Media-tool protocol access is generated per plan from a minimal allowlist.

## Consequences

Some otherwise playable sites may be blocked until an explicit, reviewed exception exists. The application gains a consistent SSRF and local-file-access boundary across Python HTTP, browser analysis and native media tools.
