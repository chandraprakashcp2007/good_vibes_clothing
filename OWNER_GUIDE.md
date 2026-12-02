# Owner guide and production configuration

## Owner credentials (nothing is stored in Git)
The initial owner is created **only** from environment variables on the very first start (when no owner exists):
- `GV_BOOTSTRAP_USER`      the login ID (case-insensitive; surrounding spaces ignored)
- `GV_BOOTSTRAP_PASSWORD`  the temporary password (10+ characters; exact, case-sensitive)

Set them as secrets on the host (never in a file in the repository). The first login forces a new password (12+ characters, two kinds of
characters, must not contain the login ID or "avan"/"good-vibes"). Once the owner has signed in and changed the password, **delete both variables**.
They are ignored whenever an owner exists, and an existing owner's password is never reset by them. Only a salted PBKDF2 hash is stored.
To add or recover an owner on a machine you control: `python3 server.py create-owner <username>` (prompts for the password).

## Dashboard modules
Overview and statistics · Orders (accept, prepare, pack, ship, deliver; reject/cancel need a reason; set expected delivery, customer note and courier reference) · Payments (pending/paid/rejected; verifier and time are recorded)
· Returns and refunds · Customers · Products (add/edit/delete, gallery, colours, sizes, stock, MRP/price/discount, featured, trending) · Categories
· Stock alerts · Coupons (+ usage history) · Offers · Campaigns · Reviews · Messages · Settings (contact, shipping, free-shipping level, low-stock level, password) · Activity log.

## Payments
Customers pay by the UPI QR and enter their UPI reference (and may upload a screenshot). **An order is never marked paid automatically**; you check your
UPI account and press Verify. Fulfilment status is independent: accepting, packing or shipping an order never changes its payment status. Checkout issues
a private tracking link, and customer tracking updates are reflected from the database every 15 seconds. Browser alerts are opt-in and only work while the
tracking page is open. No SMS or WhatsApp messages are sent. The server also contains Razorpay order/verify/webhook endpoints; without `RAZORPAY_*` keys they answer 503 and nothing
changes. The storefront does not yet call them, so enabling online payments needs real merchant keys **and** a storefront payment screen (not built).
Refunds are paid by you outside the dashboard and then recorded.

## New-order alert
Polls every 8 seconds while the dashboard is open. Press "Enable sound" once (browsers block audio until you interact). A chime plays once per batch of new orders;
orders that existed when you opened the page do not alert; Acknowledge is saved on the server. Sound cannot play when the browser or tab is closed.

## Offers
- Product offer (percent or fixed amount on chosen products/categories) and combo offer (several groups, each with a quantity; bundle price, percent, fixed, or cheapest-free).
- Times are entered in India Standard Time and stored in UTC. Status (Scheduled, Active, Paused, Expired) is decided by the server clock on every request.
- One discount per item: combos claim the lowest-priced eligible items first, then the single best product offer applies to the rest.
- A coupon applies to the post-offer subtotal unless the offer is marked "cannot combine with coupons". Items never drop below Rs 1. All money is integer paise.
- Checkout sends the total the customer saw; if prices or offers changed meanwhile the server refuses it (409) and nothing is charged.
- Deleting an offer that was used archives it so order history stays correct.
