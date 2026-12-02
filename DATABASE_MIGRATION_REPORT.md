# Database migration report

Status: **Source and backup verified; PostgreSQL destination import not performed.**

## Source and backup verification
The live SQLite file was read-only during this verification. Every row in every source table was compared with the existing backup in primary-key order.

| Item | Source | Backup |
|---|---:|---:|
| SQLite integrity | `ok` | `ok` |
| Tables | 25 | 25, identical table set |
| Products | 56 | 56 |
| Variants | 634 | 634 |
| Orders | 4 | 4 |
| Customers | 2 | 2 |
| Owner accounts | 1 | 1 |
| Coupons | 5 | 5 |
| Payment-proof references | 4 | 4 |
| Row differences | 0 | — |
| Source foreign-key violations | 0 | — |
| Referenced proof files present | 4 of 4 | proof files remain in `data/proofs/` |

- Source: `data/good-vibes.db`
- Backup: `data/backups/good-vibes-20261201-132943.db`
- Backup SHA-256: `80378702148c1e993a1d7bd3bd30756ab520377816d1dfb7e7a834cd19d3b05b`
- Existing proof files were not moved or modified.

## PostgreSQL destination
No destination was available: the machine has no PostgreSQL server, Docker executable, PostgreSQL service, or configured database DSN. No source data was imported into a remote or test destination.

## Implementation and remaining verification
- `migrations/001_initial.sql` is versioned and applied by the app's PostgreSQL startup path.
- `scripts/migrate_sqlite_to_postgres.py` backs up and checks the source, then imports from that backup snapshot (not the live source), checks referenced proof files, applies schema, refuses to import into any non-empty application tables, imports in dependency order, and resets serials.
- `scripts/verify_database_migration.py` compares every source row and table count, checks unvalidated foreign keys, and checks local proof references.
- The scripts have not been executed against PostgreSQL. Actual destination counts, sequence behavior, foreign-key validation, and proof viewing therefore remain **unverified**.
- The importer leaves proof files in place; deployment to different storage still requires a separately verified copy of all referenced proof files.
