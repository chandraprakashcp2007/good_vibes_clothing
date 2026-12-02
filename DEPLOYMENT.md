# Deployment status and requirements

Updated: 2026-12-01.

## Current status

The Vercel Python entrypoint and catch-all route work in local `vercel dev` smoke tests. No Vercel project was created, and no preview or production deployment exists. GitHub changes were not pushed: read access to `main` works, but the available GitHub API access cannot verify private-repository visibility or push authorization.

Vercel Hobby is not suitable for this commercial storefront: its current terms restrict Hobby use to personal, non-commercial use. A paid plan has not been authorized, and no paid resources may be created. Therefore deployment is blocked pending approval of a commercially permitted hosting plan/provider. Do not treat the existing Render deployment as verified or retire it.

The existing Supabase schema and storage buckets have not been inspected. No Supabase migration, import, or upload has been performed. See `VERCEL_DATABASE_MIGRATION_REPORT.md` for exact row counts, checks, and blockers.

## Vercel runtime configuration (when deployment is authorized)

Set these as server-side environment variables only:

| Variable | Requirement |
|---|---|
| `GV_DATABASE_URL` | Authorized PostgreSQL DSN; use the Supabase transaction pooler endpoint with TLS. Never put this in browser code. |
| `GV_SECURE` | Set to `1` for HTTPS secure cookies. |
| `SUPABASE_URL` | The existing Supabase project URL; must identify project `eguuvoviirikhsuqoxkn`. |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only Supabase service-role credential. Never expose it to client JavaScript or logs. |
| `GV_BOOTSTRAP_USER` | Temporary first-owner username, only if no owner account exists. |
| `GV_BOOTSTRAP_PASSWORD` | Temporary first-owner password, only if bootstrapping is required. Remove both bootstrap variables after owner creation and password change. |

Do not set production `GV_DB` or `GV_STORAGE_DIR` to local paths. Vercel's filesystem is not persistent. Do not configure empty Razorpay credentials; leave payment processing unconfigured until genuine merchant credentials are supplied.

Required Supabase buckets are `product-images` (public read for storefront images) and `payment-proofs` (private; owner access only through the authenticated application route). No bucket should be created or modified until the actual project and current policies are inspected and the account owner authorizes it.

## Safe release sequence

1. Obtain authorized read-only access to the existing Supabase catalog and an authorized disposable PostgreSQL DSN. Run `python3 scripts/inspect_supabase_schema.py`; compare the full schema and records before authoring additive, versioned migrations.
2. Implement and exercise an idempotent, resumable database importer against the inspected schema. Do not run `migrations/001_initial.sql` blindly against the existing non-empty database.
3. Configure and inspect Storage buckets/policies. Run the backup-first `scripts/migrate_storage.py` only after credentials and ownership are confirmed; verify remote bytes and DB references and preserve local originals.
4. Re-run the full test suite, disposable PostgreSQL integration/concurrency tests, migration verification, and local `vercel dev` checks.
5. Obtain approval for a commercially permitted hosting plan/provider. If Vercel is selected, create `avan-menswear-store`, connect only this repository and `main`, set Mumbai (`bom1`) if supported by the selected plan, and add secrets through provider settings.
6. Deploy a Preview, test customer and owner flows against the migrated database and private storage, then deploy Production only after all checks pass. Record the deployed commit and exact verified URLs.

Never put credentials, `.env` files, databases, backups, payment proofs, or private keys in Git. Never change `good-vibes-billing-pro`, force-push, switch traffic before verification, or claim a live URL until the actual deployment is tested.

## Local verification

Use `vercel dev --local` for the local serverless-function development runtime. It was smoke-tested with an isolated `/tmp` SQLite database and local storage; that does not verify Supabase, deployed Vercel behavior, or production persistence.
