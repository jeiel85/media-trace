# ADR 0005: Use Microsoft.Data.Sqlite without an ORM

**Status:** Accepted

## Decision

Use explicit SQL, repository interfaces, and numbered migrations.

## Consequences

More mapping code but predictable schema, simpler deployment, and no change tracking complexity for snapshot-heavy local data.
