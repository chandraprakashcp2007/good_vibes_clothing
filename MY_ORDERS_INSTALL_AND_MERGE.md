# Install and merge the GOOD VIBES My Orders patch

This patch adds customer order history to the existing GOOD VIBES project; it does not replace the project.

## Merge

1. Back up the existing source files listed in [MY_ORDERS_PATCH_MANIFEST.md](./MY_ORDERS_PATCH_MANIFEST.md). No database migration or database replacement is needed.
2. Extract the archive to a staging directory from the existing project root:

   ```sh
   mkdir -p /tmp/good-vibes-my-orders-patch
   unzip GOOD VIBES_MY_ORDERS_PATCH.zip -d /tmp/good-vibes-my-orders-patch
   ```

3. Review the manifest and merge the extracted paths into the existing project root:

   ```sh
   cp -R /tmp/good-vibes-my-orders-patch/. .
   ```

   If you have local edits to any listed modified file, merge those edits instead of overwriting them. The archive contains no unrelated project files.
4. Start GOOD VIBES as usual. My Orders loads existing per-order tracking data using each saved opaque token. Checkout saves the token in this browser; no login or registration is added.

## Test

Run from the GOOD VIBES project root:

```sh
python3 -m py_compile server.py tests/test_order_tracking.py tests/browser_my_orders_test.py
node --check web/my-orders.js
python3 tests/test_owner.py
python3 tests/test_offers.py
python3 tests/test_order_tracking.py
python3 tests/browser_test.py
python3 tests/browser_offers_test.py
python3 tests/browser_notify_test.py
python3 tests/browser_tracking_test.py
python3 tests/browser_my_orders_test.py
```

Browser tests require the project's existing Playwright/Pillow dependencies and Chromium. Tests use disposable databases and do not alter the production database.
