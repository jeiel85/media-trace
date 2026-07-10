# ADR 0003: Use Playwright headed persistent Chromium context

**Status:** Accepted

## Decision

Use a MediaTrace-owned Playwright persistent profile and headed Chromium for login/manual playback analysis.

## Consequences

Reliable network/frame/event instrumentation and deterministic E2E tests. Browser binaries must match the pinned Playwright package. The window is separate from WPF in v1.
