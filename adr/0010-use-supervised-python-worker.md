# ADR 0010 — Use a supervised Python worker

Status: Accepted

## Context

Web extraction and media tooling have strong Python ecosystems and change faster than the desktop product shell.

## Decision

Keep WPF/.NET as trusted host and place extraction, browser automation, manifest analysis and media execution in a supervised Python process using versioned framed stdio IPC.

## Consequences

Positive: maximum open-source reuse, crash isolation, simpler extractor updates. Negative: packaging size, cross-language contracts and worker lifecycle complexity. SQLite and final policy remain host-owned.
