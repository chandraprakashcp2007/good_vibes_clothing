# GOOD VIBES Vercel/Supabase database migration report

Updated: 2026-12-01.

## Status

**No Supabase schema or data was changed. No SQLite records or files were imported.** The required read-only inventory could not run because no authorized Supabase URL/DSN is configured. The task-supplied Supabase counts below are not independently verified.

The target already contains products, variants, coupons, and an additional `product_images` table. The current initial migration and non-empty-target SQLite importer are not safe reconciliation tools for that database. No additive target migration or database merge has been authored from guessed columns.

## Before/after counts

| Entity | Local SQLite before | Supabase before (task supplied) | Supabase after this work |
|---|---:|---:|---:|
| Products | 56 | 56 | Not queried; unchanged by this work |
| Variants | 634 | 634 | Not queried; unchanged by this work |
| Coupons | 5 | 5 | Not queried; unchanged by this work |
| Customers | 2 | 0 | Not queried; unchanged by this work |
| Orders | 4 | 0 | Not queried; unchanged by this work |
| Admin users | 1 | 0 | Not queried; unchanged by this work |
| Payment proofs | 4 | 0 | Not queried; unchanged by this work |
| Product-image references/rows | 0 local references | 0 `product_images` rows | Not queried; unchanged by this work |

The source and existing backup were independently rechecked read-only: 25 tables, identical rows, SQLite integrity `ok`, zero source FK violations. The existing backup is `data/backups/good-vibes-20261201-132943.db` (SHA-256 `80378702148c1e993a1d7bd3bd30756ab520377816d1dfb7e7a834cd19d3b05b`). All four local payment-proof references still have files in `data/proofs/`. The source DB, backup, and proofs remain unchanged.

## Validation status

| Check | Result |
|---|---|
| Local/backup row comparison | Passed; exact match across all rows/tables |
| Source duplicate/key checks | Source row set is unchanged; target comparisons unavailable |
| Source foreign keys | Passed; 0 violations |
| Supabase duplicates, orphan rows, foreign keys, indexes, constraints, RLS | Not run; authorized catalog access missing |
| PostgreSQL migration, sequence sync, transaction and concurrency rehearsal | Skipped; no authorized disposable PostgreSQL DSN |
| Supabase Storage bucket visibility/existence | Not inspected |
| Proof/image upload and remote object verification | Not run; Storage credentials missing |
| Customer/owner flow against Supabase | Not run |

The local Vercel runtime used an isolated `/tmp` SQLite database. It did not use or alter the source database.

## Implemented safe tooling

- `scripts/inspect_supabase_schema.py` is read-only and inventories tables/relations, counts, columns, constraints and foreign keys, indexes, RLS flags, and policies. It refuses to run unless `SUPABASE_URL` identifies project `eguuvoviirikhsuqoxkn` and an authorized database DSN is supplied.
- `scripts/migrate_storage.py` creates and integrity-checks a full SQLite backup before upload, reads SQLite in read-only mode, discovers only DB-referenced local assets, rejects unsafe references or mismatched proof metadata, refuses to overwrite different remote content, verifies uploaded bytes, and never deletes local files. Bucket creation requires explicit `--create-buckets`.
- A safe, resumable database importer is deliberately **not** implemented yet: target columns, IDs, key conflicts, constraints, product-image ownership, and RLS are unknown. Writing target SQL or import mappings before inspection could corrupt or duplicate the existing rows.

Neither tool was run against Supabase; only offline/unit tests were run. No report contains database credentials or private proof contents.

## Rollback and next steps

There is nothing to roll back on Supabase: no schema, row, bucket, or object changes were made. Preserve the existing source DB, backup, and proof files.

Before any database import:

1. Provide authorized read-only access for the requested project's catalog inventory and an authorized disposable PostgreSQL DSN for rehearsal.
2. Compare stable IDs and unique keys for every existing product, variant, coupon, and `product_images` row; reconcile table/column/constraint/RLS differences without dropping or truncating data.
3. Implement and test a resumable conflict-refusing merge and full verifier for the inspected schema.
4. Create/verify the private proof bucket and public product-image bucket; run the file transfer tool and byte/reference verification while preserving originals.
5. Take a new full source backup immediately before the approved migration; compare row counts, values, FK integrity, sequences, and remote object references before any traffic switch.

No deployment should use the existing Supabase project until those checks pass and the account owner confirms its persistence and commercial-use terms.
