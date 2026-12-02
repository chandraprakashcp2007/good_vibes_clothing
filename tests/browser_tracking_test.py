#!/usr/bin/env python3
"""Verify secure tracking updates in Chromium at a mobile viewport."""
import os, sys, shutil
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from _bt import *

PORT = 8158
BASE = 'http://127.0.0.1:%d' % PORT
srv, tmp = boot(PORT)
try:
    owner = Api(PORT, '10.82.0.1')
    owner.owner()
    customer = Api(PORT, '10.82.0.2')
    _, products = customer.call('GET', '/api/products')
    product = products[0]
    variant = max((v for v in product['variants'] if v['stock'] >= 5), key=lambda v: v['stock'])
    s, order = place(PORT, [{'product_id': product['id'], 'color': variant['color'], 'size': variant['size'], 'qty': 1}],
                     '9876543210', 'Tracking Buyer')
    check('checkout provides the private tracking link', s == 201 and order['tracking_url'].startswith('/track?token='))
    token = order['tracking_url'].split('token=', 1)[1]
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={'width': 390, 'height': 844})
        context.add_init_script("""const original=window.setInterval.bind(window);
          window.setInterval=(fn,ms,...args)=>original(fn,ms===15000?300:ms,...args);""")
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(BASE + '/track?token=' + token)
        page.wait_for_selector('#content:not([hidden])')
        def wait_text(selector, text):
            for _ in range(40):
                if text in page.locator(selector).inner_text():
                    return
                page.wait_for_timeout(250)
            raise AssertionError('Timed out waiting for %r in %s' % (text, selector))
        wait_text('.state', 'Order placed')
        check('mobile tracking page renders order and progress timeline',
              order['id'] in page.inner_text('body') and page.locator('.step').count() == 7)
        check('mobile layout has no horizontal page overflow',
              page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))
        box = page.locator('.hero-card').bounding_box()
        check('mobile order card fits the viewport', bool(box and box['x'] >= 0 and box['x'] + box['width'] <= 391), box)
        owner.call('POST', '/api/owner/orders/' + order['id'] + '/fulfillment', {'status': 'ACCEPTED'})
        wait_text('.state', 'Accepted by GOOD VIBES')
        check('customer page picks up owner acceptance without reload',
              'accepted by GOOD VIBES' in page.inner_text('.notifications'),
              page.inner_text('.notifications'))
        eta = (datetime.now(timezone(timedelta(hours=5, minutes=30))).date() + timedelta(days=4)).isoformat()
        expected_day = str(int(eta[-2:])) + ' ' + datetime.strptime(eta, '%Y-%m-%d').strftime('%B')
        owner.call('POST', '/api/owner/orders/' + order['id'] + '/fulfillment',
                   {'expected_delivery_date': eta, 'delivery_note': 'Call on arrival',
                    'courier_tracking_number': 'GV-2026-TRACK'})
        wait_text('.eta', expected_day)
        check('customer page live-refreshes expected date and delivery details',
              expected_day in page.inner_text('.eta')
              and 'GV-2026-TRACK' in page.inner_text('body')
              and 'Call on arrival' in page.inner_text('body'))
        owner.call('POST', '/api/owner/orders/' + order['id'] + '/fulfillment', {'status': 'PROCESSING'})
        wait_text('.state', 'Preparing your order')
        check('preparation status appears in the live timeline', 'Preparing your order' in page.inner_text('.timeline'))
        check('tracking notification is displayed in-page after owner update',
              'preparation has started' in page.inner_text('.notifications').lower())
        browser.close()
    check('no tracking-page JavaScript errors', not errors, errors[:3])
finally:
    srv.terminate()
    srv.wait(5)
    shutil.rmtree(tmp, ignore_errors=True)
failures = [name for name, ok in RES if not ok]
print('\n%d checks, %d passed, %d failed' % (len(RES), len(RES) - len(failures), len(failures)))
for name in failures:
    print('  FAILED:', name)
sys.exit(1 if failures else 0)
