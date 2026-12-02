#!/usr/bin/env python3
"""Verify browser-saved customer order history and live status refresh."""
import os, re, sys
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from _bt import *

PORT = 8159
BASE = 'http://127.0.0.1:%d' % PORT
srv, tmp = boot(PORT)
try:
    owner = Api(PORT, '10.82.1.1')
    owner.owner()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={'width':390,'height':844})
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(BASE + '/')
        page.keyboard.press('Escape')
        page.wait_for_timeout(1100)
        page.wait_for_selector('#grid .card')
        check('storefront navigation includes My Orders',
              page.locator('nav [data-my-orders-nav]').inner_text() == 'My Orders')
        check('mobile storefront navigation remains within the viewport',
              page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))

        def place_from_store(index, reference):
            page.locator('#grid .card').nth(index).click()
            page.wait_for_selector('.sheet')
            page.locator('.sz:not([disabled])').first.click()
            page.get_by_text('Add to bag', exact=True).click()
            page.wait_for_timeout(200)
            page.evaluate('closeLayer()')
            page.evaluate('bagUI()')
            page.wait_for_selector('#cp')
            page.get_by_role('button', name='Checkout as guest').click()
            page.wait_for_selector('#nm')
            page.get_by_role('button', name='Continue to payment').click()
            for selector, value in (
                ('#nm','My Orders Buyer'), ('#mo','9845012345'),
                ('#l1','14 Lake View Road'), ('#ci','Bengaluru'),
                ('#stt','Karnataka'), ('#pin','560034')
            ):
                page.fill(selector, value)
            page.get_by_role('button', name='Continue to payment').click()
            page.wait_for_selector('#ak')
            page.check('#ak')
            page.fill('#ut', reference)
            page.locator('button[onclick="place()"]').click()
            page.wait_for_selector('text=Order received', timeout=15000)
            order_id = page.locator('b.pr').first.inner_text()
            tracking_url = page.locator('a[href^="/track?token="]').get_attribute('href')
            token = parse_qs(urlparse(tracking_url).query).get('token', [''])[0]
            check('successful checkout saves a private tracking token for browser history',
                  bool(re.fullmatch(r'[A-Za-z0-9_-]{43}', token))
                  and 'Saved to' in page.inner_text('.sheet'))
            page.get_by_role('button', name='Done').click()
            return order_id, token

        first_id, first_token = place_from_store(1, 'UTR123456789')
        second_id, second_token = place_from_store(2, 'UTR987654321')
        check('two independent orders are placed in one browser',
              first_id.startswith('AVN-') and second_id.startswith('AVN-') and first_id != second_id)

        for state in ('ACCEPTED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY','DELIVERED'):
            status, _ = owner.call('POST', '/api/owner/orders/' + first_id + '/fulfillment', {'status':state})
            check('owner can advance first order to ' + state, status == 200)
        status, _ = owner.call('POST', '/api/owner/orders/' + second_id + '/fulfillment', {'status':'ACCEPTED'})
        due = (datetime.now(timezone(timedelta(hours=5, minutes=30))).date() + timedelta(days=6)).isoformat()
        delivery_status, _ = owner.call('POST', '/api/owner/orders/' + second_id + '/fulfillment',
                                        {'expected_delivery_date':due})
        check('second order remains active and receives an expected date',
              status == 200 and delivery_status == 200)

        page.goto(BASE + '/my-orders')
        page.wait_for_selector('article[data-order-id]')
        page.wait_for_timeout(300)
        check('My Orders lists active and delivered orders from saved browser tokens',
              page.locator('article[data-order-id]').count() == 2
              and 'Delivered' in page.locator('[data-order-id="' + first_id + '"]').inner_text()
              and 'Accepted by GOOD VIBES' in page.locator('[data-order-id="' + second_id + '"]').inner_text())
        check('each order shows date, product quantity, total and payment status',
              all(page.locator('article[data-order-id="' + oid + '"] .order-date').inner_text().startswith('Placed ')
                  and page.locator('article[data-order-id="' + oid + '"] .history-items li').count() > 0
                  and page.locator('article[data-order-id="' + oid + '"] [data-total]').count() == 1
                  and 'Pending verification' in page.locator('article[data-order-id="' + oid + '"]').inner_text()
                  for oid in (first_id, second_id)))
        card2 = page.locator('article[data-order-id="' + second_id + '"]')
        check('My Orders displays the expected delivery date',
              datetime.strptime(due, '%Y-%m-%d').strftime('%B') in card2.inner_text())
        href = card2.locator('a[data-track-order]').get_attribute('href')
        check('Track Order links to the existing secure page with that order token',
              href == '/track?token=' + second_token)
        check('mobile My Orders layout has no horizontal overflow',
              page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))

        owner.call('POST', '/api/owner/orders/' + second_id + '/fulfillment', {'status':'PROCESSING'})
        page.get_by_role('button', name='Refresh orders').click()
        for _ in range(40):
            if 'Preparing your order' in card2.inner_text():
                break
            page.wait_for_timeout(200)
        check('refresh fetches the latest owner status from the tracking API',
              'Preparing your order' in card2.inner_text())

        page.reload()
        page.wait_for_selector('article[data-order-id]')
        check('saved history persists after reloading the browser page',
              page.locator('article[data-order-id]').count() == 2)
        page.locator('article[data-order-id="' + second_id + '"] a[data-track-order]').click()
        page.wait_for_url('**/track?token=*')
        check('Track Order opens the existing private tracking page',
              page.url.endswith(second_token) and second_id in page.inner_text('body'))

        empty_context = browser.new_context(viewport={'width':390,'height':844})
        empty_page = empty_context.new_page()
        empty_page.on('pageerror', lambda error: errors.append(str(error)))
        empty_page.goto(BASE + '/my-orders')
        empty_page.wait_for_selector('#empty:not([hidden])')
        check('empty browser history shows the requested clean message',
              empty_page.locator('#empty').inner_text() == 'Your orders will appear here.')
        empty_context.close()
        check('My Orders and tracking pages have no browser script errors', not errors, errors[:3])
        browser.close()
except Exception as error:
    check('My Orders browser flow completes without an uncaught error', False, repr(error))
finally:
    finish(srv, tmp)
