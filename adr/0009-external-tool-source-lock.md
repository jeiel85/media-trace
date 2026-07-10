# ADR 0009: Lock external tool source, version, hash, and license

**Status:** Accepted  
**Date:** 2026-07-10

## Decision

Production bundled yt-dlp/FFmpeg/FFprobe binaries are accepted only through a locked manifest containing exact version, approved source, SHA-256, and license notice. Template hashes cannot execute.

## Consequences

The FFmpeg Windows distributor/build must be selected before packaging. Updates are staged, tested, switched atomically, and reversible.
