# GOOD VIBES

Python backend (`server.py`) serving the customer storefront, owner dashboard and JSON API, with local-server and Vercel-function entrypoints. A separate local Cloudflare Worker/D1 port is available for isolated development; it is not connected to production data or deployed.
SQLite is the default Python backend database and needs no third-party package; PostgreSQL mode uses psycopg.

## What is in it
- **Storefront** (`web/index.html`, `web/api-layer.js`): editorial fashion hero, catalogue-backed collection filters and style consultant, product pages, wishlist, bag, coupons, checkout with UPI QR payment, private order tracking, reviews, return requests, messages, and time-limited/combo offers.
- **Order tracking** (`/track?token=…`): an unpredictable checkout-issued link, live status polling, delivery estimates, notification history and optional browser alerts.
- **Owner dashboard** (`/owner-login` then `/owner/dashboard`): independent fulfilment updates and payment verification, customers, products (with gallery),
  categories, stock alerts, coupons, offers, campaigns, reviews, messages, returns/refunds, settings, activity log, new-order sound alert.
- **Backend**: sessions, hashed passwords, CSRF header, rate limits, atomic stock/coupon/offer handling, additive migrations (`migrate()` in `server.py`).

## Run locally
    export GV_DB=./data/good-vibes.db GV_BOOTSTRAP_USER=owner GV_BOOTSTRAP_PASSWORD='<temporary password you choose>'
    GV_PORT=8141 python3 server.py  # http://127.0.0.1:8141 (choose another GV_PORT if occupied)
    curl localhost:8141/healthz  # {"ok": true}
The first start creates the owner from those two variables and forces a password change at first login. After that, unset them.
Never commit real credentials; use environment variables. Alternative: `python3 server.py create-owner <username>` (prompts for a password).
See `OWNER_GUIDE.md` for owner configuration, offers rules and the dashboard, and `DEPLOYMENT.md` for hosting.

To select PostgreSQL, install `requirements.txt` and set `GV_DATABASE_URL` (or `DATABASE_URL`) to an authorized PostgreSQL DSN.
For local development, the app applies versioned files in `migrations/` on startup. The Vercel serverless runtime does not run schema migrations or seed data at cold start. PostgreSQL runtime behavior still needs integration testing against an authorized disposable server; see `tests/test_postgres_integration.py`.

## Verification
    python3 tests/browser_test.py
    npm run test:worker
    npm run typecheck:worker
    npm run build:worker

Production mode is intentionally disabled by the Worker configuration; the supported local build uses development mode. Hero photography uses genuine uploaded catalogue photos when present and a typographic editorial fallback when there are no uploads.

## Local Cloudflare Worker development

The Worker implementation uses the existing `web/` frontend, an asynchronous D1 adapter, and a local-only D1 simulator. It does not import `data/good-vibes.db`, connect to remote D1/Supabase, configure R2, or deploy resources.

    npm ci
    npm run typecheck:worker
    npm run test:worker
    npm run build:worker
    npm run dev:worker             # http://localhost:5173

The development binding uses a fixed local-only ID and `dev.remote: false`. To initialize the local simulator, run from `web/`:

    npx cf d1 migrations apply 00000000-0000-4000-8000-000000000001 --local --mode development --dir ../cloudflare/migrations

Do not substitute the populated production D1 ID. Staging requires an explicitly approved separate D1 ID via `GV_STAGING_D1_ID`; staging deployment and resource creation remain blocked pending billing confirmation and owner approval. Product-image and payment-proof uploads fail closed because R2 is not configured.

## Vercel and hosted storage
`api/index.py` adapts the existing HTTP handler to Vercel's Python runtime; `vercel.json` sends existing routes through the catch-all function. Local `vercel dev --local` checks passed, but no hosted deployment or Supabase integration has been verified.

Hosted persistence requires PostgreSQL (`GV_DATABASE_URL`) and server-side Supabase Storage credentials (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`). Product images use the public `product-images` bucket; payment proofs use the private `payment-proofs` bucket and owner-authenticated application access. Do not configure production SQLite or filesystem paths: Vercel's filesystem is not persistent. See `DEPLOYMENT.md` and `VERCEL_DATABASE_MIGRATION_REPORT.md` for prerequisites and blockers. Vercel Hobby is not eligible for this commercial storefront under its current terms; no project or deployment has been created.

## Tests
    npm run typecheck:worker           # local Cloudflare Worker type check
    npm run test:worker                # isolated disposable D1 integration tests
    npm run build:worker               # Cloudflare Worker + static asset build
    python3 tests/test_owner.py            # API, auth, security, orders, coupons, returns, migration of a legacy database
    python3 tests/test_offers.py           # offers, combos, product editing, pricing, concurrency
    python3 tests/browser_test.py          # dashboard + storefront regression in Chromium (needs: pip install playwright pillow)
    python3 tests/browser_offers_test.py   # offers on the storefront: animation, countdown, combo bag/checkout, expiry
    python3 tests/browser_notify_test.py   # new-order alert and sound behaviour
    python3 tests/test_order_tracking.py   # secure tracking, fulfilment lifecycle, notifications and payment separation
    python3 tests/browser_tracking_test.py # live tracking updates and mobile layout in Chromium
    python3 tests/browser_my_orders_test.py # browser-saved order history, refresh and tracking links in Chromium
    python3 -m unittest tests.test_db_adapter tests.test_storage_adapter tests.test_storage_migration tests.test_vercel_runtime -v
    python3 -m unittest tests.test_postgres_integration -v # requires GV_TEST_DATABASE_URL; otherwise skips
Tests use throwaway servers/databases and do not touch the production database. PostgreSQL tests require an explicitly configured disposable database.

## Layout
    server.py                 backend, local static server, SQLite schema, migrations, seeding
    db_adapter.py             SQLite/PostgreSQL connection and row compatibility
    api/index.py              Vercel WSGI bridge to the existing HTTP handler
    storage_adapter.py        server-side Supabase Storage integration
    migrations/               versioned PostgreSQL schema
    scripts/                  SQLite backup, guarded import and migration verification
    seed.json                 56 demo products
    web/index.html            storefront (editorial hero, collection and customer flows)
    web/api-layer.js          connects the storefront to the real backend; offers, reviews, returns, messages
    web/tracking.*            private customer tracking page and responsive styles
    web/logo.jpg              the original GOOD VIBES logo (served at /logo.jpg)
    web/owner-login.*         owner sign-in and first-login password change
    cloudflare/               local Worker API, D1 migration, and integration tests
    web/owner/dashboard.*     owner dashboard (served only to a signed-in owner)
    tests/                    API, browser, adapter, storage and runtime suites + fixtures/legacy_server.py
    preview/                  static-only demo build from the original project (no backend)
    Dockerfile, railway.json, .env.example, DEPLOYMENT.md, DEPLOYMENT_PLAN.md, OWNER_GUIDE.md, BUILD_PROGRESS.md

## Assets
The project-owned brand assets are the original GOOD VIBES logo and favicon. The private WhatsApp community QR is not stored or exposed. No UPI or payment QR is configured or invented.
There are no product photographs in the project: the 56 demo products are drawn as illustrations. In local development, owner uploads are stored next to the database under `uploads/products`. Hosted deployments must use the configured Supabase Storage buckets; local disk and `/tmp` are not persistent storage.
