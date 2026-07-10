# ADR 0016: Treat the Python worker as supervised, not sandboxed

## Status

Accepted.

## Decision

The Python worker isolates crashes, dependencies and cancellation, but it is not claimed to isolate a hostile process from the current Windows user. The host minimizes data and paths passed to it, places the process tree in a Job Object, and treats worker compromise as a residual same-user risk.

## Consequences

Security documentation remains accurate. Stronger isolation such as AppContainer or a separate identity may be investigated later, but is not implied by Private v1.
