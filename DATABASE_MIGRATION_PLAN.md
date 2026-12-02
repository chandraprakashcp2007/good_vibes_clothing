# Database migration plan

## Source
- SQLite database: `data/good-vibes.db`
- Baseline integrity: `ok`
- Backup script: `scripts/backup_sqlite.py`
- PostgreSQL migration: `scripts/migrate_sqlite_to_postgres.py`
- PostgreSQL verification: `scripts/verify_database_migration.py`
- Schema: `migrations/001_initial.sql`

## Destination
Set `GV_DATABASE_URL` or `DATABASE_URL` to a provisioned PostgreSQL database. The application also accepts `DATABASE_URL=postgres://...` and normalizes it.

## Procedure
1. Back up SQLite with SQLite's online backup API.
2. Validate SQLite integrity.
3. Apply `migrations/001_initial.sql`.
4. Import tables in foreign-key-safe order.
5. Preserve IDs, text timestamps, password hashes, integer paise values and payment-proof references.
6. Reset serial sequences from inserted IDs.
7. Run `verify_database_migration.py`.
8. Start the application with `GV_DATABASE_URL`.
9. Keep SQLite unchanged until destination counts, foreign keys and critical workflows pass.

## Rollback
Do not delete or overwrite `data/good-vibes.db`. Restore the PostgreSQL configuration to SQLite only after retaining the destination and backup for audit.
