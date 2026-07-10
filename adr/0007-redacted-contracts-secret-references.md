# ADR 0007: Persist redacted contracts and secret references

**Status:** Accepted  
**Date:** 2026-07-10

## Decision

Analysis/result/plan/error JSON contains redacted URLs and `SecretReferenceId` values only. Raw signed URLs, headers, and cookies live in DPAPI-protected records or the MediaTrace browser profile and are accessed through short-lived leases.

## Consequences

Contracts remain safe for normal DB storage and diagnostic export. Download execution must resolve leases and handle expiry/reanalysis explicitly.
