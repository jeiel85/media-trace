# ADR 0008: Do not claim forensic secure deletion

**Status:** Accepted  
**Date:** 2026-07-10

## Decision

MediaTrace minimizes secret lifetime, applies ACLs, closes handles, deletes temporary files, and runs retention cleanup. It does not describe deletion as guaranteed secure erasure on SSDs, journaling file systems, snapshots, or backups.

## Consequences

Privacy wording remains accurate. Stronger deletion requirements would require a separately designed encrypted temporary store or full-disk threat model.
