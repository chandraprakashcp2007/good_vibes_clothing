# Security audit

## Verified
- Owner-only pages and APIs require a server-side session.
- State-changing owner calls require the CSRF header.
- Passwords use salted PBKDF2 hashes; no plaintext password is in source.
- Customer tracking uses unpredictable private tokens.
- Payment proof upload does not mark an order paid.
- Only owner payment verification changes payment state.
- Product totals and discounts use integer paise.
- Checkout uses server-side prices and coupon/offer calculations.
- Concurrent stock and coupon updates are tested.
- Payment-proof viewing requires owner authorization.
- Public static/database routes are blocked.
- CSP, HSTS, no-sniff, frame denial and secure production cookies are configured.
- `.gitignore` excludes databases, backups, proofs, uploads, environment files, caches and secret/key files.
- The working tree contains no configured Git remote; no push or public sharing was attempted.
- Existing proof files remain local and are excluded from Git. Migration scripts verify local references but do not transfer proof files to a remote host.

## Remaining production checks
- Verify the PostgreSQL connection is TLS-encrypted and credentials are host secrets.
- Verify private proof/object storage in the selected deployment.
- Rotate any credentials used in testing or previously exposed host configuration.
- Run the migration verification script against the destination.
- Review host logs to ensure no database URL or password is printed.
- PostgreSQL-specific migrations, permissions and concurrent flows remain unverified until run against an authorized disposable PostgreSQL instance.
- Before commercial production, review the actual hosting account terms and configure tested off-host backups and recovery.
