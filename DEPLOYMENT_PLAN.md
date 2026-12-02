# Deployment plan and hosting eligibility

Reviewed 2026-12-01. No hosting or database resources were created. Recheck provider terms and account limits before provisioning.

## Assessment

| Provider/plan | Relevant documented constraints | GOOD VIBES status |
|---|---|---|
| [Vercel Hobby](https://vercel.com/legal/terms#hobby-plan) | Limited by current terms to personal, non-commercial use. | **Not eligible** for this commercial storefront. No Vercel project or deployment created. |
| Vercel Pro | Commercially oriented paid plan. Requires payment; user prohibits paid resources unless separately approved. | Not provisioned; no approval to create paid resources. |
| [Render Free](https://render.com/docs/free) | Free web services sleep after 15 minutes idle; filesystem is ephemeral; free PostgreSQL expires after 30 days. Render states free instances are not for production. | Reject for production persistence/availability. Existing Render service has not been retired or changed. |
| [Railway Free](https://docs.railway.com/pricing/free-plan) | $1 monthly resource credit; services can sleep after inactivity and stop when credit is exhausted; limited volume; custom domains may require a paid plan/trial. | Demo/testing only; not accepted as durable production without current account-term verification. |
| [Neon Free](https://neon.com/docs/introduction/plans) | Limited free compute/storage/transfer; scales to zero; no free-tier uptime SLA. | Possible test database only; not a verified always-on production destination. |
| [Supabase Free](https://supabase.com/pricing) | Limited database/storage and projects may pause after inactivity; backup/availability terms differ from paid plans. | Existing project `eguuvoviirikhsuqoxkn` is the requested target, but its plan, capacity, commercial eligibility, schema, and backup posture have not been independently checked. |
| [Oracle Cloud Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) | Capacity and region dependent; idle compute can be reclaimed; PostgreSQL would be self-managed and needs independent backup, patching, monitoring, and recovery operations. | Possible zero-cost alternative only if account owner approves; does not satisfy the requested Vercel + Supabase architecture and is not provisioned. |

Free HTTPS hostnames do not overcome commercial-use, persistence, uptime, or backup limitations. No free host + database combination has been verified as suitable for GOOD VIBES production under the requested constraints.

## Required decisions and access

1. Account owner must approve a commercially permitted host/plan and any cost before provisioning. No paid resources will be created without explicit approval.
2. Provide authorized read-only access to the existing Supabase schema and an authorized disposable PostgreSQL DSN. Verify the project's current plan and policies before any data or storage operation.
3. Keep the existing Render deployment intact until an approved replacement is fully migrated and tested.
4. Git remote `origin` points to `chandraprakashcp2007/demo-clothing-website-`; current work is based on `f843fa218b42c45beb308d38c18b40f57a43c9f4`. Read-only `git ls-remote` fetched `main`, but GitHub MCP denied access and the unauthenticated API returned 404, so private visibility and push authorization are unverified. Changes remain local and uncommitted; no push has been made.

## Release checklist

- [ ] Inspect all Supabase relations, columns, indexes, constraints, foreign keys, RLS policies, and target rows.
- [ ] Author additive/versioned schema reconciliation and a resumable, conflict-refusing data importer based on observed schema.
- [ ] Run PostgreSQL integration, transaction, sequence, and concurrency tests using a disposable database.
- [ ] Verify/create authorized public product-image and private payment-proof buckets; migrate only referenced assets and verify object bytes/references.
- [ ] Preserve the source SQLite DB, existing backup, proof files, and existing production service.
- [ ] Run all test suites and migration verification; review secrets and private-data exclusions before any source push.
- [ ] Select an eligible production host; configure only server-side secrets; remove bootstrap credentials after owner setup/password change.
- [ ] Preview deploy and verify customer and owner flows, persistence, security headers/cookies, private proofs, checkout, coupons, stock, and order tracking.
- [ ] Deploy production only after Preview passes; record exact commit and verified customer/owner URLs.

No live customer or owner URL is currently verified. See `BUILD_PROGRESS.md`, `TEST_REPORT.md`, and `VERCEL_DATABASE_MIGRATION_REPORT.md` for current results and blockers.
