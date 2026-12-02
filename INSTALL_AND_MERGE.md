# Install and merge the GOOD VIBES order-tracking patch

This patch overlays the existing GOOD VIBES project; it is not a replacement project. It contains only the new and modified files listed in [PATCH_MANIFEST.md](./PATCH_MANIFEST.md).

## Merge

1. Make a backup of the existing project files and SQLite database. Do not replace or delete the database.
2. Extract the ZIP to a temporary staging folder, preserving paths:

   ```sh
   mkdir -p /tmp/good-vibes-order-tracking-patch
   unzip GOOD VIBES_ORDER_TRACKING_PATCH.zip -d /tmp/good-vibes-order-tracking-patch
   ```

3. From the existing GOOD VIBES project root, copy the extracted files over their matching paths. This intentionally replaces only the modified source files and adds the new files:

   ```sh
   cp -R /tmp/good-vibes-order-tracking-patch/. .
   ```

   Review the manifest before copying if you have local edits to any listed modified file; merge those edits rather than blindly overwriting them. No other project files are included in the archive.

4. Start GOOD VIBES normally. On startup, `server.py` runs its idempotent additive migration automatically. No separate migration command is needed. Keep the existing `GV_DB` setting and existing owner credentials.

## Tests

Run from the GOOD VIBES project root:

```sh
python3 -m py_compile server.py tests/test_owner.py tests/test_offers.py tests/test_order_tracking.py tests/browser_test.py tests/browser_offers_test.py tests/browser_notify_test.py tests/browser_tracking_test.py
python3 tests/test_owner.py
python3 tests/test_offers.py
python3 tests/test_order_tracking.py
python3 tests/browser_test.py
python3 tests/browser_offers_test.py
python3 tests/browser_notify_test.py
python3 tests/browser_tracking_test.py
```

The browser suites require the project's existing Playwright/Pillow test dependencies and Chromium. Tests use disposable databases; they do not migrate or overwrite the production database.

The existing owner account is retained by the additive migration. Fulfilment actions do not mark orders paid; payment verification remains in the existing owner workflow.
