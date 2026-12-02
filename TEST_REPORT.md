# Test report

Updated: 2026-12-02.

## Passed local regression suites

| Command | Result |
|---|---:|
| `python3 tests/test_owner.py` | 231 passed |
| `python3 tests/test_offers.py` | 107 passed |
| `python3 tests/test_order_tracking.py` | 35 passed |
| `python3 tests/browser_test.py` | 109 passed |
| `python3 tests/browser_offers_test.py` | 41 passed |
| `python3 tests/browser_notify_test.py` | 26 passed |
| `python3 tests/browser_tracking_test.py` | 9 passed |
| `python3 tests/browser_my_orders_test.py` | 22 passed |
| `python3 -m unittest tests.test_db_adapter tests.test_storage_adapter tests.test_storage_migration tests.test_vercel_runtime -v` | 20 passed |

Totals: **600 checks/tests passed** (373 API/concurrency, 207 browser, 20 adapter/storage/Vercel unit tests).

The first run of `browser_test.py` had a transient Playwright click timeout while opening a payment proof. Rerunning the complete browser suite passed all 109 checks.

## Vercel development runtime

Using `npx vercel@latest dev --local` without linking or creating a Vercel project, 12 HTTP smoke checks passed against a disposable `/tmp` SQLite database:

- storefront HTML, product listing and variants, static JavaScript, `/healthz`, and HEAD
- owner login, `Secure` cookie, authenticated owner API, and anonymous owner denial
- state persistence across separate requests
- category POST/PATCH/DELETE
- product image upload and public retrieval

The first local CLI attempt exposed that its current dev runtime did not detect a direct `BaseHTTPRequestHandler` class; the `api/index.py` WSGI bridge was added around the existing handler and then passed the actual CLI checks. This used local filesystem storage, not Supabase Storage, and is not a production deployment test.

## PostgreSQL and Supabase

`python3 -m unittest tests.test_postgres_integration -v` skipped all 3 integration cases because `GV_TEST_DATABASE_URL` is unavailable. PostgreSQL schema application, Supavisor transaction pooling, persistence, concurrency, and SQLite-copy migration are **not verified**.

Supabase catalog, bucket policy, storage upload, and database/customer/owner integration tests were not run because no authorized Supabase URL, DSN, or service-role key is configured. The source SQLite/backup check is reported separately in `VERCEL_DATABASE_MIGRATION_REPORT.md`.

## Validation

- Python `compileall` and `vercel.json` JSON parsing passed during focused checks.
- `git diff --check` passed.
- No production deployment, live checkout, production owner login, or customer/owner URL is claimed.

## Local Cloudflare Worker/D1 validation

| Command/check | Result |
|---|---:|
| `npm run typecheck:worker` | passed |
| `npm run test:worker` | 6 passed against isolated disposable D1 |
| `npm run build:worker` | passed; storefront, owner, tracking, CSS/JS and logo assets emitted |
| `python3 -m unittest tests.test_db_adapter tests.test_storage_adapter tests.test_storage_migration tests.test_vercel_runtime tests.test_supabase_schema_inspector -v` | 28 passed |
| `cf dev` GET `/`, `/owner-login`, `/owner-login.js`, `/track`, `/my-orders`, `/healthz`, `/api/products` | HTTP 200 |
| `cf dev` invalid checkout POST | HTTP 400 |
| `cf dev` anonymous owner PATCH/DELETE | HTTP 401 |
| Local D1 migration `0001_good-vibes_core.sql` with `--local` | applied to development-only simulator |

The local Cloudflare database was initialized with a development-only ID and
`dev.remote: false`; it contains no imported business data. The build, dev
server, and tests did not access the populated production D1 or deployed
Worker. PostgreSQL integration, Supabase, R2 object persistence, staging, and
production remain unverified.

`python3 -m pytest -q` is not a supported test command for the repository's
self-executing browser scripts: one script printed 22 passing checks and then
called `sys.exit()` during pytest collection; pytest exited 3. Use the direct
test commands listed in `README.md` and above.
