# GOOD VIBES Vercel and Supabase migration audit

Updated: 2026-12-01.

## Status

The read-only local audit and safe local runtime/storage implementation are complete. No Vercel project, Supabase database schema, bucket, production record, or Render service was changed. No deployment or data import was attempted.

Local `HEAD` is `f843fa218b42c45beb308d38c18b40f57a43c9f4`, matching `origin/main` at audit start. `origin` points to the requested `chandraprakashcp2007/demo-clothing-website-` repository. Read-only `git ls-remote` fetched `main`, but GitHub MCP denied repository access and the unauthenticated repository API returned 404; private visibility and push authorization could not be verified. The current implementation is uncommitted and was not pushed.

The Vercel CLI was run locally with `vercel dev --local`; no account link or hosted project was created. No Supabase DSN, service-role key, Vercel account authorization, or hosted-project credentials are available. The Supabase catalog and Storage buckets therefore remain uninspected.

## Runtime and routing

`server.py` still owns the business rules and extends `BaseHTTPRequestHandler` as `H`. Its module import does not start `ThreadingHTTPServer`. `api/index.py` provides a WSGI bridge that instantiates the existing handler in memory; no server or thread pool is started in the function. The Vercel `handler` and `app` entrypoints point at this bridge because the current local Vercel dev runtime rejected the direct handler-class entrypoint, although Vercel's Python Functions documentation supports `BaseHTTPRequestHandler` subclasses.

`vercel.json` rewrites all incoming paths to the Python function (`api/index.py`, served at `/api`), includes `web/**` files needed by `H.send_file()`, sets the verified Mumbai region (`bom1`), and caps function duration at 30 seconds. Local `vercel dev` checks passed for storefront HTML, `/api/products`, static JavaScript, `/healthz`, HEAD, owner login and secure cookie, owner-only authorization, category POST/PATCH/DELETE, product image upload/read, and database persistence across requests. All requested method paths were exercised.

Production/Preview initialization is once per process, requires secure cookies, a PostgreSQL DSN, the configured Supabase Storage service key, and both correctly private/public buckets. It does not run schema migrations, seed products/coupons, or rewrite existing application data on cold start. A bootstrap owner is created transactionally only when no owner exists; missing first-run credentials cause initialization to fail. The bootstrap variables must be manually removed after the owner changes the password.

The function bridge caps request bodies at 4,500,000 bytes, below Vercel's function request limit; the app's 3 MB raw image cap produces a smaller Base64 JSON body. Local rate-limit dictionaries remain process-local and are not globally consistent across serverless instances.

Official references: [Python `/api` functions](https://vercel.com/docs/functions/runtimes/python/api-directory), [Vercel regions](https://vercel.com/docs/regions), and [function limits](https://vercel.com/docs/functions/limitations).

## PostgreSQL and Supabase

The adapter now disables psycopg prepared statements (`prepare_threshold=None`), enforces TLS when `SUPABASE_URL` or a hosted Vercel environment is present, and retains per-request connection closure and explicit transactions. Server-side code uses `SUPABASE_SERVICE_ROLE_KEY`; no frontend code receives it.

The local migration source remains SQLite. A read-only catalog inspector now reports relations/counts, columns, constraints/FKs, indexes, table RLS flags, and policies for the requested project. It is intentionally read-only and refuses to run unless `SUPABASE_URL` identifies project `eguuvoviirikhsuqoxkn` and an authorized DSN is supplied.

Task-supplied target counts (not independently verified): 56 products, 634 variants, 5 coupons; zero customers, orders, admin users, proofs, and product-image records. An extra `product_images` table is reported. These totals do not identify column mappings, key equality, constraints, RLS policy, or indexes. Do not apply `migrations/001_initial.sql` to this pre-existing schema or run the old non-empty-target importer.

Schema reconciliation, a resumable conflict-refusing database merge, duplicate/orphan/FK checks on the target, sequence synchronization, and PostgreSQL/concurrency tests remain blocked on authorized target catalog access and a disposable PostgreSQL DSN. No target migration file has been guessed or applied.

## Permanent file storage

`storage_adapter.py` performs server-only Supabase Storage REST operations. `product-images` must be public and `payment-proofs` must be private; function startup checks both settings. Product URLs retain `/uploads/products/<generated-name>.<ext>`. Proofs are fetched only after owner authentication and returned through the existing Base64 API shape; no public proof URL is generated. Client paths are not accepted. Existing order/phone ownership checks, image signature/type/extension checks, and 3 MB cap remain in place.

`scripts/migrate_storage.py` creates and integrity-checks a full SQLite backup before uploads, reads the source SQLite file read-only, transfers only referenced images/proofs, refuses unsafe references and conflicting remote objects, verifies uploaded bytes, and never deletes originals. `--create-buckets` is explicit. No upload or bucket operation was run because credentials are unavailable.

## Source and backup verification

The source and existing backup were rechecked read-only after local runtime tests. All 25 tables and rows match exactly; source integrity is `ok`; there are no foreign-key violations. Counts remain 56 products, 634 variants, 4 orders, 2 customers, 1 admin, 5 coupons, and 4 proof references. All four referenced proof files remain present. There are zero current product-image references. The only test database used by `vercel dev` was a separate `/tmp` SQLite database.

## Commercial-use and deployment blocker

Vercel's [Terms of Service, Hobby Plan section](https://vercel.com/legal/terms#hobby-plan) restricts Hobby use to personal or non-commercial use. GOOD VIBES is a commercial storefront, so the requested Vercel Hobby production deployment is not permitted by those terms. A paid Pro plan would require explicit authorization and is outside the no-paid-resources instruction. No project was created or deployed.

The existing Supabase plan, database persistence limits, available storage, and commercial terms also cannot be confirmed without account access. Do not switch production traffic or retire Render. `good-vibes-billing-pro` was not accessed or changed.

## Files changed for this phase

- `api/index.py`, `vercel.json`, `.python-version`
- `server.py`, `db_adapter.py`, `storage_adapter.py`
- `scripts/backup_sqlite.py`, `scripts/inspect_supabase_schema.py`, `scripts/migrate_storage.py`
- `tests/test_db_adapter.py`, `tests/test_storage_adapter.py`, `tests/test_storage_migration.py`, `tests/test_vercel_runtime.py`
- `.env.example`, `.gitignore`
- this audit and the status/report files listed in `BUILD_PROGRESS.md`
