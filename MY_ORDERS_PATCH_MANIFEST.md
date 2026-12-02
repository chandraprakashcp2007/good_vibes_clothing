# GOOD VIBES My Orders patch manifest

Paths are relative to the existing GOOD VIBES project root. The patch ZIP contains only the new and modified files below and these two delivery documents.

## New files

| Destination path | Purpose |
| --- | --- |
| `web/my-orders.html` | Customer order-history page with an empty state and manual refresh action. |
| `web/my-orders.css` | Responsive black-and-gold order-history styling, reusing existing tracking-page styles. |
| `web/my-orders.js` | Reads saved opaque tracking tokens, refreshes each order through the existing secure tracking API, and renders order details and tracking links. |
| `tests/browser_my_orders_test.py` | Browser coverage for checkout token persistence, multiple orders, delivery status refresh, tracking links, mobile layout, and empty history. |

## Modified existing files

| Destination path | Change |
| --- | --- |
| `server.py` | Maps the new page and assets with the existing no-store tracking security headers; includes order total in the existing token-authenticated tracking response. No schema or payment changes. |
| `web/api-layer.js` | Adds a My Orders navigation option, responsive navigation sizing, and saves each checkout tracking token in browser local storage immediately after checkout succeeds. |
| `tests/test_order_tracking.py` | Verifies the secure tracking response includes the order total. |
| `README.md` | Adds the My Orders browser test command. |

## Database

No database migration is required. The patch does not change the schema or write to the database beyond the existing order workflow. It does not include or replace a database file.

## Install and test

Follow [MY_ORDERS_INSTALL_AND_MERGE.md](./MY_ORDERS_INSTALL_AND_MERGE.md) for merge and validation commands.
