# ADR 0006: Per-user application and runtime directories

**Status:** Accepted

## Decision

Install without elevation under the user's local application directory. Store browser profiles, tools, logs, SQLite, and temp data under LocalAppData.

## Consequences

No admin requirement; each Windows user has isolated profiles/data. Runtime tool storage must be writable yet hash-verified before execution.
