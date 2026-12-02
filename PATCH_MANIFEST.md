# GOOD VIBES order-tracking patch manifest

All paths below are relative to the existing GOOD VIBES project root. The ZIP contains only the files listed here and these two patch documents.

## New files

| Destination path | Purpose |
| --- | --- |
| `web/tracking.html` | Customer tracking page with order details, fulfilment timeline, delivery estimate, and notification history. |
| `web/tracking.css` | Responsive black-and-gold tracking page styles. |
| `web/tracking.js` | Secure-token tracking, live polling, notification read state, and optional browser alerts. |
| `tests/test_order_tracking.py` | Backend tests for tracking access, fulfilment transitions, notifications, delivery dates, and payment independence. |
| `tests/browser_tracking_test.py` | Browser tests for live tracking updates and mobile layout. |

## Modified existing files

| Destination path | Change |
| --- | --- |
| `server.py` | Adds additive SQLite migrations, private tracking tokens and APIs, fulfilment history and notifications, validated owner updates, and transaction-safe status handling. Payment verification remains separate. |
| `web/api-layer.js` | Shows the private tracking link after checkout. |
| `web/index.html` | Adds secure tracking-link entry without exposing orders by guessable IDs. |
| `web/owner/dashboard.js` | Adds owner fulfilment controls and delivery-detail editing. |
| `web/owner/dashboard.css` | Styles the owner fulfilment controls and status details. |
| `tests/test_owner.py` | Updates existing owner and order-workflow regression tests for separate fulfilment status. |
| `tests/browser_test.py` | Updates storefront and dashboard browser regressions for private tracking and fulfilment changes. |
| `README.md` | Documents tracking behavior and adds the tracking test commands. |
| `OWNER_GUIDE.md` | Documents fulfilment, payment separation, customer alerts, and delivery controls. |

## Database migration

No separate migration file or manual SQL command is required. The idempotent, additive migration is part of `server.py` and runs at application startup. It adds tracking/fulfilment fields and the related history and notification tables while retaining existing orders, products, customers, owner accounts, and payment status. Back up the database before installing, as for any production upgrade. The ZIP does not contain a database.

## Install and test

Follow [INSTALL_AND_MERGE.md](./INSTALL_AND_MERGE.md) to merge the patch and run the test suites.
