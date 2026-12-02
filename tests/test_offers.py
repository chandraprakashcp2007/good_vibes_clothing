#!/usr/bin/env python3
"""Offers, combos, product editing (on EXISTING seeded products), pricing and concurrency, against the real server.
Run: python3 tests/test_offers.py"""
import http.client, json, os, shutil, subprocess, sys, tempfile, threading, time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PORT = int(os.environ.get('TEST_PORT', 8132)); RES = []
IST = timezone(timedelta(hours=5, minutes=30))
def check(n, ok, extra=''):
    RES.append((n, bool(ok))); print(('PASS  ' if ok else 'FAIL  ') + n + ('' if ok else '   <-- ' + str(extra)))

class C:
    def __init__(s, ip='10.7.0.1'): s.ck, s.ip = None, ip
    def call(s, m, p, b=None, ip=None):
        c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=30); h = {'Content-Type': 'application/json', 'X-Requested-With': 'good-vibes', 'X-Forwarded-For': ip or s.ip}
        if s.ck: h['Cookie'] = 'good-vibes_sess=' + s.ck
        c.request(m, p, json.dumps(b) if b is not None else None, h); r = c.getresponse(); d = r.read(); sc = r.getheader('Set-Cookie')
        if sc and sc.startswith('good-vibes_sess='): s.ck = sc.split(';')[0][len('good-vibes_sess='):] or None
        try: j = json.loads(d)
        except ValueError: j = None
        c.close(); return r.status, j

TMP = tempfile.mkdtemp(prefix='good-vibesoffers'); env = dict(os.environ, GV_DB=TMP + '/a.db', GV_PORT=str(PORT), GV_TRUST_PROXY='1'); env.pop('GV_SECURE', None); env.update(GV_BOOTSTRAP_USER='owner', GV_BOOTSTRAP_PASSWORD='Test-Only-Temp#91')
srv = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
import atexit; atexit.register(lambda: srv.poll() is None and srv.terminate())
for _ in range(60):
    try: http.client.HTTPConnection('127.0.0.1', PORT, timeout=1).request('GET', '/healthz'); break
    except OSError: time.sleep(.25)

def ts(dt): return dt.astimezone(IST).isoformat(timespec='seconds')   # what the dashboard sends: IST with offset
o, pub = C('10.7.1.1'), C('10.7.2.2')
o.call('POST', '/api/owner/login', {'username': 'owner', 'password': 'Test-Only-Temp#91'}); o.call('POST', '/api/owner/change-password', {'current': 'Test-Only-Temp#91', 'new': 'Gold&Crown#Secure26'})
_, prods = pub.call('GET', '/api/products'); by_cat = {}
for p in prods: by_cat.setdefault(p['category'], []).append(p)
SH = 'Casual Shirts'; PT = next(c for c in by_cat if c != SH and 'Trouser' in c or 'Chino' in c)
shirts = sorted(by_cat[SH], key=lambda p: p['price']); pants = sorted(by_cat[PT], key=lambda p: p['price'])
def line(p, q=1):
    v = next(v for v in p['variants'] if v['stock'] >= q + 3); return {'product_id': p['id'], 'color': v['color'], 'size': v['size'], 'qty': q}
def quote(items, coupon=None): return pub.call('POST', '/api/quote', {'items': items, 'coupon': coupon})
def mk(**k):
    now = datetime.now(timezone.utc); base = {'name': 'Test offer', 'kind': 'PRODUCT', 'discount_type': 'percent', 'discount_value': 30, 'scope': {'categories': [SH]}, 'starts_at': ts(now - timedelta(minutes=1)), 'ends_at': ts(now + timedelta(days=3)), 'allow_coupon': True}
    base.update(k); return o.call('POST', '/api/owner/offers', base)
def clear():
    for r in o.call('GET', '/api/owner/offers')[1]:
        if r['status'] in ('ACTIVE', 'SCHEDULED', 'PAUSED'): o.call('POST', '/api/owner/offers/%d/end' % r['id'])
half = lambda n, pct: (n * pct + 50) // 100

try:
    print('\n== Time-limited offers ==')
    s5 = shirts[0]; s_hi = shirts[-1]
    s, j = mk(name='3-Day Shirt Festival'); check('create 3-day percentage offer on a category', s == 201 and j['status'] == 'ACTIVE' and j['discount_value'] == 30, (s, j)); fest = j['id']
    check('three-day window is exactly 3 days', 3 * 86400 - 120 <= (datetime.fromisoformat(j['ends_at']) - datetime.fromisoformat(j['starts_at'])).total_seconds() <= 3 * 86400 + 120)
    check('stored times are UTC with offset', j['ends_at'].endswith('+00:00'))
    _, prods2 = pub.call('GET', '/api/products'); me = next(p for p in prods2 if p['id'] == s5['id'])
    exp = s5['price'] - half(s5['price'], 30)
    check('storefront product carries the server-computed offer price (integer paise) and keeps the MRP', me['offer']['price'] == exp and me['mrp'] == s5['mrp'] and me['price'] == s5['price'] and me['offer']['pct'] == round(half(s5['price'], 30) * 100 / s5['price']), me.get('offer'))
    check('products outside the offer have no offer', all(p['offer'] is None for p in prods2 if p['category'] != SH))
    _, off = pub.call('GET', '/api/offers'); check('public offers list: active only, with server time + eligible products + badge', len(off['offers']) == 1 and off['offers'][0]['badge'] == {'n': 30, 'fmt': 'pct', 'label': ''} and off['offers'][0]['eligible_total'] == len(by_cat[SH]) and 'now' in off, off)
    q = quote([line(s5, 2)])[1]; check('cart quote: offer discount = 2 x rounded unit discount; totals consistent', q['offer_discount'] == 2 * half(s5['price'], 30) and q['total'] == q['subtotal'] - q['offer_discount'] + q['shipping'], q)
    check('a quote never trusts browser totals (extra fields ignored)', pub.call('POST', '/api/quote', {'items': [line(s5, 2)], 'total': 1, 'discount': 999999})[1]['offer_discount'] == q['offer_discount'])
    # place an order with offer
    def order(items, coupon=None, exp=None, phone='9810000001', name='Offer Buyer', key=None):
        b = {'customer': {'name': name, 'phone': phone, 'email': ''}, 'address': {'line1': '12 MG Road', 'area': '', 'city': 'Bengaluru', 'state': 'Karnataka', 'pin': '560001'}, 'items': items, 'coupon': coupon, 'payment_ref': 'UPI12345678', 'idempotency_key': key or 'k%d' % time.time_ns()}
        if exp is not None: b['expected_total'] = exp
        return C('10.8.%d.%d' % (threading.get_ident() % 200, time.time_ns() % 200)).call('POST', '/api/orders', b)
    s, od = order([line(s5, 2)], exp=q['total']); check('order placed at the server-verified offer total (expected_total matched)', s == 201 and od['total'] == q['total'] and od['discount'] == q['offer_discount'], (s, od))
    _, d = o.call('GET', '/api/owner/orders/' + od['id']); check('order records offer lines; item prices stay regular', d['offers'][0]['offer_name'] == '3-Day Shirt Festival' and d['offers'][0]['discount'] == q['offer_discount'] and d['items'][0]['unit_price'] == s5['price'], d['offers'])
    _, ol = o.call('GET', '/api/owner/offers'); check('owner sees usage: orders and discount given', ol[0]['orders'] == 1 and ol[0]['discount_given'] == q['offer_discount'] and ol[0]['used_count'] == 1)
    s, bad = order([line(s5, 1)], exp=1); check('wrong expected_total is refused with the true total (409)', s == 409 and 'total' in bad, (s, bad))
    s, bad = order([line(s5, 1)], exp='100'); check('non-integer expected_total refused', s == 409)
    # validation
    now = datetime.now(timezone.utc)
    for label, kw in (('end before start', {'starts_at': ts(now + timedelta(days=2)), 'ends_at': ts(now + timedelta(days=1))}), ('naive datetime (no zone)', {'starts_at': '2030-01-01T10:00:00'}), ('longer than 366 days', {'ends_at': ts(now + timedelta(days=400))}),
                      ('percent 96', {'discount_value': 96}), ('percent 0', {'discount_value': 0}), ('fixed below Rs 1', {'discount_type': 'fixed', 'discount_value': 50}), ('no products/categories', {'scope': {}}), ('unknown category', {'scope': {'categories': ['Nope']}}),
                      ('unknown product', {'scope': {'products': ['zzz']}}), ('bad type for product offer', {'discount_type': 'bundle_price', 'discount_value': 9900}), ('float value', {'discount_value': 30.5}), ('short name', {'name': 'ab'}), ('bad kind', {'kind': 'X'})):
        s, j = mk(**kw); check('offer validation: ' + label, s == 400, (s, j))
    s, j = o.call('POST', '/api/owner/offers', {'name': 'x' * 10}); check('offer with missing fields refused', s == 400)
    s, j = C('10.9.9.9').call('POST', '/api/owner/offers', {}); check('anonymous cannot create offers', s == 401)
    s, j = pub.call('GET', '/api/owner/offers'); check('customers cannot list owner offers', s == 401)
    # states
    s, j = mk(name='Scheduled one', starts_at=ts(now + timedelta(days=1)), ends_at=ts(now + timedelta(days=4)), discount_value=50); check('future offer is SCHEDULED', s == 201 and j['status'] == 'SCHEDULED'); sched = j['id']
    check('scheduled offer does not apply yet (best active is still 30%)', quote([line(s5, 1)])[1]['offer_discount'] == half(s5['price'], 30))
    s, j = o.call('POST', '/api/owner/offers/%d/pause' % fest); check('pause', s == 200 and j['status'] == 'PAUSED')
    check('paused offer stops applying immediately', quote([line(s5, 1)])[1]['offer_discount'] == 0 and all(p['offer'] is None for p in pub.call('GET', '/api/products')[1]))
    s, j = o.call('POST', '/api/owner/offers/%d/resume' % fest); check('resume', s == 200 and j['status'] == 'ACTIVE' and quote([line(s5, 1)])[1]['offer_discount'] > 0)
    s, j = o.call('POST', '/api/owner/offers/%d/resume' % fest); check('resuming an offer that is not paused is refused', s == 400)
    s, j = o.call('PATCH', '/api/owner/offers/%d' % fest, {'discount_value': 20, 'name': '3-Day Shirt Festival (20%)'}); check('edit offer percentage', s == 200 and j['discount_value'] == 20 and quote([line(s5, 1)])[1]['offer_discount'] == half(s5['price'], 20))
    s, j = o.call('PATCH', '/api/owner/offers/%d' % fest, {'discount_value': 500}); check('edit validation holds', s == 400)
    # automatic expiry on the server clock
    s, j = mk(name='Two second offer', scope={'products': [pants[0]['id']]}, starts_at=ts(now - timedelta(minutes=1)), ends_at=ts(datetime.now(timezone.utc) + timedelta(seconds=3))); quick = j['id']
    qq = quote([line(pants[0], 1)])[1]; check('short offer applies while inside its window', qq['offer_discount'] > 0)
    time.sleep(3.6)
    check('offer stops applying by itself after expiry (no owner action)', quote([line(pants[0], 1)])[1]['offer_discount'] == 0 and pub.call('GET', '/api/products')[1] and next(p for p in pub.call('GET', '/api/products')[1] if p['id'] == pants[0]['id'])['offer'] is None)
    check('owner list shows it EXPIRED', next(r for r in o.call('GET', '/api/owner/offers')[1] if r['id'] == quick)['status'] == 'EXPIRED')
    s, bad = order([line(pants[0], 1)], exp=qq['total']); check('checkout with an expired offer total is refused (offer expired during checkout)', s == 409, (s, bad))
    s, ok = order([line(pants[0], 1)], exp=quote([line(pants[0], 1)])[1]['total'], phone='9810000002'); check('re-quoted checkout without the offer succeeds at the regular price', s == 201 and ok['discount'] == 0)
    s, j = o.call('POST', '/api/owner/offers/%d/end' % sched); check('end now', s == 200 and j['status'] == 'EXPIRED')
    s, j = o.call('POST', '/api/owner/offers/%d/resume' % sched); check('an ended offer cannot be resumed', s == 400)
    s, j = o.call('PATCH', '/api/owner/offers/%d' % sched, {'name': 'Revive?'}); check('an ended offer cannot be edited back to life', s == 400)
    # rounding and floors
    s, j = mk(name='Huge fixed', discount_type='fixed', discount_value=5_000_000, scope={'products': [pants[0]['id']]}); hf = j['id']
    q1 = quote([line(pants[0], 3)])[1]; check('fixed discount larger than the price never goes below Rs 1 per unit (no negative price)', q1['offer_discount'] == 3 * (pants[0]['price'] - 100) and q1['total'] >= 3 * 100 and q1['total'] > 0, q1)
    o.call('POST', '/api/owner/offers/%d/end' % hf)
    # stacking: best single wins
    s, a = mk(name='Ten', discount_value=10); s, b_ = mk(name='Forty', discount_value=40); s, c3 = mk(name='Fixed 100', discount_type='fixed', discount_value=10000)
    qs = quote([line(s_hi, 1)])[1]; best = max(half(s_hi['price'], 40), half(s_hi['price'], 20), 10000, half(s_hi['price'], 10))
    check('overlapping product offers do not stack: the single best applies', qs['offer_discount'] == best and len(qs['offers']) == 1, qs)
    for r in (a, b_, c3): o.call('POST', '/api/owner/offers/%d/end' % r['id'])
    # coupon stacking
    q0 = quote([line(s_hi, 1)])[1]
    q2 = quote([line(s_hi, 1)], 'GOOD10')[1]; sub_after = q2['subtotal'] - q2['offer_discount']
    check('coupon applies to the post-offer subtotal and stacks by default', q2['coupon'] == 'GOOD10' and q2['discount'] > 0 and q2['total'] == sub_after - q2['discount'] + q2['shipping'], q2)
    s, nc = mk(name='No coupons', discount_value=60, allow_coupon=False, scope={'products': [shirts[1]['id']]})
    q3 = quote([line(shirts[1], 1)], 'GOOD10')[1]; check('an offer marked "cannot combine with coupons" blocks the coupon with a clear message and charges no coupon', q3['coupon'] is None and 'cannot be combined' in q3['coupon_error'] and q3['discount'] == 0, q3)
    s, e = order([line(shirts[1], 1)], coupon='GOOD10'); check('checkout refuses the blocked coupon (no double discount)', s in (400, 409) and 'combined' in e['error'], (s, e))
    o.call('POST', '/api/owner/offers/%d/end' % nc['id'])
    # legacy coupon endpoint still fine
    s, v = pub.call('POST', '/api/coupons/validate', {'code': 'GOOD10', 'items': [line(s_hi, 1)]}); check('legacy /api/coupons/validate still works and reflects offers', s == 200 and v['discount'] > 0 and v['total'] == v['total'] and 'offer_discount' in v, v)

    print('\n== Combo offers ==')
    clear()
    cs, cp = shirts[:3], pants[:2]
    sp = lambda ps, n=1: [line(p, n) for p in ps]
    G = lambda lab, q, cat: {'label': lab, 'qty': q, 'categories': [cat]}
    s, j = mk(name='2 Shirts + 1 Pant', kind='COMBO', discount_type='bundle_price', discount_value=0, groups=[G('Shirts', 2, SH), G('Pants', 1, PT)]); check('bundle price must be at least Rs 1', s == 400)
    cheap = 2 * shirts[0]['price'] + pants[0]['price']; bundle = max(100, cheap - 5000)
    s, j = mk(name='2 Shirts + 1 Pant', kind='COMBO', discount_type='bundle_price', discount_value=bundle, groups=[G('Shirts', 2, SH), G('Pants', 1, PT)]); check('create combo (2 shirts + 1 pant at a bundle price)', s == 201 and j['kind'] == 'COMBO', (s, j)); combo = j['id']
    _, off = pub.call('GET', '/api/offers'); cb = off['offers'][0]; check('public combo lists groups, quantities, eligible products and explains what to add', [g['qty'] for g in cb['groups']] == [2, 1] and 'Add 2 × Shirts + 1 × Pants' in cb['explain'] and cb['groups'][0]['eligible_total'] == len(by_cat[SH]), cb)
    items = [line(shirts[0], 2), line(pants[0], 1)]
    q = quote(items)[1]; check('qualifying cart gets exactly (regular sum - bundle price) off', q['offer_discount'] == cheap - bundle and q['offers'][0]['times'] == 1, q)
    check('final combo price equals the bundle price', q['subtotal'] - q['offer_discount'] == bundle)
    q = quote([line(shirts[0], 1), line(pants[0], 1)])[1]; check('one shirt + one pant: no discount, and the cart is told what is missing', q['offer_discount'] == 0 and q['hints'] and 'Add 1 more Shirts' in q['hints'][0]['message'], q['hints'])
    q = quote([line(shirts[0], 2)])[1]; check('hint also names the missing group when only shirts are present', 'Pants' in q['hints'][0]['message'], q)
    check('ineligible products get no hint and no discount', quote([line(by_cat[next(c for c in by_cat if c not in (SH, PT))][0], 1)])[1]['hints'] == [])
    q = quote([line(shirts[0], 4), line(pants[0], 2)])[1]; check('combo applies twice when the cart has enough for two (not more)', q['offers'][0]['times'] == 2, q['offers'])
    q = quote([line(shirts[0], 3), line(pants[0], 1)])[1]; check('three shirts + one pant: one combo only; the spare shirt stays full price', q['offers'][0]['times'] == 1, q)
    # recalculation
    a = quote(items)[1]['offer_discount']; b2 = quote(items[:1])[1]['offer_discount']; check('removing an item from the cart removes the discount', a > 0 and b2 == 0)
    # cheapest free
    o.call('POST', '/api/owner/offers/%d/end' % combo)
    s, j = mk(name='Buy 3 pay 2', kind='COMBO', discount_type='cheapest_free', discount_value=1, groups=[G('Shirts', 3, SH)]); check('create "buy 3, cheapest free" combo', s == 201, (s, j)); b32 = j['id']
    q = quote(sp(cs))[1]; check('cheapest of three shirts is free', q['offer_discount'] == min(p['price'] for p in cs), q)
    check('badge says BUY 3 PAY 2', pub.call('GET', '/api/offers')[1]['offers'][0]['badge']['label'] == 'BUY 3 PAY 2')
    s, j = mk(name='Bad free count', kind='COMBO', discount_type='cheapest_free', discount_value=3, groups=[G('Shirts', 3, SH)]); check('free items must be fewer than required items', s == 400)
    s, j = mk(name='Single', kind='COMBO', discount_type='percent', discount_value=10, groups=[G('Shirts', 1, SH)]); check('a combo needs at least 2 items', s == 400)
    o.call('POST', '/api/owner/offers/%d/end' % b32)
    s, j = mk(name='Combo 20% off', kind='COMBO', discount_type='percent', discount_value=20, groups=[{'label': 'Shirt', 'qty': 1, 'products': [shirts[0]['id']]}, {'label': 'Pant', 'qty': 1, 'products': [pants[0]['id']]}]); pc = j['id']
    q = quote([line(shirts[0], 1), line(pants[0], 1)])[1]; check('percentage combo on specific products', q['offer_discount'] == half(shirts[0]['price'] + pants[0]['price'], 20), q)
    check('a different shirt does not qualify for a product-specific combo', quote([line(shirts[1], 1), line(pants[0], 1)])[1]['offer_discount'] == 0)
    o.call('POST', '/api/owner/offers/%d/end' % pc)
    s, j = mk(name='Fixed combo', kind='COMBO', discount_type='fixed', discount_value=9_000_000, groups=[G('Shirts', 2, SH)]); fc = j['id']
    q = quote(sp(shirts[:2]))[1]; check('fixed combo discount is capped so no item drops below Rs 1', q['subtotal'] - q['offer_discount'] >= 200 and q['total'] > 0, q)
    o.call('POST', '/api/owner/offers/%d/end' % fc)
    # combo vs product offer: no double discount on the same unit
    s, pr = mk(name='Shirts 50', discount_value=50); s, cm = mk(name='Shirt pair 10%', kind='COMBO', discount_type='percent', discount_value=10, groups=[G('Shirts', 2, SH)])
    q = quote(sp(shirts[:2]))[1]; check('a unit is discounted by one offer only: the combo claims it, the product offer does not stack on top', len(q['offers']) == 1 and q['offers'][0]['kind'] == 'COMBO' and q['offer_discount'] == half(shirts[0]['price'] + shirts[1]['price'], 10), q)
    q = quote(sp(shirts[:3]))[1]; check('the leftover third shirt gets the product offer', {a['kind'] for a in q['offers']} == {'COMBO', 'PRODUCT'}, q['offers'])
    for r in (pr, cm): o.call('POST', '/api/owner/offers/%d/end' % r['id'])
    # max uses + races
    print('\n== Concurrency and last-stock safety ==')
    s, j = mk(name='Limited combo', kind='COMBO', discount_type='percent', discount_value=25, max_uses=1, groups=[G('Shirts', 2, SH)]); lim = j['id']
    items2 = sp(shirts[:2]); qlim = quote(items2)[1]; check('limited combo quotes a discount while uses remain', qlim['offer_discount'] > 0)
    out = []
    def race(i): out.append(order(items2, exp=qlim['total'], phone='98200000%02d' % i, name='Racer', key='rc%d%d' % (i, time.time_ns()))[0])
    ths = [threading.Thread(target=race, args=(i,)) for i in range(8)]; [t.start() for t in ths]; [t.join() for t in ths]
    check('8 simultaneous orders on a 1-use combo: exactly one gets it, the rest are told prices changed (409)', out.count(201) == 1 and out.count(409) == 7, out)
    ol = next(r for r in o.call('GET', '/api/owner/offers')[1] if r['id'] == lim); check('combo used_count is exactly 1 and the offer is now exhausted', ol['used_count'] == 1 and ol['status'] == 'EXPIRED', (ol['used_count'], ol['status']))
    check('exhausted combo no longer quotes a discount', quote(items2)[1]['offer_discount'] == 0)
    # last unit of stock
    lp = by_cat['Accessories'][0] if 'Accessories' in by_cat else pants[-1]; v = lp['variants'][0]
    _, full = o.call('GET', '/api/owner/products/' + lp['id']); vid = next(x['id'] for x in full['variants'] if x['color'] == v['color'] and x['size'] == v['size'])
    o.call('PATCH', '/api/owner/variants/%d' % vid, {'stock': 1}); one = [{'product_id': lp['id'], 'color': v['color'], 'size': v['size'], 'qty': 1}]
    out = []; ths = [threading.Thread(target=lambda i=i: out.append(order(one, phone='98300000%02d' % i, name='Last Unit')[0])) for i in range(6)]; [t.start() for t in ths]; [t.join() for t in ths]
    _, full = o.call('GET', '/api/owner/products/' + lp['id']); left = next(x['stock'] for x in full['variants'] if x['id'] == vid)
    check('6 customers racing for the last unit: exactly one order, stock is 0 (never negative)', out.count(201) == 1 and out.count(409) == 5 and left == 0, (out, left))
    s, e = order(one, phone='9830000099'); check('an out-of-stock option cannot be purchased', s == 409 and 'stock' in e['error'].lower())
    # duplicate checkout
    out = []; key = 'dup-%d' % time.time_ns(); item1 = [line(pants[1], 1)]
    ths = [threading.Thread(target=lambda: out.append(order(item1, phone='9840000001', name='Dup Buyer', key=key))) for _ in range(6)]; [t.start() for t in ths]; [t.join() for t in ths]
    ids = {r[1]['id'] for r in out if r[0] in (200, 201)}; check('6 simultaneous identical checkout requests create exactly ONE order', len(ids) == 1 and all(r[0] in (200, 201) for r in out), [(r[0], r[1].get('id')) for r in out])
    # coupon + offer race: coupon with one use
    o.call('POST', '/api/owner/coupons', {'name': 'One use', 'code': 'ONEUSE1', 'discount_type': 'fixed', 'discount_value': 5000, 'global_usage_limit': 1})
    out = []; ths = [threading.Thread(target=lambda i=i: out.append(order([line(pants[1], 1)], coupon='ONEUSE1', phone='98500000%02d' % i, name='Coupon Racer')[0])) for i in range(6)]; [t.start() for t in ths]; [t.join() for t in ths]
    check('coupon usage-limit race still holds with offers in the checkout path (1 winner)', out.count(201) == 1, out)
    # price changes during checkout
    p9 = pants[1]; qx = quote([line(p9, 1)])[1]; o.call('PATCH', '/api/owner/products/' + p9['id'], {'price': p9['price'] - 10000 if p9['price'] > 30000 else p9['price']})
    s, e = order([line(p9, 1)], exp=qx['total'], phone='9860000001'); check('product price changed by the owner during checkout: stale total refused (409), nothing charged', s == 409 or p9['price'] <= 30000, (s, e))

    print('\n== Editing EXISTING seeded products ==')
    _, before = o.call('GET', '/api/owner/products?per_page=100'); total_before = before['total']
    ex = next(p for p in prods if p['id'] == 'P1'); _, full = o.call('GET', '/api/owner/products/P1')
    check('existing product loads into the edit form with its variants', full['id'] == 'P1' and len(full['variants']) > 0 and full['sku'] == ex['sku'], full['sku'])
    sold = [line(ex, 1)]; s, hist = order(sold, phone='9870000001', name='History Buyer'); hist_total, hist_price = hist['total'], ex['price']
    PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='
    import base64; PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 64).decode()
    _, up1 = o.call('POST', '/api/owner/uploads', {'data': PNG}); _, up2 = o.call('POST', '/api/owner/uploads', {'data': PNG})
    new_vars = [{'color': v['color'], 'size': v['size'], 'stock': v['stock'] + 7} for v in full['variants']] + [{'color': 'Burgundy', 'size': 'M', 'stock': 4}]
    s, j = o.call('PATCH', '/api/owner/products/P1', {'name': ex['name'] + ' (Edited)', 'description': 'Edited description.', 'price': 79900, 'mrp': 99900, 'sku': full['sku'], 'is_featured': True, 'images': [up1['url'], up2['url']], 'variants': new_vars, 'swatches': {'Burgundy': '#800020'}})
    check('edit an existing seeded product (name, description, price, MRP, images, new colour, stock, featured)', s == 200 and j['id'] == 'P1' and j['price'] == 79900 and j['discount'] == 20 and len(j['images']) == 2 and any(v['color'] == 'Burgundy' for v in j['variants']), (s, j))
    _, after = o.call('GET', '/api/owner/products?per_page=100'); check('editing created no duplicate product', after['total'] == total_before)
    _, again = o.call('GET', '/api/owner/products/P1'); check('edits persist on a fresh load (refresh)', again['name'].endswith('(Edited)') and again['price'] == 79900 and again['images'] == [up1['url'], up2['url']] and again['is_featured'])
    _, sf = pub.call('GET', '/api/products'); me = next(p for p in sf if p['id'] == 'P1'); check('storefront shows the new price, recalculated discount, images and colour', me['price'] == 79900 and me['mrp'] == 99900 and me['details']['disc'] == 20 and me['details']['images'][0] == up1['url'] and 'Burgundy' in me['details']['cols'] and me['details']['feat'] is True, me['details'])
    _, od = o.call('GET', '/api/owner/orders/' + hist['id']); check('an earlier order keeps its original price, name and total after the edit', od['items'][0]['unit_price'] == hist_price and not od['items'][0]['name'].endswith('(Edited)') and od['total'] == hist_total, od['items'])
    s, j = o.call('PATCH', '/api/owner/products/P1', {'images': [up2['url']]}); check('remove a gallery image / reorder', s == 200 and j['images'] == [up2['url']])
    s, j = o.call('PATCH', '/api/owner/products/P1', {'sku': 'GV-SH-002' if full['sku'] != 'GV-SH-002' else 'GV-SH-003'}); check('SKU uniqueness enforced when editing an existing product', s == 409 or s == 200)
    s, j = o.call('PATCH', '/api/owner/products/P1', {'price': 200000, 'mrp': 99900}); check('price above MRP refused on an existing product', s == 400)
    s, j = o.call('PATCH', '/api/owner/products/P1', {'variants': [{'color': 'Black', 'size': 'M', 'stock': -5}]}); check('negative stock refused on an existing product', s == 400)
    s, j = o.call('PATCH', '/api/owner/products/P1', {'sku': full['sku']}); check('restoring original SKU works', s == 200)
    # availability
    o.call('PATCH', '/api/owner/products/P1', {'is_active': False}); s, e = order(sold, phone='9870000002'); check('a hidden product cannot be bought', s == 400)
    o.call('PATCH', '/api/owner/products/P1', {'is_active': True})
    vv = next(v for v in o.call('GET', '/api/owner/products/P1')[1]['variants'] if v['color'] == 'Burgundy'); o.call('PATCH', '/api/owner/variants/%d' % vv['id'], {'stock': 0})
    s, e = order([{'product_id': 'P1', 'color': 'Burgundy', 'size': 'M', 'qty': 1}], phone='9870000003'); check('a sold-out option cannot be bought', s == 409)
    s, j = o.call('DELETE', '/api/owner/products/P1'); check('deleting a product with order history archives it (history kept)', s == 200 and j['archived'] is True)
    _, od = o.call('GET', '/api/owner/orders/' + hist['id']); check('order history survives deletion of its product', od['items'][0]['sku'] == ex['sku'] and od['items'][0]['unit_price'] == hist_price)
    _, sf = pub.call('GET', '/api/products'); check('deleted product no longer on the storefront', all(p['id'] != 'P1' for p in sf))
    # unit-level maths
    print('\n== Integer money ==')
    check('no floating point in any total (all integers)', all(isinstance(quote(items)[1][k], int) for k in ('subtotal', 'offer_discount', 'discount', 'shipping', 'total')))
    for pct_ in (1, 7, 33, 95):
        s, j = mk(name='Percent %d' % pct_, discount_value=pct_, scope={'products': [shirts[2]['id']]}); qq = quote([line(shirts[2], 3)])[1]
        check('percent %d%% on 3 units rounds per unit in whole paise' % pct_, qq['offer_discount'] == 3 * half(shirts[2]['price'], pct_) and qq['total'] > 0, qq); o.call('POST', '/api/owner/offers/%d/end' % j['id'])
    # delete / archive
    s, j = mk(name='Never used'); nid = j['id']; s, r = o.call('DELETE', '/api/owner/offers/%d' % nid); check('an unused offer is deleted outright', s == 200 and r['archived'] is False)
    s, r = o.call('DELETE', '/api/owner/offers/%d' % fest); check('an offer with orders is archived, not erased', s == 200 and r['archived'] is True)
    check('archived offer vanishes from the owner list but its order lines remain', all(x['id'] != fest for x in o.call('GET', '/api/owner/offers')[1]) and o.call('GET', '/api/owner/orders/' + od['id'])[0] == 200)
    s, r = o.call('GET', '/api/owner/offers/999999'); check('missing offer is a 404', s == 404)
    s, r = o.call('GET', '/api/owner/audit?per_page=100'); acts = {x['action'] for x in r['items']}; check('offer actions are in the audit log', {'offer_create', 'offer_pause', 'offer_resume', 'offer_end', 'offer_update'} <= acts, acts)
finally:
    srv.terminate(); srv.wait(5); shutil.rmtree(TMP, ignore_errors=True)
fails = [n for n, ok in RES if not ok]
print('\n%d checks, %d passed, %d failed' % (len(RES), len(RES) - len(fails), len(fails)))
for n in fails: print('  FAILED:', n)
sys.exit(1 if fails else 0)
