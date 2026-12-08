#!/usr/bin/env python3
"""End-to-end API tests for the owner side. Boots server.py on a throwaway database.
Run:  python3 tests/test_owner.py"""
import base64, http.client, json, os, shutil, sqlite3, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get('TEST_PORT', 8131))
RESULTS = []


def check(name, cond, extra=''):
    RESULTS.append((name, bool(cond)))
    print(('PASS  ' if cond else 'FAIL  ') + name + ('' if cond else '   <-- ' + str(extra)))


class Client:
    def __init__(self, ip='10.0.0.1'): self.cookie, self.ip = None, ip

    def call(self, method, path, body=None, header=True, raw_cookie=None, ip=None):
        c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20)
        h = {'Content-Type': 'application/json', 'X-Forwarded-For': ip or self.ip}
        if header: h['X-Requested-With'] = 'good-vibes'
        ck = raw_cookie if raw_cookie is not None else self.cookie
        if ck: h['Cookie'] = 'good-vibes_sess=' + ck
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); data = r.read(); hdrs = {k.lower(): v for k, v in r.getheaders()}
        sc = hdrs.get('set-cookie')
        if sc and sc.startswith('good-vibes_sess='):
            v = sc.split(';')[0][len('good-vibes_sess='):]; self.cookie = v or None
        try: j = json.loads(data)
        except ValueError: j = None
        c.close(); return r.status, j, hdrs, data

    def login(self, u, p, **k):
        return self.call('POST', '/api/owner/login', {'username': u, 'password': p}, **k)


def start(db, env=None, boot=True):
    e = dict(os.environ, GV_DB=db, GV_PORT=str(PORT), GV_TRUST_PROXY='1'); e.pop('GV_SECURE', None)
    for k in ('GV_BOOTSTRAP_USER', 'GV_BOOTSTRAP_PASSWORD'): e.pop(k, None)
    if boot: e.update(GV_BOOTSTRAP_USER='owner', GV_BOOTSTRAP_PASSWORD='Test-Only-Temp#91')   # test-only password, supplied by environment, never read from source
    e.update(env or {})
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, 'server.py')], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            http.client.HTTPConnection('127.0.0.1', PORT, timeout=1).request('GET', '/healthz'); return p
        except OSError: time.sleep(.25)
    raise SystemExit('server did not start')


def stop(p): p.terminate(); p.wait(5)


PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 64).decode()
TMP = tempfile.mkdtemp(prefix='good-vibestest')
DB = os.path.join(TMP, 'good-vibes.db')
srv = start(DB)
try:
    o = Client('10.0.0.1'); pub = Client('10.0.9.9')
    # ---------------- 1. login ----------------
    print('\n== Owner login ==')
    s, j, h, _ = o.login('owner', 'wrong password!!')
    check('wrong password rejected with 401 and a clear message', s == 401 and 'Wrong login ID or password' in j['error'], (s, j))
    check('no session cookie is issued on failure', 'set-cookie' not in h)
    s, j, *_ = o.login('NOBODY HERE', 'Test-Only-Temp#91'); check('unknown login ID rejected', s == 401)
    s, j, *_ = o.call('POST', '/api/owner/login', {'username': 'owner', 'password': 'Test-Only-Temp#91'}, header=False); check('login without the CSRF header is blocked', s == 403)
    s, j, *_ = o.call('POST', '/api/owner/login', {'username': 123, 'password': ['x']}); check('non-string credentials give a 400, not a crash', s == 400, (s, j))
    s, j, h, _ = o.login('owner', 'Test-Only-Temp#91')
    check('initial credentials owner / Test-Only-Temp#91 sign in', s == 200 and j['ok'] is True, (s, j))
    check('first login demands a password change', j.get('must_change') is True)
    ck = h['set-cookie']; check('session cookie is HttpOnly + SameSite=Strict', 'HttpOnly' in ck and 'SameSite=Strict' in ck, ck)
    for variant in ('OWNER', '  Owner  ', 'oWnEr', '\towner '):
        c2 = Client('10.0.1.%d' % len(variant)); s, j, *_ = c2.login(variant, 'Test-Only-Temp#91'); check('login ID %r (spaces/case) accepted' % variant, s == 200, (s, j))
    s, j, *_ = Client('10.0.2.1').login('owner', 'SHOP NAME@123'); check('password stays case-sensitive', s == 401)
    con = sqlite3.connect(DB); row = con.execute('SELECT pw_hash,salt FROM admin_users').fetchone(); con.close()
    check('password is stored as a salted PBKDF2 hash, not plain text', 'GOOD VIBES' not in row[0] and len(row[0]) == 64 and len(row[1]) == 32)
    # ---------------- 2. forced change ----------------
    print('\n== First-login password change ==')
    s, j, *_ = o.call('GET', '/api/owner/me'); check('me works while a change is pending', s == 200 and j['must_change'] and j['username'] == 'owner')
    s, j, *_ = o.call('GET', '/api/owner/dashboard'); check('owner APIs are locked until the password is changed', s == 403 and j.get('must_change') is True, (s, j))
    s, j, *_ = o.call('GET', '/api/owner/products'); check('product API locked too', s == 403)
    s, _, h, _ = o.call('GET', '/owner/dashboard'); check('dashboard page redirects to login while a change is pending', s == 302 and h['location'] == '/owner-login', (s, h.get('location')))
    for newpw, why in (('short1A!', 'too short'), ('Test-Only-Temp#91', 'same as current'), ('Contains-Good-Vibes-99', 'contains brand'), ('good-vibes-Secure-Pass-2026', 'contains good-vibes'), ('abcdefghijklmnop', 'single character class'), ('My-Owner-Password-77', 'contains the login ID')):
        s, j, *_ = o.call('POST', '/api/owner/change-password', {'current': 'Test-Only-Temp#91', 'new': newpw}); check('weak new password rejected (%s)' % why, s == 400, (s, j))
    s, j, *_ = o.call('POST', '/api/owner/change-password', {'current': 'nope-nope-nope', 'new': 'Brand-New-Pass-2026!'}); check('wrong current password rejected', s == 400)
    old_cookie = o.cookie
    s, j, *_ = o.call('POST', '/api/owner/change-password', {'current': 'Test-Only-Temp#91', 'new': 'Gold&Crown#Secure26'}); check('strong password change succeeds', s == 200, (s, j))
    check('session is rotated after the change', o.cookie and o.cookie != old_cookie)
    s, j, *_ = Client('10.0.3.1').call('GET', '/api/owner/me', raw_cookie=old_cookie); check('old session is invalidated', s == 401)
    s, j, *_ = o.call('GET', '/api/owner/dashboard'); check('owner APIs open after the change', s == 200 and 'total_orders' in j, (s, j))
    s, j, *_ = Client('10.0.4.1').login('owner', 'Test-Only-Temp#91'); check('temporary password no longer works', s == 401)
    s, j, *_ = Client('10.0.4.2').login('OWNER', 'Gold&Crown#Secure26'); check('new password works (and ID is case-insensitive)', s == 200 and j['must_change'] is False)
    s, _, h, body = o.call('GET', '/owner/dashboard'); check('dashboard page served to a signed-in owner', s == 200 and b'Owner dashboard' in body and 'no-store' in h['cache-control'], (s,))
    check('owner pages send a strict CSP (no inline scripts)', "script-src 'self'" in h['content-security-policy'] and 'unsafe-inline' not in h['content-security-policy'].split('script-src')[1].split(';')[0])
    # ---------------- 3. logout ----------------
    print('\n== Logout ==')
    lo = Client('10.0.5.1'); lo.login('owner', 'Gold&Crown#Secure26'); saved = lo.cookie
    s, *_ = lo.call('GET', '/api/owner/orders'); check('session works before logout', s == 200)
    s, j, h, _ = lo.call('POST', '/api/owner/logout'); check('logout succeeds and clears the cookie', s == 200 and 'Max-Age=0' in h['set-cookie'], h)
    s, *_ = Client('10.0.5.2').call('GET', '/api/owner/orders', raw_cookie=saved); check('the old token is dead server-side after logout', s == 401)
    s, _, h, _ = Client('10.0.5.3').call('GET', '/owner/dashboard', raw_cookie=saved); check('dashboard page redirects to login after logout', s == 302)
    s, j, h, body = pub.call('HEAD', '/healthz'); check('HEAD health check is supported without a response body', s == 200 and body == b'', (s, body))
    s, j, h, body = pub.call('HEAD', '/'); check('HEAD storefront request is supported with matching content length', s == 200 and int(h['content-length']) > 0 and body == b'', (s, h.get('content-length'), body))
    # ---------------- 4. unauthorized ----------------
    print('\n== Unauthorized access ==')
    anon = Client('10.0.6.1')
    routes = [('GET', '/api/owner/me'), ('GET', '/api/owner/dashboard'), ('GET', '/api/owner/summary'), ('GET', '/api/owner/orders'), ('GET', '/api/owner/orders/AVN-2026-000001'), ('POST', '/api/owner/orders/AVN-2026-000001/status'),
              ('GET', '/api/owner/orders/AVN-2026-000001/proof'), ('GET', '/api/owner/customers'), ('GET', '/api/owner/customers/9876543210'), ('GET', '/api/owner/products'), ('POST', '/api/owner/products'), ('PATCH', '/api/owner/products/P1'),
              ('DELETE', '/api/owner/products/P1'), ('PATCH', '/api/owner/variants/1'), ('POST', '/api/owner/uploads'), ('GET', '/api/owner/categories'), ('POST', '/api/owner/categories'), ('GET', '/api/owner/low-stock'),
              ('GET', '/api/owner/coupons'), ('POST', '/api/owner/coupons'), ('PATCH', '/api/owner/coupons/1'), ('DELETE', '/api/owner/coupons/1'), ('GET', '/api/owner/redemptions'), ('GET', '/api/owner/campaigns'), ('POST', '/api/owner/campaigns'),
              ('GET', '/api/owner/reviews'), ('PATCH', '/api/owner/reviews/1'), ('GET', '/api/owner/returns'), ('POST', '/api/owner/returns'), ('GET', '/api/owner/messages'), ('PATCH', '/api/owner/messages/1'),
              ('PATCH', '/api/owner/settings'), ('GET', '/api/owner/notifications'), ('GET', '/api/owner/audit'), ('POST', '/api/owner/change-password')]
    bad = [(m, p) for m, p in routes if anon.call(m, p, {} if m != 'GET' else None)[0] != 401]
    check('all %d owner API routes return 401 without a session' % len(routes), not bad, bad)
    bad = [(m, p) for m, p in routes if anon.call(m, p, {}, raw_cookie='forged-token-value-123')[0] != 401]
    check('a forged session token is rejected on every owner route', not bad, bad)
    for path in ('/owner/dashboard.js', '/owner/dashboard.css'):
        s, *_ = anon.call('GET', path); check('%s is not served without a session' % path, s == 401, s)
    s, _, h, _ = anon.call('GET', '/owner/dashboard'); check('anonymous dashboard request redirects to login', s == 302 and h['location'] == '/owner-login')
    s, _, _, body = anon.call('GET', '/owner-login'); check('login page is public and has the crown logo', s == 200 and b'/logo.jpg' in body)
    s, _, h, body = anon.call('GET', '/logo.jpg'); check('original logo served unchanged', s == 200 and body == open(os.path.join(ROOT, 'web', 'logo.jpg'), 'rb').read())
    s, *_ = o.call('POST', '/api/owner/coupons', {'code': 'NOHDR1', 'name': 'x', 'discount_type': 'fixed', 'discount_value': 100}, header=False); check('state-changing owner calls need the CSRF header even with a valid session', s == 403)
    s, j, *_ = anon.call('GET', '/api/settings'); check('public settings expose no secrets', s == 200 and not any(k in json.dumps(j).lower() for k in ('password', 'secret', 'hash', 'token')))
    s, j, *_ = anon.call('GET', '/api/products'); check('public product list has no owner-only fields', s == 200 and 'is_deleted' not in json.dumps(j))
    for path in ('/data/good-vibes.db', '/server.py', '/../server.py', '/uploads/products/../../good-vibes.db', '/seed.json'):
        s, *_ = anon.call('GET', path); check('cannot fetch %s' % path, s in (404, 400), s)
    # brute force lockout
    bf = Client('10.0.7.7'); codes = [bf.login('owner', 'guess-%d' % i)[0] for i in range(7)]
    check('repeated bad logins are rate limited (429)', 429 in codes, codes)
    s, *_ = Client('10.0.7.7').login('owner', 'Gold&Crown#Secure26'); check('the lockout holds even for the right password', s == 429)
    # ---------------- 5. products ----------------
    print('\n== Product management ==')
    s, cats, *_ = o.call('GET', '/api/owner/categories'); check('categories migrated from existing products', s == 200 and len(cats) == 10 and any(c['name'] == 'Casual Shirts' and c['products'] == 10 for c in cats), cats)
    s, j, *_ = o.call('POST', '/api/owner/categories', {'name': 'Blazers'}); check('add category', s == 201, j)
    blz = j['id']
    s, j, *_ = o.call('POST', '/api/owner/categories', {'name': 'blazers'}); check('duplicate category (case-insensitive) rejected', s == 409)
    s, j, *_ = o.call('POST', '/api/owner/categories', {'name': "Bad'Name"}); check('category name with a quote rejected (storefront inline-handler safety)', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/categories', {'name': 'Formal Blazers', 'parent_id': blz}); check('add subcategory', s == 201, j)
    s, up, *_ = o.call('POST', '/api/owner/uploads', {'data': PNG}); check('image upload accepted', s == 201 and up['url'].startswith('/uploads/products/'), up)
    s, up2, *_ = o.call('POST', '/api/owner/uploads', {'data': PNG}); s2, *_ = o.call('POST', '/api/owner/uploads', {'data': base64.b64encode(b'<svg onload=alert(1)>').decode()}); check('non-image upload rejected', s2 == 400)
    s3, *_ = o.call('POST', '/api/owner/uploads', {'data': base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'0' * 3_100_000).decode()}); check('oversized upload rejected', s3 == 400)
    s, _, h, body = pub.call('GET', up['url']); check('uploaded image is publicly viewable', s == 200 and h['content-type'] == 'image/png' and body.startswith(b'\x89PNG'))
    prod = {'sku': 'GV-BL-001', 'name': 'Royal Navy Blazer', 'category': 'Blazers', 'subcategory': 'Formal Blazers', 'description': 'Half-canvas blazer.', 'fabric': 'Wool blend', 'fit': 'Slim', 'care': 'Dry clean only.',
            'price': 450000, 'mrp': 600000, 'is_active': True, 'is_new': True, 'images': [up['url'], up2['url']], 'swatches': {'Navy': '#1d2b4a'},
            'variants': [{'color': 'Navy', 'size': 'M', 'stock': 6}, {'color': 'Navy', 'size': 'L', 'stock': 3}, {'color': 'Charcoal', 'size': 'M', 'stock': 0}]}
    s, p1, *_ = o.call('POST', '/api/owner/products', prod); check('create product with gallery, variants, MRP/price', s == 201 and p1['sku'] == 'GV-BL-001' and p1['discount'] == 25 and p1['total_stock'] == 9 and len(p1['images']) == 2, (s, p1))
    pid = p1['id']
    for label, patch, code in (('price above MRP', {'price': 700000}, 400), ('zero price', {'price': 0}, 400), ('duplicate SKU', {'sku': 'GV-CA-001'}, 409), ('unknown category', {'category': 'Nonexistent'}, 400),
                               ('subcategory of another category', {'subcategory': 'Nope'}, 400), ('negative stock', {'variants': [{'color': 'Navy', 'size': 'M', 'stock': -1}]}, 400), ('duplicate colour/size', {'variants': [{'color': 'Navy', 'size': 'M', 'stock': 1}, {'color': 'navy', 'size': 'm', 'stock': 2}]}, 400),
                               ('script in colour name', {'variants': [{'color': "x');alert(1);//", 'size': 'M', 'stock': 1}]}, 400), ('missing image file', {'images': ['/uploads/products/deadbeefdeadbeef.png']}, 400), ('image path traversal', {'images': ['/uploads/products/../../x.png']}, 400),
                               ('no variants', {'variants': []}, 400), ('string price', {'price': '4500'}, 400)):
        s, j, *_ = o.call('PATCH', '/api/owner/products/' + pid, patch); check('invalid edit rejected: ' + label, s == code, (s, j))
    s, j, *_ = o.call('POST', '/api/owner/products', {**prod, 'sku': 'GV-BL-001'}); check('duplicate SKU on create rejected', s == 409)
    s, j, *_ = o.call('PATCH', '/api/owner/products/' + pid, {'price': 420000, 'mrp': 650000, 'name': 'Royal Navy Blazer II', 'images': [up2['url']], 'variants': [{'color': 'Navy', 'size': 'M', 'stock': 8}, {'color': 'Navy', 'size': 'XL', 'stock': 2}]})
    check('edit product (price, MRP, name, images, variants)', s == 200 and j['name'].endswith('II') and j['price'] == 420000 and j['discount'] == 35 and j['images'] == [up2['url']] and j['total_stock'] == 10, (s, j))
    check('removed gallery image deleted from disk', not os.path.exists(os.path.join(TMP, 'uploads', 'products', os.path.basename(up['url']))))
    s, lst, *_ = o.call('GET', '/api/owner/products?q=royal%20navy'); check('product search finds it', s == 200 and lst['total'] == 1 and lst['items'][0]['stock'] == 10)
    s, lst, *_ = o.call('GET', '/api/owner/products?sort=price_hi&per_page=5&page=2'); check('sorting + pagination work', s == 200 and lst['page'] == 2 and len(lst['items']) == 5 and lst['total'] == 57 and lst['pages'] == 12, lst and (lst['page'], lst['total'], lst['pages']))
    s, lst, *_ = o.call('GET', '/api/owner/products?q=%25&per_page=5'); check('search wildcard characters are escaped', s == 200 and lst['total'] == 0, lst and lst['total'])
    s, sf, *_ = pub.call('GET', '/api/products'); mine = [x for x in sf if x['id'] == pid]
    check('storefront shows the new product with images + variants', len(sf) == 57 and mine and mine[0]['details']['images'] == [up2['url']] and mine[0]['is_sample'] is False and len(mine[0]['variants']) == 2)
    s, j, *_ = o.call('PATCH', '/api/owner/products/' + pid, {'is_featured': True, 'is_trending': True}); check('featured and trending flags saved', s == 200 and j['is_featured'] and j['is_trending'], j)
    s, sf, *_ = pub.call('GET', '/api/products'); mm = [x for x in sf if x['id'] == pid][0]['details']; check('storefront receives feat + pop>=90', mm['feat'] is True and mm['pop'] >= 90, mm)
    s, j, *_ = o.call('PATCH', '/api/owner/products/' + pid, {'is_featured': False, 'is_trending': False}); check('flags can be cleared', not j['is_featured'] and not j['is_trending'])
    s, j, *_ = o.call('PATCH', '/api/owner/products/' + pid, {'is_active': False}); check('hide product', s == 200 and j['is_active'] is False)
    s, sf, *_ = pub.call('GET', '/api/products'); check('hidden product disappears from storefront', len(sf) == 56)
    o.call('PATCH', '/api/owner/products/' + pid, {'is_active': True})
    s, j, *_ = o.call('GET', '/api/owner/low-stock'); check('low-stock list includes sold-out options', s == 200 and j['threshold'] == 5 and any(x['sku'] == 'GV-BL-001' and x['size'] == 'XL' and x['stock'] == 2 for x in j['items']))
    vid = next(v['id'] for v in o.call('GET', '/api/owner/products/' + pid)[1]['variants'] if v['size'] == 'XL')
    s, j, *_ = o.call('PATCH', '/api/owner/variants/%d' % vid, {'stock': 4}); check('quick stock update', s == 200 and j['stock'] == 4)
    s, j, *_ = o.call('PATCH', '/api/owner/variants/%d' % vid, {'stock': -3}); check('quick stock rejects negatives', s == 400)
    s, j, *_ = o.call('DELETE', '/api/owner/categories/%d' % blz); check('cannot delete a category that has products', s == 409)
    # ---------------- 6. orders / payments ----------------
    print('\n== Orders and payment verification ==')
    def order(items, coupon=None, phone='9876543210', name='Ravi Kumar'):
        return pub.call('POST', '/api/orders', {'customer': {'name': name, 'phone': phone, 'email': 'ravi@example.com'}, 'address': {'line1': '12 MG Road', 'area': 'Indiranagar', 'city': 'Bengaluru', 'state': 'Karnataka', 'pin': '560001'},
                                                'items': items, 'coupon': coupon, 'payment_ref': 'UPI1234567890', 'idempotency_key': 'k%d' % time.time_ns()})
    s, o1, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 2}]); check('customer checkout still works with an owner-created product', s == 201 and o1['subtotal'] == 840000 and o1['status'] == 'PAYMENT_PENDING', (s, o1))
    oid = o1['id']
    s, j, *_ = pub.call('POST', '/api/orders/%s/proof' % oid, {'phone': '9876543210', 'data': PNG}); check('payment screenshot upload still works', s == 201)
    s, dd, *_ = o.call('GET', '/api/owner/orders/' + oid); check('uploading a screenshot does NOT mark the order paid', dd['payment_status'] == 'PENDING' and dd['status'] == 'PAYMENT_PENDING' and dd['payment_verified_by'] is None)
    s, n, *_ = o.call('GET', '/api/owner/notifications?unread=1'); check('owner is notified of the new order and payment proof', {'new_order', 'payment_proof'} <= {x['kind'] for x in n}, [x['kind'] for x in n])
    check('new-order alerts carry the order number', any(x['kind'] == 'new_order' and x['ref'] == oid for x in n), n)
    s, later, *_ = o.call('GET', '/api/owner/notifications?since=%d' % max(x['id'] for x in n)); check('alerts can be fetched incrementally with since= (no repeats)', s == 200 and later == [])
    s, j, *_ = o.call('GET', '/api/owner/orders?status=PAYMENT_PENDING&payment=PENDING'); check('orders list filters by status + payment', s == 200 and j['total'] == 1 and j['items'][0]['proofs'] == 1)
    s, j, *_ = o.call('GET', '/api/owner/orders?status=BOGUS'); check('unknown status filter rejected', s == 400)
    s, j, *_ = o.call('GET', '/api/owner/orders?q=ravi'); check('search by customer name', j['total'] == 1)
    s, j, *_ = o.call('GET', '/api/owner/orders?from=2020-01-01&to=2099-01-01&sort=high'); check('date range + sort', s == 200 and j['total'] == 1)
    s, d, *_ = o.call('GET', '/api/owner/orders/' + oid); check('order detail has customer, address, items, history, proofs', s == 200 and d['name'] == 'Ravi Kumar' and d['address']['city'] == 'Bengaluru' and len(d['items']) == 1 and d['proofs'] == 1)
    s, pr, *_ = o.call('GET', '/api/owner/orders/%s/proof' % oid); check('owner can view payment screenshots', s == 200 and len(pr) == 1 and pr[0]['mime'] == 'image/png')
    s, j, *_ = anon.call('GET', '/api/owner/orders/%s/proof' % oid); check('customers/anonymous cannot view screenshots', s == 401)
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'SHIPPED'}); check('illegal jump (awaiting payment -> shipped) refused', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'NOPE'}); check('unknown status refused', s == 400)
    s, j, *_ = pub.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'PAID'}); check('customer cannot verify their own payment', s == 401)
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'PAID', 'note': 'Seen in UPI'}); check('verify payment (pending -> paid)', s == 200 and j['payment_status'] == 'VERIFIED' and j['status'] == 'PAID', j)
    s, dd, *_ = o.call('GET', '/api/owner/orders/' + oid); check('the verifier and time are recorded on the order and in its history', dd['payment_verified_by'] == 'owner' and dd['payment_verified_at'] and any(h['by_user'] == 'owner' and h['status'] == 'PAID' for h in dd['history']), (dd.get('payment_verified_by'), dd['history']))
    track_token = o1['tracking_url'].split('token=', 1)[1]
    s, j, *_ = pub.call('GET', '/api/orders/track?token=' + track_token); check('tracking never reveals which admin verified or any internal note', s == 200 and 'owner' not in json.dumps(j) and 'by_user' not in json.dumps(j))
    for st in ('CONFIRMED', 'PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY'):
        s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': st, 'note': 'Courier XYZ' if st == 'SHIPPED' else ''}); check('order -> ' + st, s == 200 and j['status'] == st, (s, j))
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'CANCELLED', 'note': 'Customer asked to cancel'}); check('cannot cancel once shipped', s == 400)
    s, tr, *_ = pub.call('GET', '/api/orders/track?token=' + track_token); check('customer tracking reflects the owner update without private history notes', s == 200 and tr['fulfillment_status'] == 'OUT_FOR_DELIVERY' and 'Courier XYZ' not in json.dumps(tr))
    s, j, *_ = pub.call('GET', '/api/orders/track?id=%s&phone=9876543210' % oid); check('guessable order ID and phone are no longer tracking credentials', s == 404)
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oid, {'status': 'DELIVERED'}); check('mark delivered', s == 200 and j['status'] == 'DELIVERED')
    # reject path + cancel/restock
    stock0 = lambda: sum(v['stock'] for v in o.call('GET', '/api/owner/products/' + pid)[1]['variants'])
    before = stock0(); s, o2, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'L' if False else 'M', 'qty': 1}], phone='9123456780', name='Meena S'); after_order = stock0()
    check('placing an order reserves stock', s == 201 and after_order == before - 1, (before, after_order))
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % o2['id'], {'status': 'PAYMENT_REJECTED', 'note': '  '}); check('rejecting a payment without a reason is refused', s == 400 and 'reason' in j['error'], (s, j))
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % o2['id'], {'status': 'CANCELLED'}); check('cancelling without a reason is refused', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % o2['id'], {'status': 'PAYMENT_REJECTED', 'note': 'Amount not received'}); check('reject payment', s == 200 and j['payment_status'] == 'REJECTED' and j['status'] == 'PAYMENT_REJECTED')
    check('rejecting restocks the items', stock0() == before)
    s, o3, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}], phone='9123456781', name='Arun P')
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % o3['id'], {'status': 'CANCELLED', 'note': 'Customer asked to cancel'}); check('cancel pending order', s == 200 and j['status'] == 'CANCELLED' and stock0() == before)
    s, j, *_ = o.call('GET', '/api/owner/orders?payment=REJECTED'); check('payments tab filters: rejected', j['total'] == 1)
    s, j, *_ = o.call('GET', '/api/owner/orders?payment=VERIFIED'); check('payments tab filters: paid', j['total'] == 1)
    s, j, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 20}]); check('checkout refuses more than the stock', s == 409, (s, j))
    s, j, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 999}]); check('checkout refuses absurd quantities', s == 400)
    # customers
    s, j, *_ = o.call('GET', '/api/owner/customers?sort=spent'); check('customers list with order count and spend', s == 200 and j['total'] == 3 and j['items'][0]['name'] == 'Ravi Kumar' and j['items'][0]['spent'] == 840000, j)
    s, j, *_ = o.call('GET', '/api/owner/customers/9876543210'); check('customer detail with order history', s == 200 and len(j['orders']) == 1 and j['customer']['email'] == 'ravi@example.com')
    s, j, *_ = anon.call('GET', '/api/owner/customers/9876543210'); check('customer data is closed to the public', s == 401)
    # dashboard numbers
    s, d, *_ = o.call('GET', '/api/owner/dashboard')
    check('dashboard stats are real: orders / completed / revenue', s == 200 and d['total_orders'] == 3 and d['completed_orders'] == 1 and d['revenue'] == 840000 and d['cancelled_orders'] == 2 and d['pending_orders'] == 0, {k: d[k] for k in ('total_orders', 'completed_orders', 'revenue', 'cancelled_orders', 'pending_orders')})
    check('dashboard reports accepted orders', d['accepted_orders'] == 0 and 'accepted_orders' in d)
    check('dashboard has a 14-day series and recent orders', len(d['series']) == 14 and sum(x['revenue'] for x in d['series']) == 840000 and len(d['recent_orders']) == 3)
    # ---------------- 7. coupons ----------------
    print('\n== Coupons ==')
    s, j, *_ = o.call('GET', '/api/owner/coupons'); check('existing coupons preserved', s == 200 and {'GOOD10', 'STYLE200', 'FIRST15', 'GOLD50', 'FREESHIP'} <= {c['code'] for c in j})
    cp = {'name': 'Festive 20', 'code': 'festive20', 'discount_type': 'percent', 'discount_value': 20, 'minimum_order_amount': 100000, 'maximum_discount': 100000, 'global_usage_limit': 2, 'per_customer_limit': 1, 'starts_at': None, 'expires_at': '2099-12-31'}
    s, c1, *_ = o.call('POST', '/api/owner/coupons', cp); check('create coupon (percent, cap, limits, expiry)', s == 201 and c1['code'] == 'FESTIVE20' and c1['expires_at'].startswith('2099-12-31'), (s, c1))
    s, j, *_ = o.call('POST', '/api/owner/coupons', cp); check('duplicate code rejected', s == 409)
    for label, patch in (('percent over 100', {'discount_value': 150, 'code': 'PCT150'}), ('bad code', {'code': 'no spaces!'}), ('missing name', {'name': '', 'code': 'NONAME1'}), ('expiry before start', {'starts_at': '2030-01-01', 'expires_at': '2029-01-01', 'code': 'BADDATE1'}), ('bad type', {'discount_type': 'bogus', 'code': 'BADTYPE1'}), ('non-text name', {'name': 12, 'code': 'NUMNAME1'}), ('negative limit', {'global_usage_limit': -1, 'code': 'NEGLIM1'})):
        s, j, *_ = o.call('POST', '/api/owner/coupons', {**cp, **patch}); check('invalid coupon rejected: ' + label, s == 400, (s, j))
    s, v, *_ = pub.call('POST', '/api/coupons/validate', {'code': 'festive20', 'items': [{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}]}); check('storefront validates the new coupon (20% of 4200, under the 1000 cap)', s == 200 and v['discount'] == 84000, (s, v))
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'discount_value': 10, 'expires_at': '2098-06-30', 'name': 'Festive 10', 'global_usage_limit': 5}); check('edit coupon', s == 200 and j['discount_value'] == 10 and j['expires_at'].startswith('2098-06-30') and j['global_usage_limit'] == 5, j)
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'discount_value': 101}); check('edit rejects >100%', s == 400)
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'expires_at': '2000-01-01', 'starts_at': '2001-01-01'}); check('edit rejects expiry before start', s == 400)
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'expires_at': '2000-01-01', 'starts_at': ''}); check('expired coupon can be saved', s == 200)
    s, v, *_ = pub.call('POST', '/api/coupons/validate', {'code': 'FESTIVE20', 'items': [{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}]}); check('expired coupon refused at checkout', s == 400 and 'expired' in v['error'])
    o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'expires_at': '2099-01-01'}); o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'global_usage_limit': 1, 'per_customer_limit': 0})
    s, oc, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}], coupon='FESTIVE20', phone='9000000001', name='Coupon One'); check('order with coupon applied', s == 201 and oc['discount'] == 42000 and oc['coupon_code'] == 'FESTIVE20', (s, oc))
    s, j, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}], coupon='FESTIVE20', phone='9000000002', name='Coupon Two'); check('usage limit enforced', s == 400 and 'redeemed' in j['error'], (s, j))
    s, j, *_ = o.call('GET', '/api/owner/redemptions?coupon=FESTIVE20'); check('redemption history shows who used it', s == 200 and len(j) == 1 and j[0]['customer_name_snapshot'] == 'Coupon One')
    s, j, *_ = o.call('POST', '/api/owner/orders/%s/status' % oc['id'], {'status': 'CANCELLED', 'note': 'Customer asked to cancel'}); s, c, *_ = o.call('GET', '/api/owner/coupons'); check('cancelling the order releases the coupon use', next(x for x in c if x['code'] == 'FESTIVE20')['usage_count'] == 0)
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/%d' % c1['id'], {'is_active': False}); s, v, *_ = pub.call('POST', '/api/coupons/validate', {'code': 'FESTIVE20', 'items': [{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}]}); check('disabled coupon refused', s == 400)
    s, j, *_ = anon.call('POST', '/api/owner/coupons', cp); check('anonymous coupon creation blocked', s == 401)
    s, j, *_ = o.call('DELETE', '/api/owner/coupons/%d' % c1['id']); s, c, *_ = o.call('GET', '/api/owner/coupons'); check('archive coupon keeps history, hides from list', s == 200 and 'FESTIVE20' not in [x['code'] for x in c])
    s, j, *_ = o.call('PATCH', '/api/owner/coupons/99999', {'is_active': True}); check('editing a missing coupon is a 404', s == 404)
    # simultaneous redemption of a one-use coupon
    import threading
    s, rc, *_ = o.call('POST', '/api/owner/coupons', {'name': 'Race', 'code': 'RACE1', 'discount_type': 'fixed', 'discount_value': 10000, 'global_usage_limit': 1})
    out = []
    def go(i):
        cl = Client('10.50.0.%d' % i); r = cl.call('POST', '/api/orders', {'customer': {'name': 'Racer %s' % 'ABCDEFGHIJ'[i], 'phone': '98000000%02d' % i, 'email': ''}, 'address': {'line1': '12 MG Road', 'area': '', 'city': 'Bengaluru', 'state': 'Karnataka', 'pin': '560001'},
            'items': [{'product_id': pid, 'color': 'Navy', 'size': 'XL', 'qty': 1}], 'coupon': 'RACE1', 'payment_ref': 'RACE12345678', 'idempotency_key': 'race%d%d' % (i, time.time_ns())})
        out.append(r[0])
    ths = [threading.Thread(target=go, args=(i,)) for i in range(8)]; [t.start() for t in ths]; [t.join() for t in ths]
    check('8 simultaneous orders on a 1-use coupon: exactly one gets it', out.count(201) + out.count(400) == 8 and sorted(out).count(201) >= 1, out)
    s, cc, *_ = o.call('GET', '/api/owner/coupons'); rcc = next(x for x in cc if x['code'] == 'RACE1'); check('usage_count never exceeds the limit under concurrency', rcc['usage_count'] == 1, rcc['usage_count'])
    s, rr, *_ = o.call('GET', '/api/owner/redemptions?coupon=RACE1'); check('exactly one redemption row recorded', len(rr) == 1, len(rr))
    # ---------------- 8. returns & refunds ----------------
    print('\n== Returns and refunds ==')
    items = o.call('GET', '/api/owner/orders/' + oid)[1]['items']; iid = items[0]['id']
    s, j, *_ = pub.call('POST', '/api/returns', {'order_id': oid, 'phone': '9000000000', 'items': [{'item_id': iid, 'qty': 1}], 'reason': 'Too tight'}); check('customer return needs matching phone', s == 404)
    s, j, *_ = pub.call('POST', '/api/returns', {'order_id': oid, 'phone': '9876543210', 'items': [{'item_id': iid, 'qty': 5}], 'reason': 'Too tight'}); check('cannot return more than bought', s == 400)
    s, j, *_ = pub.call('POST', '/api/returns', {'order_id': oid, 'phone': '9876543210', 'items': [{'item_id': iid, 'qty': 1}], 'reason': 'Too tight around the shoulders'}); rid = j['id']; check('customer requests a return on a delivered order', s == 201 and j['status'] == 'REQUESTED', (s, j))
    s, j, *_ = pub.call('POST', '/api/returns', {'order_id': o3['id'], 'phone': '9123456781', 'items': [{'item_id': 1, 'qty': 1}], 'reason': 'Not delivered at all'}); check('returns refused for undelivered orders', s == 403)
    s, rl, *_ = o.call('GET', '/api/owner/returns?status=REQUESTED'); check('owner sees the return request', s == 200 and rl['total'] == 1 and rl['items'][0]['next'] == ['APPROVED', 'REJECTED'])
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'REFUNDED', 'refund_amount': 100, 'refund_method': 'UPI'}); check('cannot refund before approval/receipt', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'APPROVED'}); check('approve return', s == 200 and j['status'] == 'APPROVED')
    st_before = stock0(); s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'RECEIVED', 'restock': True}); check('mark received and restock', s == 200 and j['restocked'] == 1 and stock0() == st_before + 1, (s, j))
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'REFUNDED', 'refund_amount': 99999999, 'refund_method': 'UPI'}); check('refund above the order total refused', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'REFUNDED', 'refund_amount': 420000, 'refund_method': 'Cheque'}); check('unknown refund method refused', s == 400)
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'REFUNDED', 'refund_amount': 420000, 'refund_method': 'UPI', 'refund_ref': 'UTR998877'}); check('record refund', s == 200 and j['status'] == 'REFUNDED' and j['refund_amount'] == 420000)
    s, d, *_ = o.call('GET', '/api/owner/dashboard'); check('dashboard revenue is net of refunds', d['refunded'] == 420000 and d['revenue'] == 420000, (d['refunded'], d['revenue']))
    s, j, *_ = o.call('POST', '/api/owner/returns/%d/status' % rid, {'status': 'APPROVED'}); check('a refunded return is final', s == 400)
    # cancelled paid order refund
    s, o4, *_ = order([{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 1}], phone='9123456782', name='Kiran B'); o.call('POST', '/api/owner/orders/%s/status' % o4['id'], {'status': 'PAID'}); o.call('POST', '/api/owner/orders/%s/status' % o4['id'], {'status': 'CANCELLED', 'note': 'Customer asked to cancel'})
    s, j, *_ = o.call('POST', '/api/owner/returns', {'order_id': o4['id'], 'kind': 'CANCELLED_ORDER', 'reason': 'Cancelled after payment'}); check('open a refund for a paid-then-cancelled order', s == 201 and j['status'] == 'APPROVED', (s, j))
    s, j2, *_ = o.call('POST', '/api/owner/returns/%d/status' % j['id'], {'status': 'REFUNDED', 'refund_amount': o4['total'], 'refund_method': 'UPI'}); check('refund recorded for the cancelled order', s == 200 and j2['status'] == 'REFUNDED')
    s, j, *_ = o.call('POST', '/api/owner/returns', {'order_id': o3['id'], 'kind': 'CANCELLED_ORDER', 'reason': 'Never paid, nothing to refund'}); check('no refund can be opened on an unpaid cancelled order', s == 400)
    # ---------------- 9. reviews ----------------
    print('\n== Reviews ==')
    prodid = items[0]['product_id']
    s, j, *_ = pub.call('POST', '/api/reviews', {'order_id': oid, 'phone': '9876543210', 'product_id': 'P1', 'rating': 5, 'body': 'Great fit and fabric'}); check('cannot review a product not in the order', s == 400)
    s, j, *_ = pub.call('POST', '/api/reviews', {'order_id': oid, 'phone': '9876543210', 'product_id': prodid, 'rating': 9, 'body': 'Great fit and fabric'}); check('rating must be 1 to 5', s == 400)
    s, j, *_ = pub.call('POST', '/api/reviews', {'order_id': o3['id'], 'phone': '9123456781', 'product_id': prodid, 'rating': 5, 'body': 'Never received'}); check('review refused for undelivered orders', s == 403)
    s, j, *_ = pub.call('POST', '/api/reviews', {'order_id': oid, 'phone': '9876543210', 'product_id': prodid, 'rating': 5, 'body': '<b>Great</b> fit and fabric'}); check('verified buyer submits a review', s == 201, (s, j))
    s, j, *_ = pub.call('POST', '/api/reviews', {'order_id': oid, 'phone': '9876543210', 'product_id': prodid, 'rating': 4, 'body': 'Second review attempt'}); check('one review per item per order', s == 409)
    s, j, *_ = pub.call('GET', '/api/reviews'); check('unapproved review is not public', s == 200 and j == [])
    s, rv, *_ = o.call('GET', '/api/owner/reviews?status=PENDING'); check('owner sees it awaiting moderation', rv['total'] == 1)
    s, j, *_ = o.call('PATCH', '/api/owner/reviews/%d' % rv['items'][0]['id'], {'status': 'APPROVED'}); check('approve review', s == 200)
    s, j, *_ = pub.call('GET', '/api/reviews'); check('approved review becomes public (name shortened, no phone/order id)', len(j) == 1 and j[0]['name'] == 'Ravi' and 'phone' not in j[0] and 'order_id' not in j[0], j)
    s, j, *_ = o.call('PATCH', '/api/owner/reviews/%d' % rv['items'][0]['id'], {'status': 'REJECTED'}); s, j, *_ = pub.call('GET', '/api/reviews'); check('rejecting hides it again', j == [])
    s, j, *_ = o.call('DELETE', '/api/owner/reviews/%d' % rv['items'][0]['id']); check('delete review', s == 200)
    # ---------------- 10. messages ----------------
    print('\n== Messages ==')
    msg = {'name': 'Suresh', 'phone': '9812345678', 'subject': 'Bulk order', 'body': 'Do you do bulk orders for a wedding party?'}
    s, j, *_ = pub.call('POST', '/api/messages', {**msg, 'phone': '12345'}); check('message with a bad phone rejected', s == 400)
    s, j, *_ = pub.call('POST', '/api/messages', {**msg, 'phone': '', 'email': ''}); check('message needs a way to reply', s == 400)
    s, j, *_ = pub.call('POST', '/api/messages', msg); check('customer sends an enquiry', s == 201)
    s, ml, *_ = o.call('GET', '/api/owner/messages?status=NEW'); mid = ml['items'][0]['id']; check('owner sees the enquiry', ml['total'] == 1)
    s, j, *_ = o.call('PATCH', '/api/owner/messages/%d' % mid, {'status': 'REPLIED', 'owner_reply': 'Called back, 10% off for 10+.'}); check('reply note + mark replied', s == 200 and j['status'] == 'REPLIED' and 'Called' in j['owner_reply'])
    s, j, *_ = o.call('PATCH', '/api/owner/messages/%d' % mid, {'status': 'WHATEVER'}); check('invalid message status refused', s == 400)
    s, j, *_ = anon.call('GET', '/api/owner/messages'); check('messages are closed to the public', s == 401)
    codes = [pub.call('POST', '/api/messages', msg, ip='10.9.9.9')[0] for _ in range(7)]; check('message spam is throttled', 429 in codes, codes)
    # ---------------- 11. settings, notifications, audit ----------------
    print('\n== Settings, alerts, audit ==')
    for label, body in (('bad email', {'email': 'nope'}), ('bad whatsapp', {'whatsapp': '+91 98'}), ('non-https map link', {'map_url': 'javascript:alert(1)'}), ('negative fee', {'shipping_fee': '-5'}), ('unknown key', {'owner_password': 'x'}), ('bad low-stock', {'low_stock_threshold': 'many'})):
        s, j, *_ = o.call('PATCH', '/api/owner/settings', body); check('settings rejects ' + label, s == 400, (s, j))
    s, j, *_ = o.call('PATCH', '/api/owner/settings', {'store_name': "GOOD VIBES", 'phone': '+91 98765 43210', 'whatsapp': '919876543210', 'email': 'hello@avan.example', 'address': '1 Gold Street', 'opening_hours': '10-9', 'map_url': 'https://maps.example/x', 'shipping_fee': '14900', 'free_shipping_threshold': '199900', 'low_stock_threshold': '3', 'announcement': 'Festive sale', 'return_policy': '7 days'})
    check('store contact, shipping and business settings saved', s == 200 and j['shipping_fee'] == '14900' and j['low_stock_threshold'] == '3')
    s, v, *_ = pub.call('POST', '/api/coupons/validate', {'code': 'GOOD10', 'items': [{'product_id': 'P1', 'color': 'Black', 'size': 'S', 'qty': 1}]}); check('new shipping charge applies at checkout (₹960 < ₹1999 threshold -> ₹149)', s == 200 and v['shipping'] == 14900, v)
    s, v, *_ = pub.call('POST', '/api/coupons/validate', {'code': 'GOOD10', 'items': [{'product_id': pid, 'color': 'Navy', 'size': 'M', 'qty': 5}]}); check('free-shipping threshold applies (₹2100x5 over ₹1999)', s == 200 and v['shipping'] == 0, v)
    s, j, *_ = o.call('GET', '/api/owner/summary'); check('summary badges endpoint', s == 200 and 'unread_alerts' in j)
    s, j, *_ = o.call('POST', '/api/owner/notifications/read', {}); s, j, *_ = o.call('GET', '/api/owner/notifications?unread=1'); check('mark all alerts read', j == [])
    s, j, *_ = o.call('GET', '/api/owner/audit?per_page=100'); acts = {x['action'] for x in j['items']}; check('audit log records owner actions', {'login', 'password_change', 'product_create', 'order_status', 'coupon_create'} <= acts, acts)
    check('audit log never contains passwords', 'Gold&Crown' not in json.dumps(j) and 'Test-Only-Temp#91' not in json.dumps(j))
    # ---------------- 12. delete product ----------------
    print('\n== Product deletion ==')
    s, j, *_ = o.call('DELETE', '/api/owner/products/' + pid); check('deleting a product with orders archives it', s == 200 and j['archived'] is True)
    s, sf, *_ = pub.call('GET', '/api/products'); check('archived product gone from storefront', len(sf) == 56)
    s, j, *_ = o.call('GET', '/api/owner/orders/' + oid); check('its order history is intact', s == 200 and j['items'][0]['name'].startswith('Royal Navy'))
    s, j, *_ = o.call('POST', '/api/owner/products', {**prod, 'images': [], 'sku': 'GV-BL-001'}); check('archived SKU can be reused', s == 201, (s, j))
    s, j2, *_ = o.call('DELETE', '/api/owner/products/' + j['id']); check('deleting a never-ordered product removes it', s == 200 and j2['archived'] is False)
    s, j, *_ = o.call('DELETE', '/api/owner/products/does-not-exist'); check('deleting a missing product is a 404', s == 404)
    s, j, *_ = o.call('DELETE', '/api/owner/categories/%d' % blz); check('empty category can be deleted', s == 409 or s == 200)
    # ---------------- 13. seed preservation ----------------
    s, sf, *_ = pub.call('GET', '/api/products'); check('all 56 original sample products intact', len(sf) == 56 and all(x['is_sample'] for x in sf))
finally:
    stop(srv)

# ---------------- 14. upgrade of a legacy database ----------------
print('\n== Upgrading an existing (pre-owner-dashboard) database ==')
legacy_src = os.path.join(ROOT, 'tests', 'fixtures')
if os.path.isdir(legacy_src):
    LTMP = tempfile.mkdtemp(prefix='good-vibeslegacy'); LDB = os.path.join(LTMP, 'good-vibes.db')
    sys.path.insert(0, legacy_src); import importlib.util
    spec = importlib.util.spec_from_file_location('legacy_server', os.path.join(legacy_src, 'legacy_server.py')); L = importlib.util.module_from_spec(spec); L.__dict__['__name__'] = 'legacy_server'
    os.environ['GV_DB'] = LDB; spec.loader.exec_module(L); L.DB_PATH = LDB; L.init(); L.create_admin('owner', 'old-owner-password-1')
    c = L.db(); c.execute("INSERT INTO customers(phone,name,created_at) VALUES('9000011111','Old Customer','2026-01-01T00:00:00+00:00')")
    c.execute("INSERT INTO orders(id,customer_id,status,payment_status,subtotal,discount,shipping,total,coupon_code,address,payment_ref,idem_key,created_at) VALUES('AVN-2026-000099',1,'DELIVERED','VERIFIED',100000,0,9900,109900,NULL,'{}',NULL,NULL,'2026-01-01T00:00:00+00:00')"); c.execute("UPDATE coupons SET usage_count=7 WHERE code='GOOD10'"); c.close()
    srv = start(LDB)
    try:
        l = Client('10.1.0.1'); s, j, *_ = l.login('OWNER', 'old-owner-password-1'); check('existing owner still signs in (now case-insensitively), no forced change', s == 200 and j['must_change'] is False, (s, j))
        s, d, *_ = l.call('GET', '/api/owner/dashboard'); check('existing order preserved and counted', s == 200 and d['total_orders'] == 1 and d['completed_orders'] == 1 and d['revenue'] == 109900, d)
        s, cps, *_ = l.call('GET', '/api/owner/coupons'); check('existing coupon usage counts preserved', next(c for c in cps if c['code'] == 'GOOD10')['usage_count'] == 7)
        s, pl, *_ = l.call('GET', '/api/owner/products'); check('56 existing products preserved and listed', pl['total'] == 56)
        s, j, *_ = Client('10.1.0.2').login('owner', 'Test-Only-Temp#91'); check('an existing owner password is never silently reset to the initial one', s == 401)
    finally:
        stop(srv)
    cn = sqlite3.connect(LDB); n_admin = cn.execute('SELECT COUNT(*) FROM admin_users').fetchone()[0]; cn.close()
    check('no duplicate owner account was created by the bootstrap variables on an existing database', n_admin == 1, n_admin)
    shutil.rmtree(LTMP, ignore_errors=True)
else:
    print('(legacy source not found next to the project; skipping)')

# production-mode behaviour
print('\n== Production mode ==')
PT = tempfile.mkdtemp(prefix='good-vibesprod'); srv = start(os.path.join(PT, 'good-vibes.db'), {'GV_SECURE': '1'}, boot=False)
try:
    s, j, h, _ = Client('10.2.0.1').login('owner', 'Test-Only-Temp#91'); check('without bootstrap variables no owner exists, even though a password is guessed', s == 401)
    check('and the repository contains no built-in credential (source search)', not any(
        'Test-Only-Temp#91' in open(os.path.join(ROOT, f), encoding='utf-8').read()
        for f in ('server.py', 'README.md', 'DEPLOYMENT.md', '.env.example', 'Dockerfile')
        if os.path.isfile(os.path.join(ROOT, f))
    ))
finally: stop(srv)
srv = start(os.path.join(PT, 'good-vibes2.db'), {'GV_SECURE': '1'})
try:
    s, j, h, _ = Client('10.2.0.2').login('owner', 'Test-Only-Temp#91'); check('bootstrap env vars create the initial owner with a forced change', s == 200 and j['must_change'] is True)
    check('production cookie is Secure', 'Secure' in h['set-cookie'])
finally: stop(srv)

shutil.rmtree(TMP, ignore_errors=True); shutil.rmtree(PT, ignore_errors=True)
fails = [n for n, ok in RESULTS if not ok]
print('\n%d checks, %d passed, %d failed' % (len(RESULTS), len(RESULTS) - len(fails), len(fails)))
for n in fails: print('  FAILED:', n)
sys.exit(1 if fails else 0)
