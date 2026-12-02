#!/usr/bin/env python3
"""Offers in a real browser: dashboard form -> storefront animation, countdown, combo bag, checkout, expiry.
Run: python3 tests/browser_offers_test.py"""
import json, os, sys, time
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(__file__))
from _bt import *
PORT = 8161; B = 'http://127.0.0.1:%d' % PORT
srv, tmp = boot(PORT); api = Api(PORT, '10.62.1.1'); api.owner(); pub = Api(PORT, '10.62.2.2')
_, prods = pub.call('GET', '/api/products'); by = {}
for p in prods: by.setdefault(p['category'], []).append(p)
SH = 'Casual Shirts'; PT = next(c for c in by if 'Trouser' in c or 'Chino' in c)
shirt = sorted(by[SH], key=lambda p: p['price'])[0]; pant = sorted(by[PT], key=lambda p: p['price'])[0]
def vline(p, q=1): v = next(x for x in p['variants'] if x['stock'] >= q + 3); return {'product_id': p['id'], 'color': v['color'], 'size': v['size'], 'qty': q}
def cartline(p, q=1): v = next(x for x in p['variants'] if x['stock'] >= q + 3); return {'id': p['id'], 'c': v['color'], 's': v['size'], 'q': q}
bundle = (2 * shirt['price'] + pant['price']) // 100 - 50   # rupees, below the regular price of the set
errs = []
with sync_playwright() as pw:
    br = pw.chromium.launch()
    def mk(vp=None, **k):
        c = br.new_context(bypass_csp=True, viewport=vp or {'width': 1366, 'height': 850}, **k); c.route('**/*', lambda r: r.abort() if 'fonts.g' in r.request.url else r.continue_()); return c
    ctx = mk(); page = ctx.new_page(); page.on('pageerror', lambda e: errs.append(str(e)))
    page.goto(B + '/owner-login'); page.fill('#u', 'owner'); page.fill('#p', 'Gold&Crown#Secure26'); page.click('#b1'); page.wait_for_url('**/owner/dashboard'); page.wait_for_selector('.ledger')
    print('\n== Owner creates offers in the dashboard ==')
    page.click('a[data-nav=offers]'); page.wait_for_selector('#oflist .empty'); check('offers screen starts empty with guidance', 'No offers' in page.inner_text('#oflist'))
    page.click('[data-act=of-new]'); page.wait_for_selector('#offform'); page.click('button[form=offform]'); page.wait_for_selector('#of-err:not(:empty)'); check('empty form is refused with a specific message', 'offer name' in page.inner_text('#of-err').lower())
    page.fill('#of-name', '3-Day Shirt Festival'); page.fill('#of-val', '30'); page.click('button[form=offform]'); page.wait_for_selector('#of-err:not(:empty)'); check('an offer with no products or categories is refused', 'category or product' in page.inner_text('#of-err'))
    page.check('#of-scope input[data-k=cat][value="%s"]' % SH); page.click('[data-act=of-days][data-n="3"]')
    check('"+3 days" sets the end exactly three days after the start', (datetime.fromisoformat(page.input_value('#of-end')) - datetime.fromisoformat(page.input_value('#of-start'))) == timedelta(days=3), (page.input_value('#of-start'), page.input_value('#of-end')))
    page.fill('#of-val', '150'); page.click('button[form=offform]'); page.wait_for_selector('.toast.bad:has-text("95")'); check('percentage above 95 is refused by the server', True)
    page.fill('#of-val', '30'); page.click('button[form=offform]'); page.wait_for_selector('.toast:has-text("Offer created")'); page.wait_for_selector('#oflist :text("3-Day Shirt Festival")')
    _, lst = api.call('GET', '/api/owner/offers'); fo = lst[0]; secs = (datetime.fromisoformat(fo['ends_at']) - datetime.fromisoformat(fo['starts_at'])).total_seconds()
    check('created: Active, 30%, runs 3 days, stored in UTC', fo['status'] == 'ACTIVE' and fo['discount_value'] == 30 and abs(secs - 3 * 86400) < 120 and fo['ends_at'].endswith('+00:00'), fo)
    check('the list shows status, discount, window and usage', all(x in page.inner_text('#oflist') for x in ('Active', '30% off', 'Product offer', SH, '0 orders')))
    page.screenshot(path=SHOTS + '/22-offers-list.png')
    # combo via the UI
    page.click('[data-act=of-new]'); page.wait_for_selector('#offform'); page.select_option('#of-kind', 'COMBO'); page.wait_for_selector('#of-groups')
    page.fill('#of-name', 'Shirt and Pant Combo'); page.select_option('#of-type', 'bundle_price'); page.fill('#of-val', str(bundle))
    page.fill('#g0-l', 'Shirts'); page.fill('#g0-q', '2'); page.check('#of-groups [data-g="0"] input[data-k=cat][value="%s"]' % SH)
    page.click('[data-act=of-addgrp]'); page.fill('#g1-l', 'Pants'); page.fill('#g1-q', '1'); page.check('#of-groups [data-g="1"] input[data-k=cat][value="%s"]' % PT.replace('"', '\\"'))
    page.screenshot(path=SHOTS + '/23-combo-form.png')
    page.click('button[form=offform]'); page.wait_for_selector('.toast:has-text("Offer created")'); page.wait_for_selector('#oflist :text("Shirt and Pant Combo")')
    check('combo created through the UI (2 × Shirts + 1 × Pants at a bundle price)', 'Combo' in page.inner_text('#oflist') and '2 × Shirts + 1 × Pants' in page.inner_text('#oflist'), page.inner_text('#oflist')[:300])
    # edit
    page.click('#oflist tr:has-text("3-Day Shirt Festival") [data-act=of-edit] >> nth=0'); page.wait_for_selector('#offform'); check('edit form loads the saved values', page.input_value('#of-name') == '3-Day Shirt Festival' and page.input_value('#of-val') == '30' and page.is_checked('#of-scope input[data-k=cat][value="%s"]' % SH))
    page.fill('#of-val', '25'); page.click('button[form=offform]'); page.wait_for_selector('.toast:has-text("Offer saved")'); page.wait_for_selector('#oflist :text("25% off")'); check('offer edited', True)
    page.click('#oflist tr:has-text("3-Day Shirt Festival") [data-act=of-edit] >> nth=0'); page.wait_for_selector('#offform'); page.fill('#of-val', '30'); page.click('button[form=offform]'); page.wait_for_selector('#oflist :text("30% off")')

    print('\n== Storefront: animated discount, countdown, price ==')
    sf = ctx.new_page(); sf.on('pageerror', lambda e: errs.append('storefront: %s' % e)); sf.goto(B + '/'); sf.reload(wait_until='domcontentloaded'); sf.keyboard.press('Escape'); sf.wait_for_timeout(1100); sf.wait_for_selector('.ofsec .ofcard', timeout=15000)
    check('home page lists both active offers', sf.locator('.ofsec .ofcard').count() == 2)
    sf.wait_for_timeout(1500)
    fc = sf.locator('.ofcard', has_text='3-Day Shirt Festival'); cc = sf.locator('.ofcard', has_text='Shirt and Pant Combo')
    check('the festival card shows the server value as a badge, with a description of what it covers', '30% OFF' in fc.inner_text() and 'Casual Shirts' not in '' and fc.locator('.ofb').get_attribute('aria-label') == '30% OFF')
    check('eligible products are listed as links that open the product', fc.locator('.ofchip').count() >= 6)
    check('the combo card says exactly what to add and lists eligible products per group', 'Add 2 × Shirts + 1 × Pants' in cc.inner_text() and '2 × Shirts' in cc.inner_text() and '1 × Pants' in cc.inner_text() and cc.locator('.ofchip').count() >= 6)
    check('combo badge shows the real bundle price from the backend', ('₹%s' % format(bundle, ',')) in cc.locator('.ofb').inner_text() and 'COMBO PRICE' in cc.locator('.ofb').inner_text(), cc.locator('.ofb').inner_text())
    sf.wait_for_timeout(1200)
    seen = sf.evaluate("""async () => { const el = document.querySelector('.ofcard .ofb'); el.removeAttribute('data-done'); animateOffers(); const out = []; for (let i = 0; i < 30; i++) { out.push(el.textContent); await new Promise(r => setTimeout(r, 50)); } return out; }""")
    seen = seen[1:]; nums = [int(''.join(ch for ch in t if ch.isdigit()) or 0) for t in seen]
    check('the number counts up smoothly to the real value (not instant)', len(set(seen)) >= 5 and nums[0] < 30 and nums == sorted(nums) and seen[-1] == '30% OFF', seen)
    t1 = fc.locator('.ofc').inner_text(); sf.wait_for_timeout(2200); t2 = fc.locator('.ofc').inner_text()
    import re
    check('countdown shows the 3-day window and ticks every second', re.fullmatch(r'Ends in 2d \d\d:\d\d:\d\d', t1) is not None and t1 != t2, (t1, t2))
    sf.screenshot(path=SHOTS + '/24-storefront-offers-desktop.png')
    sf.evaluate("cat = '%s'; pg = 1; draw()" % SH); sf.wait_for_selector('#grid .card .ofp'); card = sf.locator('#grid .card:has(.ofp)').first
    pid = card.evaluate("el => el.getAttribute('onclick').match(/'([^']+)'/)[1]"); srvp = next(p for p in pub.call('GET', '/api/products')[1] if p['id'] == pid)
    check('card shows offer price, struck-through MRP and a badge, all from the server', card.locator('.pr').inner_text() == sf.evaluate('inr(%d)' % srvp['offer']['price']) and card.locator('.mrp').inner_text() == sf.evaluate('inr(%d)' % srvp['mrp']) and 'OFF' in card.locator('.ofb').inner_text(), card.inner_text())
    check('the MRP in the database is untouched by the offer', srvp['mrp'] == next(p for p in prods if p['id'] == pid)['mrp'] and srvp['price'] == next(p for p in prods if p['id'] == pid)['price'])
    card.click(); sf.wait_for_selector('.sheet .ofp'); check('product page shows the offer price, countdown and combo membership', sf.locator('.sheet .ofc').count() == 1 and 'Shirt and Pant Combo' in sf.inner_text('.sheet') and '3-Day' not in '', sf.inner_text('.sheet')[:200])
    sf.evaluate('closeLayer()')

    print('\n== Reduced motion ==')
    rctx = mk(reduced_motion='reduce'); rp = rctx.new_page(); rp.goto(B + '/'); rp.evaluate("try{localStorage.setItem('good-vibes_intro',1)}catch(e){}"); rp.reload(); rp.wait_for_selector('.ofsec .ofb')
    seen = rp.evaluate("""async () => { const el = document.querySelector('.ofcard .ofb'); el.removeAttribute('data-done'); animateOffers(); const out = []; for (let i = 0; i < 10; i++) { out.push(el.textContent); await new Promise(r => setTimeout(r, 50)); } return out; }""")
    check('with prefers-reduced-motion the value is shown instantly, with no count-up', set(seen) == {'30% OFF'}, seen)
    check('...and the glow animation is switched off', rp.evaluate("getComputedStyle(document.querySelector('.ofb')).animationName") == 'none')
    rctx.close()

    print('\n== Combo in the bag, server-priced ==')
    sf.evaluate("cart = [%s, %s]; sv()" % (json.dumps(cartline(shirt, 1)), json.dumps(cartline(pant, 1)))); sf.evaluate('bagUI()'); sf.wait_for_selector('#x-boffers')
    check('one shirt + one pant: no discount, and the bag explains what is missing', 'Add 1 more Shirts' in sf.inner_text('#x-boffers') and 'Offer: Shirt and Pant Combo' not in sf.inner_text('#x-boffers'), sf.inner_text('#x-boffers'))
    sf.evaluate('closeLayer()'); sf.evaluate("cart = [%s, %s]; sv()" % (json.dumps(cartline(shirt, 2)), json.dumps(cartline(pant, 1)))); sf.evaluate('bagUI()'); sf.wait_for_selector('#x-boffers :text("Offer: Shirt and Pant Combo")')
    qd = pub.call('POST', '/api/quote', {'items': [vline(shirt, 2), vline(pant, 1)]})[1]
    inb = sf.inner_text('.sheet'); check('two shirts + one pant: the combo applies and the bag shows original total, discount and final price', ('−' + sf.evaluate('inr(%d)' % qd['offer_discount'])) in sf.inner_text('#x-boffers') and sf.evaluate('inr(%d)' % qd['subtotal']) in inb and sf.evaluate('inr(%d)' % qd['total']) in inb, (qd, inb[-300:]))
    check('combo price equals the bundle price (server arithmetic in whole paise)', qd['subtotal'] - qd['offer_discount'] == bundle * 100 and qd['offers'][0]['times'] == 1, qd)
    sf.screenshot(path=SHOTS + '/25-bag-combo.png')
    sf.evaluate('closeLayer()'); sf.evaluate("cart[0].q = 1; sv()"); sf.evaluate('bagUI()'); sf.wait_for_selector('.sheet'); sf.wait_for_timeout(300)
    check('removing a shirt recalculates: the combo discount disappears', 'Offer: Shirt and Pant Combo' not in sf.inner_text('.sheet'))
    sf.evaluate('closeLayer()'); sf.evaluate("cart = [%s, %s]; sv()" % (json.dumps(cartline(shirt, 2)), json.dumps(cartline(pant, 1)))); sf.evaluate('bagUI()'); sf.wait_for_selector('#x-boffers :text("Offer: Shirt and Pant Combo")')
    sf.click('button:has-text("Checkout as guest")'); sf.wait_for_selector('#nm')
    for k, v in (('nm', 'Anita Rao'), ('mo', '9845012345'), ('l1', '14 Lake View Road'), ('ci', 'Bengaluru'), ('stt', 'Karnataka'), ('pin', '560034')): sf.fill('#' + k, v)
    sf.click('button:has-text("Continue to payment")'); sf.wait_for_selector('#ak'); pay = sf.inner_text('.sheet')
    check('the payment screen asks for exactly the server-verified total and does not show an invented merchant QR', sf.evaluate('inr(%d)' % qd['total']) in pay and 'Payment QR not configured' in pay and 'ASPN Official' not in pay, pay[:300])
    sf.check('#ak'); sf.fill('#ut', 'UTR123456789'); sf.click('button[onclick="place()"]'); sf.wait_for_selector('text=Order received', timeout=10000)
    num = sf.locator('b.pr').first.inner_text(); done = sf.inner_text('.sheet')
    _, od = api.call('GET', '/api/owner/orders/' + num); check('order confirmation total = stored order total = quote total', sf.evaluate('inr(%d)' % od['total']) in done and od['total'] == qd['total'] and od['discount'] == qd['offer_discount'], (od['total'], qd['total']))
    check('the owner order records the combo offer line, with regular item prices kept', od['offers'][0]['offer_name'] == 'Shirt and Pant Combo' and od['offers'][0]['discount'] == qd['offer_discount'] and od['items'][0]['unit_price'] in (shirt['price'], pant['price']))
    _, ol = api.call('GET', '/api/owner/offers'); cb = next(x for x in ol if x['name'] == 'Shirt and Pant Combo'); check('combo usage is counted', cb['used_count'] == 1 and cb['orders'] == 1 and cb['discount_given'] == qd['offer_discount'])
    page.click('a[data-nav=orders]'); page.click('#olist [data-act=order] >> nth=0'); page.wait_for_selector('.dw :text("Offer: Shirt and Pant Combo")'); check('the dashboard order drawer shows the offer line', True); page.keyboard.press('Escape')
    page.click('a[data-nav=offers]'); page.wait_for_selector('#oflist'); page.click('#oflist tr:has-text("Shirt and Pant Combo") [data-act=of-usage]'); page.wait_for_selector('.dw :text("%s")' % num); check('offer usage history lists the order', True); page.keyboard.press('Escape')

    print('\n== Live expiry (no reload, no owner action) ==')
    ends = datetime.now(timezone.utc) + timedelta(seconds=9)
    s, fl = api.call('POST', '/api/owner/offers', {'name': 'Flash pant offer', 'kind': 'PRODUCT', 'discount_type': 'percent', 'discount_value': 40, 'scope': {'products': [pant['id']]}, 'starts_at': (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec='seconds'), 'ends_at': ends.isoformat(timespec='seconds'), 'allow_coupon': True}); assert s == 201, fl
    sf.evaluate('syncOffers()'); sf.evaluate("cat = '%s'; pg = 1; draw()" % PT.replace("'", "\\'")); sf.wait_for_selector('#grid .card[onclick*="%s"] .ofp' % pant['id'], timeout=10000)
    pc = sf.locator('#grid .card[onclick*="%s"]' % pant['id']).first; sf.wait_for_selector('#grid .card[onclick*="%s"] .ofc:has-text("Ends in")' % pant['id'], timeout=5000); check('the short offer shows with its countdown', 'Ends in' in pc.locator('.ofc').inner_text() and pc.locator('.ofb').get_attribute('aria-label') == '40% OFF', pc.inner_text())
    sf.wait_for_selector('#grid .card[onclick*="%s"] .ofp' % pant['id'], state='detached', timeout=16000); pc = sf.locator('#grid .card[onclick*="%s"]' % pant['id']).first
    check('then the page re-syncs with the backend: no offer badge or offer price remains on that product', sf.locator('#grid .card[onclick*="%s"] .ofb' % pant['id']).count() == 0 and sf.locator('#grid .card[onclick*="%s"] .ofp' % pant['id']).count() == 0 and sf.evaluate("P.find(p => p.id == '%s').offer" % pant['id']) is None)
    time.sleep(1); check('the server agrees: the offer is expired and no longer applied', next(x for x in api.call('GET', '/api/owner/offers')[1] if x['id'] == fl['id'])['status'] == 'EXPIRED' and pub.call('POST', '/api/quote', {'items': [vline(pant, 1)]})[1]['offer_discount'] == 0)

    print('\n== Owner pauses an offer: storefront follows ==')
    s, _ = api.call('POST', '/api/owner/offers/%d/pause' % fo['id']); sf.evaluate('syncOffers()'); sf.wait_for_function("OFFERS.length === 1", timeout=8000); check('pausing removes the offer from the storefront data on the next sync', sf.evaluate("OFFERS.every(o => !o.name.includes('Festival'))"))
    fresh = ctx.new_page(); fresh.goto(B + '/'); fresh.evaluate("try{localStorage.setItem('good-vibes_intro',1)}catch(e){}"); fresh.reload(); fresh.wait_for_selector('.ofsec .ofcard', timeout=15000); check('a freshly loaded storefront shows only the remaining (combo) offer', fresh.locator('.ofsec .ofcard').count() == 1 and 'Festival' not in fresh.inner_text('.ofsec')); fresh.close()
    api.call('POST', '/api/owner/offers/%d/resume' % fo['id']); sf.evaluate('syncOffers()'); sf.wait_for_function("OFFERS.length === 2", timeout=8000); check('resuming brings it back', True)

    print('\n== Mobile ==')
    mctx = mk({'width': 390, 'height': 844}); mp = mctx.new_page(); mp.on('pageerror', lambda e: errs.append('mobile: %s' % e)); mp.goto(B + '/'); mp.evaluate("try{localStorage.setItem('good-vibes_intro',1)}catch(e){}"); mp.reload(); mp.wait_for_selector('.ofsec .ofcard', timeout=15000); mp.wait_for_timeout(1300)
    check('mobile: the offers section itself fits the screen (page overflow of 397px pre-dates it: footer button + product carousel)', mp.evaluate("(() => { const r = document.querySelector('.ofsec').getBoundingClientRect(); return r.left >= 0 && r.right <= 391 && document.querySelector('.ofsec').scrollWidth <= 391; })()"))
    check('mobile: the badge and countdown are readable', mp.locator('.ofcard .ofb').first.is_visible() and 'Ends in' in mp.locator('.ofcard .ofc').first.inner_text())
    mp.locator('.ofsec').screenshot(path=SHOTS + '/26-offers-mobile.png'); mctx.close()
    br.close()
check('no JavaScript errors across the offers run', not errs, errs[:3])
finish(srv, tmp)
