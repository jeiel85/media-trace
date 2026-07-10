# Database Migrations

- File name: `NNNN_description.sql`.
- Applied migrations are immutable; correction requires a later migration.
- The runner calculates SHA-256 after normalizing line endings and records it in `schema_migrations`.
- The `REPLACED_BY_MIGRATION_RUNNER` token in migration 0001 is replaced by a parameterized insert/check performed by the runner; production code must not persist the token.
- Before migration, close queue workers and create a timestamped backup.
- On failure, restore backup and open read-only recovery mode.
- Migration tests run from empty DB and from every supported prior fixture DB.
