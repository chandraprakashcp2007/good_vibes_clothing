
import os, sys, time, tempfile, subprocess, http.client
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path.cwd()
PORT = 8151
TMP = tempfile.mkdtemp(prefix="gv-qr-test-")
env = dict(os.environ, GV_DB=str(Path(TMP) / "test.db"), GV_PORT=str(PORT))
env.pop("GV_SECURE", None)
env.update(GV_BOOTSTRAP_USER="owner", GV_BOOTSTRAP_PASSWORD="Test-Only-Temp#91")

srv = subprocess.Popen([sys.executable, str(ROOT / "server.py")], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
            c.request("GET", "/healthz")
            r = c.getresponse()
            r.read()
            c.close()
            break
        except OSError:
            time.sleep(.25)
    else:
        raise RuntimeError("Test server did not start")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{PORT}/")
        page.keyboard.press("Escape")
        page.wait_for_timeout(1500)
        page.locator("#intro").evaluate("(e) => e.remove()") if page.locator("#intro").count() else None
        page.locator("#grid .card").nth(1).click()
        page.wait_for_selector(".sheet")
        page.locator(".sz:not([disabled])").first.click()
        page.get_by_text("Add to bag", exact=True).click()
        page.wait_for_timeout(300)
        page.evaluate("closeLayer()")
        page.evaluate("bagUI()")
        page.wait_for_selector("#cp")
        page.get_by_role("button", name="Checkout as guest").click()
        page.wait_for_selector("#nm")
        for selector, value in [
            ("#nm", "Anita Rao"), ("#mo", "9845012345"),
            ("#l1", "14 Lake View Road"), ("#ci", "Bengaluru"),
            ("#stt", "Karnataka"), ("#pin", "560034")
        ]:
            page.locator(selector).fill(value)
        page.get_by_role("button", name="Continue to payment").click()
        page.wait_for_selector("#ak")

        img = page.locator('.sheet img[src="/good-vibes-phonepe-qr.webp"]')
        print("QR text:", "Scan with PhonePe" in page.locator(".sheet").inner_text())
        print("Payee:", "Prabhanjan K M" in page.locator(".sheet").inner_text())
        print("QR image element:", img.count() > 0)
        if img.count():
            img.wait_for(state="visible")
            print("QR image loaded:", img.evaluate("(e) => e.complete && e.naturalWidth > 0"))
            print("QR image dimensions:", img.evaluate("(e) => `${e.naturalWidth}x${e.naturalHeight}`"))
        page.screenshot(path=str(ROOT / "tests" / "screens" / "15-storefront-payment-qr.png"))
        browser.close()
finally:
    srv.terminate()
    srv.wait(timeout=5)
