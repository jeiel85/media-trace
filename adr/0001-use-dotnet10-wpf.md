# ADR 0001: Use .NET 10 WPF

**Status:** Accepted  
**Date:** 2026-07-10

## Context

The product is Windows-only, needs mature desktop file/process/window integration, long-running queues, localization, and stable MVVM support.

## Decision

Use WPF targeting `net10.0-windows` with Generic Host and CommunityToolkit.Mvvm.

## Consequences

- Windows-only release.
- Straightforward process/file integration and mature tooling.
- Browser remains a Playwright-managed external window rather than an embedded cross-platform UI.
