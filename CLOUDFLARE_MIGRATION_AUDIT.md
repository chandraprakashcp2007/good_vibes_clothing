# GOOD VIBES Cloudflare Migration Audit

Audit date: 2026-12-02

## Status

This is an inventory and compatibility audit, not a completed migration. No
Cloudflare resources were modified, and no remote database changes, data
imports, or deployments were made. Read-only reconnaissance has now confirmed
pre-existing Cloudflare resources, including a populated D1 database and
active Worker. The existing Vercel deployment remains untouched and is
retained as a rollback target.

**Local implementation update (2026-12-02):** a local Cloudflare Worker/D1
port, static asset configuration, and disposable D1 migration now exist and
have passed focused local checks. This did not alter remote Cloudflare
resources, source data, Vercel, or Render. See the implementation addendum
below; migration and deployment remain blocked.

The current Vercel production `GET /healthz` returned HTTP 500 during this
audit. This confirms the reported outage but does not identify its database
root cause.

## Repository and application

- Repository: `chandraprakashcp2007/demo-clothing-website-`
- Working directory: `/Users/sudharsanh/Downloads/good-vibes`
- Audited local commit: `fef800bbbfe7eb19588973899c6dad259cd23b87`
- The project is an existing Python application. `server.py` uses a
  synchronous `BaseHTTPRequestHandler`, SQLite/PostgreSQL database access, and
  serves the existing HTML/CSS/JavaScript storefront and owner UI.
- `db_adapter.py` contains the SQLite/PostgreSQL abstraction. PostgreSQL uses
  SQL and initialization behavior that cannot be assumed compatible with D1.
- The repository has no Prisma schema or Wrangler configuration. It includes
  Vercel and Railway deployment configuration. Local Cloudflare Worker
  configuration and npm workspaces were subsequently added under `cloudflare/`
  and `web/`; they do not establish lineage with the existing deployed Worker.
  No Render configuration was found in the repository; a Render-hosted
  database or service cannot be inspected from local files.
- The previous `good-vibes/rebuild-vercel-cloudflare` Git branch contains a plan
  document, not a working Cloudflare implementation.
- Existing UI/API code and static assets are reusable inputs, but the current
  synchronous Python HTTP/database path is not a drop-in D1 Worker backend.
  D1 calls from Workers are asynchronous binding operations. A D1-backed
  implementation needs an explicit API/data-access port and should retain the
  existing browser API contract.

### Likely source files for a staged implementation

These are candidates, not an instruction to rewrite unrelated application
code:

- `server.py`, `db_adapter.py`, and existing route/business-logic tests:
  document and port the API contract and critical business workflows to an
  asynchronous Worker data layer.
- `web/`: serve the existing frontend as static assets, changing API URLs
  only where the current contract requires it.
- `cloudflare/worker.ts` and `web/cloudflare.config.ts`: local Worker/D1
  implementation and guarded development/staging configuration. Product-image
  and payment-proof R2 bindings are not configured.
- New versioned D1 migrations and an idempotent importer: create the validated
  D1 schema and import a verified source snapshot.
- New R2 migration/verification tooling: copy, verify, and retain original
  asset files.
- `BUILD_PROGRESS.md` and migration documentation: record verified outcomes
  and blockers.

## Local database inventory

Source: `data/good-vibes.db` (left unchanged). The database has 25 application tables
and 757 rows total:

| Table | Rows |
|---|---:|
| products | 56 |
| variants | 634 |
| categories | 10 |
| coupons | 5 |
| customers | 2 |
| orders | 4 |
| order_items | 4 |
| order_history | 11 |
| order_tracking_history | 4 |
| admin_users | 1 |
| admin_sessions | 1 |
| audit_logs | 8 |
| notifications | 10 |
| payment_proofs | 4 |
| campaigns | 0 |
| customer_order_notifications | 0 |
| messages | 0 |
| offers | 0 |
| order_offers | 0 |
| payment_events | 0 |
| payments | 0 |
| return_requests | 0 |
| reviews | 0 |
| settings | 3 |
| coupon_redemptions | 0 |

Additional verified facts:

- Product stock totals 4,730 units; 105 variants have zero stock.
- All five coupons are active; recorded uses and coupon-redemption rows are
  currently zero.
- Three orders are payment-pending; one is delivered/verified.
- Product IDs, SKUs, variant composite keys, coupon codes, and order IDs have
  no duplicates in the local source.
- SQLite integrity check passed; foreign-key check found zero violations.
- There are zero current orphaned `order_items.product_id` and
  `order_items.variant_id` values, but those two logical relationships are not
  declared as foreign keys in the existing SQLite schema. A destination schema
  should validate and enforce them.
- Owner authentication uses PBKDF2-HMAC-SHA256 with 200,000 rounds. The
  existing owner record and hash were preserved in backups; no password or
  hash was printed. The owner password has not been tested because it is not
  available to the migration process.
- Settings keys are `free_shipping_threshold`, `low_stock_threshold`, and
  `shipping_fee`. Their values are not reproduced here.

## Files and asset inventory

- Local payment proofs: 4 files, 4,655,849 bytes, under `data/proofs/`.
- Product upload directories `data/uploads/` and `uploads/` are absent.
- No product image references were found in the local product data. There is
  no separate local `product_images` table.
- `web/` contains 14 files, 575,416 bytes, including the original logo and
  static storefront assets. These files were retained in the external archive.
- Payment configuration includes the existing static/manual payment flow and
  QR-related storefront content. No live merchant credentials were copied or
  reported. Runtime Vercel environment values were not accessible for audit.
- Payment-proof files must remain private after migration. Product images may
  be public; payment proofs need owner-authorized access, such as a
  short-lived signed URL or authenticated Worker proxy.

## Verified backup

Before any migration work, an external archive was created at:

`/Users/sudharsanh/Downloads/good-vibes-recovery-20261202-001104`

It includes a SQLite online-backup copy, the previous SQLite backup, payment
proof files, `web/` assets, `seed.json`, and a Git source archive. The archive
manifest is `MANIFEST.json`.

Verification performed:

- All 25 database tables were compared row-for-row against the source:
  zero differences.
- Source and archived SQLite integrity checks both returned `ok`.
- Source foreign-key check found zero violations.
- A separate restore copy passed integrity and table-count checks.
- All archive checksums verified.
- Original database and source asset files were not modified by the backup
  process.

This backup covers the available local source only. It does **not** establish
that the inaccessible Supabase database or its Storage buckets match this
copy.

## Remote sources and blockers

- **Supabase PostgreSQL:** project reference `eguuvoviirikhsuqoxkn` is known
  from prior project context, but no authorized read-only connection or
  Supabase Storage inventory was available. Remote schema, row counts, owner
  account state, and object inventory remain unverified. Do not import based
  only on local counts until this source is inventoried.
- **Cloudflare:** `npx cf@latest auth whoami` is now verified against account
  `6e595806e13901552bfaefbf3a3c39cf`. Read-only inventory found the existing
  D1 database `good-vibes-production` and Worker `good-vibes-store-production`; no Pages
  projects were returned. D1 is populated (53 non-internal tables, 408 rows
  including its 29-row migration ledger). Its counts and schema materially
  differ from local SQLite; see
  [GOOD VIBES_SOURCE_OF_TRUTH_REPORT.md](./GOOD VIBES_SOURCE_OF_TRUTH_REPORT.md). R2 bucket
  listing failed with HTTP 403 / error 10042 because R2 must be enabled in the
  dashboard. R2 was not enabled. The active Worker has D1 `DB` and static
  `ASSETS` bindings, but no R2 binding. Its `standard` usage model is a billing
  risk; subscription listing was empty and the dashboard redirected to login,
  so the actual account plan remains unverified. No resource was created,
  modified, or deployed.
- **Vercel:** current production health endpoint returned HTTP 500. Vercel
  environment values are not available to this local audit; no credentials
  were revealed or changed.
- **Owner verification:** an owner-controlled login test is required after a
  staged migration. The existing hash can be preserved, but the plaintext
  password cannot be independently confirmed by the migration process.
- **Payments:** production payment credentials, if any, are not available for
  verification. Do not enable a gateway with empty or invented credentials.

The existing Supabase schema inspector was hardened to load only
`GV_DATABASE_URL` and `SUPABASE_URL` from an ignored mode-0600 local file,
validate that the DSN identifies the expected project, avoid generic
`DATABASE_URL` fallback, and run metadata/count queries in an explicit
read-only transaction. It also reports Storage bucket/object counts when the
database role can read those catalogs. Four focused regression tests pass.
No live connection was tested because source credentials are not present.

### Read-only reconciliation findings

The authenticated Cloudflare D1 inventory and local SQLite comparison show
substantial unresolved differences: local SQLite has 56 products, 634
variants, stock 4,730, 5 coupons, 2 customers, 4 orders, and one owner
account; D1 has 45 products, 172 variants, stock 48, no coupons, five active
customer users, four `customer_orders`, and two active owner users. D1's
separate `orders` table is empty, while its `customer_order_lines` has four
rows. D1 and local payment status aggregates differ. Neither source is
designated canonical.

The existing D1 schema stores image BLOBs in `private_image_objects`; no R2
binding is present. The local storefront's original payment QR is embedded in
`web/index.html`. D1 payment configuration flags are enabled and
owner-approved, while the local storefront warns that the QR payee name differs
from “GOOD VIBES.” Sensitive UPI values, object keys, credentials, hashes,
and proof contents were not read or included. Owner verification is required
before enabling any live payment path.

Read-only remote D1 query responses reported `rows_written: 0`; no migration,
write, export/import, or restore was attempted against production D1. A
separate local development D1 simulator was later initialized; it is not the
remote source and contains no business data. The local external backup is
not a backup of D1 or Supabase. Supabase remains blocked because
`.env.migrate.local` and an existing read-only `GV_DATABASE_URL` are absent.
The exact data/source matrix and safe connection instructions are in
[GOOD VIBES_SOURCE_OF_TRUTH_REPORT.md](./GOOD VIBES_SOURCE_OF_TRUTH_REPORT.md).

## Runtime lineage and local verification update

Read-only inspection of the deployed `good-vibes-store-production` version 20 found
a compiled `index.js` module (about 1.14 MB) and `_headers`; version metadata
does not identify a source commit or Git repository. The active Worker routes
use `/api/v1/*`, while the local frontend API client uses `/api/*`. The
Worker's static asset contents were not inspected. Therefore the remote bundle
is not a reproducible source lineage for this repository, and the local
frontend cannot safely be assumed compatible with it.

Local-only verification, with no production URL or remote database involved:

- 31 focused unittest cases ran: 28 passed and all 3 PostgreSQL integration
  cases skipped because no authorized disposable PostgreSQL DSN is configured.
  The integration tests create and drop a unique `good-vibes_test_*` schema and
  require schema-create/drop permission on that disposable database.
- The owner, offers, and order-tracking API suites passed 231, 107, and 35
  checks, respectively.
- All five Playwright browser suites passed 207 checks in an isolated archive
  of the current commit with disposable databases.
- A separate disposable SQLite smoke server returned HTTP 200 for `/healthz`,
  `/`, `/owner-login`, and `/api/products` (56 products); the unauthenticated
  owner-orders endpoint returned HTTP 401. The storefront homepage had no
  horizontal overflow at 375, 768, or 1280 pixels.
- Temporary smoke data was removed. These tests do not verify D1, Supabase,
  the production Worker, deployment billing, or data parity.

## Cloudflare compatibility and safety

The existing Python `BaseHTTPRequestHandler` and synchronous database calls
cannot directly use D1's asynchronous Worker binding. The maintainable target is a Worker API using parameterized D1 statements and
atomic batches for dependent checkout/stock/coupon writes, plus the existing
storefront served as static assets. A local Worker port has since been added;
see the addendum below. This is not a wrapper around the current HTTP server,
and does not prove compatibility with the separately deployed Worker or
remote D1 schema.

R2 should use separate buckets for public product assets and private payment
proofs. The migration must verify every copied object and its database
reference before switching URLs or considering removal of any source file.
Original files remain the rollback source.

Current documented free-plan considerations (checked 2026-12-02):

- Workers Free includes up to 100,000 Worker requests/day and 10 ms CPU per
  invocation; static asset requests are listed as free and unlimited.
- D1 Free lists 10 databases/account, 500 MB/database, 5 GB/account, 5 million
  row reads/day, 100,000 row writes/day, and 7-day Time Travel.
- R2 Standard Free includes 10 GB-month storage, 1 million Class A operations,
  10 million Class B operations per month, and no egress fees. Usage beyond
  free allowances can have cost implications depending on account plan and
  billing configuration.
- Cloudflare Workers Paid has a $5/month minimum. No paid plan, paid resource,
  or billing change is authorized. Keep the account on Free and do not accept
  an upgrade prompt; limits can interrupt service. Free allowances are not a
  guarantee of lifetime availability or unlimited usage.

References:

- [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/)
- [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/)
- [D1 Time Travel and backups](https://developers.cloudflare.com/d1/reference/time-travel/)
- [R2 pricing](https://developers.cloudflare.com/r2/pricing/)
- [R2 limits](https://developers.cloudflare.com/r2/platform/limits/)
- [D1 Worker API](https://developers.cloudflare.com/d1/worker-api/d1-database/)

## Next safe actions

1. Confirm the Cloudflare account plan and billing posture in the dashboard;
   treat the existing Worker `standard` usage model as potentially paid until
   verified. Do not enable R2 or accept an upgrade.
2. Configure an existing read-only Supabase connection in the ignored,
   mode-0600 `.env.migrate.local`; do not share the file or values in chat.
3. Inventory Supabase schema, constraints, RLS policies, counts, and Storage
   without writing to that project.
4. Obtain an explicitly authorized disposable PostgreSQL database for the
   skipped integration/concurrency tests; never point them at production.
5. Reconcile Supabase, D1, and local SQLite by stable IDs and unique keys.
   Create and restore-test independent backups of every selected source before
   any import.
6. Complete the local Worker route-contract review against `server.py` and
   the storefront; the local port is not the same source lineage as the
   separately deployed `/api/v1/*` Worker.
7. Only after explicit approval and confirmed free-tier posture, design and
   test a D1 schema/API migration; do not assume the deployed D1 history can
   be reproduced from this repository.
8. Preserve Vercel/Render and existing remote data as rollback sources until
   owner login, customer workflows, data parity, and asset access are
   independently verified.

## Local Worker/D1 implementation addendum (2026-12-02)

The local implementation adds `cloudflare/worker.ts`, D1 helpers and
`cloudflare/migrations/0001_good-vibes_core.sql`, with static asset routing configured
in `web/cloudflare.config.ts` and `web/vite.config.ts`. It does not import
local SQLite data or connect to a remote database. The local D1 binding uses
an explicit development-only UUID with `dev.remote: false`; the only
application schema was applied locally:

```sh
cd web
npx cf d1 migrations apply 00000000-0000-4000-8000-000000000001 \
  --local --mode development --dir ../cloudflare/migrations
```

The command applied only `0001_good-vibes_core.sql` to the local simulator. No
production D1, existing Worker, Cloudflare account resource, Supabase,
Vercel, or Render resource was modified.

Local verification:

- `npm run typecheck:worker` — passed.
- `npm run test:worker` — 6/6 passed against isolated disposable D1,
  including stock/coupon concurrency, password compatibility, private-proof
  fail-closed behavior, and atomic cancellation/date validation.
- `npm run build:worker` — passed; storefront, owner, tracking, static
  JavaScript/CSS, and logo files are in the client asset output.
- `npm run dev:worker` — `/`, `/owner-login`, `/owner-login.js`, `/track`,
  `/my-orders`, `/healthz`, and `/api/products` returned HTTP 200.
  Invalid checkout POST returned 400; unauthenticated owner PATCH/DELETE
  returned 401; unauthenticated dashboard access redirected to login.
- Database/storage/Vercel/Supabase inspector unit tests passed 28/28.
- `python3 -m pytest -q` is not a valid runner for this repository's
  self-executing browser scripts: one script printed 22 passing checks and
  then exited during pytest collection, which ended with exit code 3.

No staging or production deployment is authorized or verified. The exact
staging deployment command is not safe to run until the owner confirms the
account billing posture, approves staging resource creation/deployment, and
provides a separate staging D1 UUID:

```sh
cd web
GV_STAGING_D1_ID=<approved-staging-d1-uuid> \
  npx cf deploy --mode staging --provision=false
```

`cf deploy` can create/update the staging Worker. Do not run that command
without the above approval. R2 remains unavailable/unconfigured, remote
Supabase remains inaccessible, and production data has not been reconciled.
