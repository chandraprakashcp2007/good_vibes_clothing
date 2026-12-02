#!/usr/bin/env python3
"""GOOD VIBES backend. SQLite + Python standard library only.
Run:            python3 server.py
Create owner:   python3 server.py create-owner <username>
All money is stored as integer paise."""
import json, os, re, sqlite3, hashlib, hmac, secrets, sys, time, getpass
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')
STATIC = {'/': ('index.html', 'text/html; charset=utf-8'), '/index.html': ('index.html', 'text/html; charset=utf-8'), '/api-layer.js': ('api-layer.js', 'application/javascript; charset=utf-8')}
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
DB_PATH = os.environ.get('GV_DB', os.path.join(HERE, 'data', 'good-vibes.db'))
SECURE_COOKIE = os.environ.get('GV_SECURE') == '1'
LOGIN_FAILS = {}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS admin_users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, pw_hash TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, admin_id INTEGER NOT NULL REFERENCES admin_users(id), expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY, sku TEXT UNIQUE NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, price INTEGER NOT NULL CHECK(price>0), mrp INTEGER NOT NULL CHECK(mrp>=price), is_active INTEGER NOT NULL DEFAULT 1, is_sample INTEGER NOT NULL DEFAULT 0, details TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS variants(id INTEGER PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id), color TEXT NOT NULL, size TEXT NOT NULL, stock INTEGER NOT NULL CHECK(stock>=0), UNIQUE(product_id,color,size));
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, phone TEXT UNIQUE NOT NULL, name TEXT NOT NULL, email TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coupons(id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT UNIQUE NOT NULL,
 discount_type TEXT NOT NULL CHECK(discount_type IN('percent','fixed','free_shipping')), discount_value INTEGER NOT NULL DEFAULT 0,
 minimum_order_amount INTEGER NOT NULL DEFAULT 0, maximum_discount INTEGER NOT NULL DEFAULT 0, global_usage_limit INTEGER NOT NULL DEFAULT 0,
 usage_count INTEGER NOT NULL DEFAULT 0 CHECK(usage_count>=0), per_customer_limit INTEGER NOT NULL DEFAULT 0, starts_at TEXT, expires_at TEXT,
 is_active INTEGER NOT NULL DEFAULT 1, is_archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), status TEXT NOT NULL, payment_status TEXT NOT NULL,
 subtotal INTEGER NOT NULL, discount INTEGER NOT NULL, shipping INTEGER NOT NULL, total INTEGER NOT NULL, coupon_code TEXT, address TEXT NOT NULL,
 payment_ref TEXT, idem_key TEXT UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), variant_id INTEGER NOT NULL, product_id TEXT NOT NULL, sku TEXT NOT NULL, name TEXT NOT NULL, color TEXT NOT NULL, size TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0), unit_price INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS coupon_redemptions(id INTEGER PRIMARY KEY, coupon_id INTEGER NOT NULL REFERENCES coupons(id), customer_id INTEGER NOT NULL REFERENCES customers(id),
 order_id TEXT NOT NULL UNIQUE REFERENCES orders(id), coupon_code_snapshot TEXT NOT NULL, coupon_name_snapshot TEXT NOT NULL, customer_name_snapshot TEXT NOT NULL,
 customer_phone_snapshot TEXT NOT NULL, customer_email_snapshot TEXT, original_order_amount INTEGER NOT NULL, discount_amount INTEGER NOT NULL, final_order_amount INTEGER NOT NULL,
 redemption_status TEXT NOT NULL CHECK(redemption_status IN('ACTIVE','RELEASED')), redeemed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_history(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), status TEXT NOT NULL, note TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY, admin_id INTEGER, action TEXT NOT NULL, detail TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), provider TEXT NOT NULL, provider_order_id TEXT UNIQUE, provider_payment_id TEXT, amount INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payment_events(event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, received_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT, banner_image TEXT, discount_text TEXT, position TEXT NOT NULL DEFAULT 'home_top', starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payment_proofs(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), file TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_red_coupon ON coupon_redemptions(coupon_id, customer_id);
CREATE INDEX IF NOT EXISTS ix_orders_cust ON orders(customer_id);
CREATE INDEX IF NOT EXISTS ix_variants_prod ON variants(product_id);
'''

TRANS = {'PAYMENT_PENDING': {'PAID', 'PAYMENT_REJECTED', 'CANCELLED'}, 'PAID': {'CONFIRMED', 'CANCELLED'},
         'CONFIRMED': {'PROCESSING', 'CANCELLED'}, 'PROCESSING': {'PACKED', 'CANCELLED'}, 'PACKED': {'SHIPPED', 'CANCELLED'},
         'SHIPPED': {'OUT_FOR_DELIVERY', 'DELIVERED'}, 'OUT_FOR_DELIVERY': {'DELIVERED'}}


class Err(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def db():
    c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA journal_mode=WAL')
    return c


def init(seed=True):
    os.makedirs(os.path.dirname(DB_PATH) or '.', exist_ok=True)
    c = db()
    c.executescript(SCHEMA)
    c.execute("INSERT OR IGNORE INTO settings VALUES('shipping_fee','9900'),('free_shipping_threshold','149900')")
    if not c.execute('SELECT 1 FROM coupons').fetchone():
        t = now()
        for name, code, ty, v, mn, mx, per in (('10% off', 'GOOD10', 'percent', 10, 0, 0, 0), ('\u20b9200 off', 'STYLE200', 'fixed', 20000, 199900, 0, 0),
                                              ('15% off, up to \u20b9500', 'FIRST15', 'percent', 15, 0, 50000, 1), ('\u20b950 off', 'GOLD50', 'fixed', 5000, 99900, 0, 0),
                                              ('Free shipping', 'FREESHIP', 'free_shipping', 0, 0, 0, 0)):
            c.execute('INSERT INTO coupons(name,code,discount_type,discount_value,minimum_order_amount,maximum_discount,per_customer_limit,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)', (name, code, ty, v, mn, mx, per, t, t))
    sp = os.path.join(HERE, 'seed.json')
    if seed and os.path.exists(sp) and not c.execute('SELECT 1 FROM products').fetchone():
        c.execute('BEGIN')
        with open(sp, encoding='utf-8') as f: seed_rows = json.load(f)
        for p in seed_rows:
            det = {k: p[k] for k in ('fabric', 'fit', 'care', 'sizes', 'cols', 'isNew', 'pop', 'disc') if k in p}
            c.execute('INSERT INTO products(id,sku,name,category,price,mrp,is_sample,details) VALUES(?,?,?,?,?,?,1,?)',
                      (p['id'], p['sku'], p['name'], p['cat'], p['price'], p['mrp'], json.dumps(det)))
            for k, v in p['stock'].items():
                col, sz = k.split('|')
                c.execute('INSERT INTO variants(product_id,color,size,stock) VALUES(?,?,?,?)', (p['id'], col, sz, v))
        c.execute('COMMIT')
    c.close()


def hash_pw(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 200_000).hex()


def create_admin(username, password):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,32}', username or ''):
        raise Err('Username: 3 to 32 letters, digits, dot, dash or underscore')
    if len(password or '') < 10:
        raise Err('Password must be at least 10 characters')
    salt = secrets.token_hex(16)
    c = db()
    c.execute('INSERT INTO admin_users(username,salt,pw_hash,created_at) VALUES(?,?,?,?)', (username, salt, hash_pw(password, salt), now()))
    c.close()


def setting(c, k):
    return int(c.execute('SELECT value FROM settings WHERE key=?', (k,)).fetchone()[0])


def norm_date(d, end):
    if not d:
        return None
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', d):
        raise Err('Dates must look like 2026-12-31')
    return d + ('T23:59:59+00:00' if end else 'T00:00:00+00:00')


def eval_coupon(c, code, subtotal, phone=None):
    r = c.execute('SELECT * FROM coupons WHERE code=? AND is_archived=0', ((code or '').strip().upper(),)).fetchone()
    if not r or not r['is_active']:
        raise Err('Invalid coupon')
    t = now()
    if r['starts_at'] and t < r['starts_at']:
        raise Err('This coupon is not active yet')
    if r['expires_at'] and t > r['expires_at']:
        raise Err('This coupon has expired')
    if subtotal < r['minimum_order_amount']:
        raise Err('Minimum order is \u20b9%d' % (r['minimum_order_amount'] // 100))
    if r['global_usage_limit'] and r['usage_count'] >= r['global_usage_limit']:
        raise Err('This coupon has been fully redeemed')
    if phone and r['per_customer_limit']:
        n = c.execute("SELECT COUNT(*) FROM coupon_redemptions x JOIN customers u ON u.id=x.customer_id WHERE x.coupon_id=? AND u.phone=? AND x.redemption_status='ACTIVE'",
                      (r['id'], phone)).fetchone()[0]
        if n >= r['per_customer_limit']:
            raise Err('You have already used this coupon')
    ty, v = r['discount_type'], r['discount_value']
    d = subtotal * v // 100 if ty == 'percent' else min(v, subtotal) if ty == 'fixed' else 0
    if ty == 'percent' and r['maximum_discount']:
        d = min(d, r['maximum_discount'])
    return r, min(d, subtotal), ty == 'free_shipping'


def load_items(c, items, reserve):
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        raise Err('Add 1 to 50 items')
    out, sub = [], 0
    for it in items:
        q = it.get('qty')
        if not isinstance(q, int) or isinstance(q, bool) or not 1 <= q <= 20:
            raise Err('Quantity must be 1 to 20')
        r = c.execute('SELECT v.id vid,v.stock,v.color vcolor,v.size vsize,p.* FROM variants v JOIN products p ON p.id=v.product_id WHERE p.id=? AND v.color=? AND v.size=? AND p.is_active=1',
                      (it.get('product_id'), it.get('color'), it.get('size'))).fetchone()
        if not r:
            raise Err('That product, colour or size is not available')
        if reserve:
            cur = c.execute('UPDATE variants SET stock=stock-? WHERE id=? AND stock>=?', (q, r['vid'], q))
            if cur.rowcount != 1:
                raise Err('Not enough stock for %s (%s, %s)' % (r['name'], it['color'], it['size']), 409)
        elif r['stock'] < q:
            raise Err('Not enough stock for %s (%s, %s)' % (r['name'], it['color'], it['size']), 409)
        sub += r['price'] * q
        out.append((r, q))
    return out, sub


def shipping(c, sub, free):
    return 0 if free or sub >= setting(c, 'free_shipping_threshold') else setting(c, 'shipping_fee')


def summary(c, oid):
    o = c.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
    return {k: o[k] for k in ('id', 'status', 'payment_status', 'subtotal', 'discount', 'shipping', 'total', 'coupon_code')}


def place_order(b):
    cu, ad = b.get('customer') or {}, b.get('address') or {}
    name, phone, email = (cu.get('name') or '').strip(), (cu.get('phone') or '').strip(), (cu.get('email') or '').strip()
    if not re.fullmatch(r"[A-Za-z .'-]{2,60}", name): raise Err('Enter a valid name')
    if not re.fullmatch(r'[6-9]\d{9}', phone): raise Err('Enter a valid 10-digit mobile number')
    if email and not re.fullmatch(r'\S+@\S+\.\S+', email): raise Err('Enter a valid email')
    if len((ad.get('line1') or '').strip()) < 5 or not ad.get('city') or not ad.get('state') or not re.fullmatch(r'[1-9]\d{5}', ad.get('pin') or ''):
        raise Err('Complete the delivery address')
    c = db()
    try:
        c.execute('BEGIN IMMEDIATE')
        key = b.get('idempotency_key')
        if key:
            o = c.execute('SELECT id FROM orders WHERE idem_key=?', (key,)).fetchone()
            if o:
                s = summary(c, o['id']); c.execute('COMMIT'); return s
        items, sub = load_items(c, b.get('items'), True)
        disc, free, coupon = 0, False, None
        if b.get('coupon'):
            coupon, disc, free = eval_coupon(c, b['coupon'], sub, phone)
        ship = shipping(c, sub, free)
        total = sub - disc + ship
        row = c.execute('SELECT id FROM customers WHERE phone=?', (phone,)).fetchone()
        if row:
            cid = row['id']; c.execute('UPDATE customers SET name=?, email=COALESCE(NULLIF(?,\'\'),email) WHERE id=?', (name, email, cid))
        else:
            cid = c.execute('INSERT INTO customers(phone,name,email,created_at) VALUES(?,?,?,?)', (phone, name, email or None, now())).lastrowid
        n = c.execute('SELECT COUNT(*) FROM orders').fetchone()[0] + 1
        oid = 'AVN-%d-%06d' % (datetime.now().year, n)
        c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (oid, cid, 'PAYMENT_PENDING', 'PENDING', sub, disc, ship, total,
                  coupon['code'] if coupon else None, json.dumps(ad), (b.get('payment_ref') or '').strip()[:40] or None, key, now()))
        c.execute('INSERT INTO order_history(order_id,status,note,at) VALUES(?,?,?,?)', (oid, 'PAYMENT_PENDING', 'Order placed. Payment not yet verified.', now()))
        for r, q in items:
            c.execute('INSERT INTO order_items(order_id,variant_id,product_id,sku,name,color,size,qty,unit_price) VALUES(?,?,?,?,?,?,?,?,?)',
                      (oid, r['vid'], r['id'], r['sku'], r['name'], r['vcolor'], r['vsize'], q, r['price']))
        if coupon:
            c.execute("INSERT INTO coupon_redemptions(coupon_id,customer_id,order_id,coupon_code_snapshot,coupon_name_snapshot,customer_name_snapshot,customer_phone_snapshot,customer_email_snapshot,original_order_amount,discount_amount,final_order_amount,redemption_status,redeemed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,'ACTIVE',?)",
                      (coupon['id'], cid, oid, coupon['code'], coupon['name'], name, phone, email or None, sub, disc, total, now()))
            c.execute('UPDATE coupons SET usage_count=usage_count+1 WHERE id=?', (coupon['id'],))
        c.execute('INSERT INTO notifications(kind,text,created_at) VALUES(?,?,?)', ('new_order', 'New order %s from %s. Payment awaiting your check.' % (oid, name), now()))
        s = summary(c, oid)
        c.execute('COMMIT')
        return s
    except BaseException:
        if c.in_transaction: c.execute('ROLLBACK')
        raise
    finally:
        c.close()


def release(c, oid):
    for it in c.execute('SELECT variant_id,qty FROM order_items WHERE order_id=?', (oid,)).fetchall():
        c.execute('UPDATE variants SET stock=stock+? WHERE id=?', (it['qty'], it['variant_id']))
    red = c.execute("SELECT id,coupon_id FROM coupon_redemptions WHERE order_id=? AND redemption_status='ACTIVE'", (oid,)).fetchone()
    if red:
        c.execute("UPDATE coupon_redemptions SET redemption_status='RELEASED' WHERE id=?", (red['id'],))
        c.execute('UPDATE coupons SET usage_count=MAX(usage_count-1,0) WHERE id=?', (red['coupon_id'],))


def set_status(c, oid, new, admin, note=''):
    c.execute('BEGIN IMMEDIATE')
    try:
        o = c.execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()
        if not o: raise Err('Order not found', 404)
        if new not in TRANS.get(o['status'], set()): raise Err('Cannot change %s to %s' % (o['status'], new))
        pay = {'PAID': 'VERIFIED', 'PAYMENT_REJECTED': 'REJECTED'}.get(new)
        c.execute('UPDATE orders SET status=?, payment_status=COALESCE(?,payment_status) WHERE id=?', (new, pay, oid))
        if new in ('CANCELLED', 'PAYMENT_REJECTED'): release(c, oid)
        c.execute('INSERT INTO order_history(order_id,status,note,at) VALUES(?,?,?,?)', (oid, new, note[:200], now()))
        c.execute('INSERT INTO audit_logs(admin_id,action,detail,at) VALUES(?,?,?,?)', (admin, 'order_status', '%s -> %s' % (oid, new), now()))
        c.execute('COMMIT')
    except BaseException:
        if c.in_transaction: c.execute('ROLLBACK')
        raise


def audit(c, admin, action, detail):
    c.execute('INSERT INTO audit_logs(admin_id,action,detail,at) VALUES(?,?,?,?)', (admin, action, str(detail)[:300], now()))


def coupon_row(r):
    d = dict(r)
    d['remaining_uses'] = (r['global_usage_limit'] - r['usage_count']) if r['global_usage_limit'] else None
    return d


def int_field(b, k, lo=0, default=0):
    v = b.get(k, default)
    if not isinstance(v, int) or isinstance(v, bool) or v < lo: raise Err('%s must be a whole number of at least %d' % (k, lo))
    return v


def client_ip(s):
    if os.environ.get('GV_TRUST_PROXY') == '1':
        xf = (s.headers.get('X-Forwarded-For') or '').split(',')[-1].strip()
        if xf: return xf
    return s.client_address[0]


def bootstrap_admin():
    user, pw = os.environ.get('GV_BOOTSTRAP_USER'), os.environ.get('GV_BOOTSTRAP_PASSWORD')
    c = db()
    try:
        if user and pw and not c.execute('SELECT 1 FROM admin_users').fetchone():
            create_admin(user, pw); return True
    finally:
        c.close()
    return False


def login(c, b, s):
    ip = client_ip(s)
    fails = [t for t in LOGIN_FAILS.get(ip, []) if time.time() - t < 900]
    if len(fails) >= 5: raise Err('Too many attempts. Try again in 15 minutes.', 429)
    u = c.execute('SELECT * FROM admin_users WHERE username=?', (b.get('username') or '',)).fetchone()
    ok = u and hmac.compare_digest(hash_pw(b.get('password') or '', u['salt']), u['pw_hash'])
    if not ok:
        LOGIN_FAILS[ip] = fails + [time.time()]
        raise Err('Wrong username or password', 401)
    LOGIN_FAILS.pop(ip, None)
    tok = secrets.token_urlsafe(32)
    c.execute('INSERT INTO sessions VALUES(?,?,?)', (hashlib.sha256(tok.encode()).hexdigest(), u['id'], time.time() + 8 * 3600))
    audit(c, u['id'], 'login', ip)
    ck = 'good-vibes_sess=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800' % tok + ('; Secure' if SECURE_COOKIE else '')
    return 200, {'ok': True}, {'Set-Cookie': ck}


def auth(c, s, m):
    ck = s.headers.get('Cookie') or ''
    mt = re.search(r'good-vibes_sess=([\w-]+)', ck)
    if not mt: raise Err('Sign in required', 401)
    r = c.execute('SELECT admin_id FROM sessions WHERE token_hash=? AND expires_at>?', (hashlib.sha256(mt.group(1).encode()).hexdigest(), time.time())).fetchone()
    if not r: raise Err('Session expired. Sign in again.', 401)
    if m != 'GET' and s.headers.get('X-Requested-With') != 'good-vibes': raise Err('Blocked request', 403)
    return r['admin_id']


SETTING_KEYS = ('store_name', 'phone', 'whatsapp', 'email', 'address', 'opening_hours', 'map_url', 'return_policy', 'announcement', 'shipping_fee', 'free_shipping_threshold')


def rzp_keys():
    return os.environ.get('RAZORPAY_KEY_ID'), os.environ.get('RAZORPAY_KEY_SECRET'), os.environ.get('RAZORPAY_WEBHOOK_SECRET')


def sig_ok(secret, msg, sig):
    return hmac.compare_digest(hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest(), (sig or '').strip())


def rzp_api(kid, sec, payload):
    import base64, urllib.request
    req = urllib.request.Request('https://api.razorpay.com/v1/orders', json.dumps(payload).encode(),
                                 {'Content-Type': 'application/json', 'Authorization': 'Basic ' + base64.b64encode(('%s:%s' % (kid, sec)).encode()).decode()})
    return json.loads(urllib.request.urlopen(req, timeout=15).read())


def mark_paid(c, pr, pay_id):
    o = c.execute('SELECT status,total FROM orders WHERE id=?', (pr['order_id'],)).fetchone()
    if o['total'] != pr['amount']: raise Err('Amount mismatch', 409)
    if o['status'] == 'PAYMENT_PENDING':
        try: set_status(c, pr['order_id'], 'PAID', None, 'Paid via Razorpay ' + str(pay_id))
        except Err:
            if c.execute('SELECT status FROM orders WHERE id=?', (pr['order_id'],)).fetchone()['status'] == 'PAYMENT_PENDING': raise
    c.execute("UPDATE payments SET status='CAPTURED', provider_payment_id=? WHERE id=?", (pay_id, pr['id']))


def check_dates(b):
    st, en = norm_date(b.get('starts_at'), False), norm_date(b.get('ends_at'), True)
    if not st or not en or en < st: raise Err('Set a start date and an end date that is not before it')
    return st, en


def check_banner(v):
    v = (v or '').strip()
    if v and not (v.startswith('/') or v.startswith('https://')) or len(v) > 500: raise Err('Banner image must be a /path or an https:// link')
    return v


def route(m, p, q, b, s):
    c = db()
    try:
        if m == 'GET' and p == '/api/products':
            vs = {}
            for v in c.execute('SELECT product_id,color,size,stock FROM variants').fetchall():
                vs.setdefault(v['product_id'], []).append({'color': v['color'], 'size': v['size'], 'stock': v['stock']})
            return 200, [{**{k: r[k] for k in ('id', 'sku', 'name', 'category', 'price', 'mrp')}, 'details': json.loads(r['details']), 'variants': vs.get(r['id'], [])}
                         for r in c.execute('SELECT * FROM products WHERE is_active=1').fetchall()], None
        if m == 'POST' and p == '/api/coupons/validate':
            _, sub = load_items(c, b.get('items'), False)
            r, d, free = eval_coupon(c, b.get('code'), sub, (b.get('phone') or '').strip() or None)
            ship = shipping(c, sub, free)
            return 200, {'code': r['code'], 'discount': d, 'shipping': ship, 'total': sub - d + ship}, None
        if m == 'POST' and p == '/api/orders':
            return 201, place_order(b), None
        if m == 'GET' and p == '/api/orders/track':
            o = c.execute('SELECT o.id FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=? AND u.phone=?', (q.get('id', '').upper(), q.get('phone', ''))).fetchone()
            if not o: raise Err('No order matches that number and mobile', 404)
            d = summary(c, o['id'])
            d['items'] = [dict(r) for r in c.execute('SELECT name,color,size,qty,unit_price FROM order_items WHERE order_id=?', (o['id'],))]
            d['history'] = [dict(r) for r in c.execute('SELECT status,at FROM order_history WHERE order_id=? ORDER BY id', (o['id'],))]
            return 200, d, None
        mt = re.fullmatch(r'/api/orders/([\w-]+)/proof', p)
        if m == 'POST' and mt:
            import base64
            o = c.execute('SELECT o.id FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=? AND u.phone=?', (mt.group(1), str(b.get('phone')))).fetchone()
            if not o: raise Err('Order not found', 404)
            try: raw = base64.b64decode(b.get('data') or '', validate=True)
            except Exception: raise Err('Invalid file')
            if not raw or len(raw) > 3_000_000: raise Err('Screenshot must be under 3 MB')
            ext = ('jpg', 'image/jpeg') if raw[:3] == b'\xff\xd8\xff' else ('png', 'image/png') if raw[:8] == b'\x89PNG\r\n\x1a\n' else ('webp', 'image/webp') if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP' else None
            if not ext: raise Err('Screenshot must be a JPG, PNG or WebP image')
            if c.execute('SELECT COUNT(*) FROM payment_proofs WHERE order_id=?', (o['id'],)).fetchone()[0] >= 3: raise Err('Too many uploads for this order', 429)
            d = os.path.join(os.path.dirname(DB_PATH), 'proofs'); os.makedirs(d, exist_ok=True)
            name = '%s-%s.%s' % (o['id'], secrets.token_hex(8), ext[0])
            with open(os.path.join(d, name), 'wb') as f: f.write(raw)
            c.execute('INSERT INTO payment_proofs(order_id,file,mime,size,created_at) VALUES(?,?,?,?,?)', (o['id'], name, ext[1], len(raw), now()))
            c.execute('INSERT INTO notifications(kind,text,created_at) VALUES(?,?,?)', ('payment_proof', 'Payment proof uploaded for %s. Check your UPI account before approving.' % o['id'], now()))
            return 201, {'stored': True}, None
        if m == 'GET' and p == '/api/settings':
            return 200, {r['key']: r['value'] for r in c.execute('SELECT * FROM settings')}, None
        if m == 'GET' and p == '/api/campaigns':
            t = now()
            return 200, [dict(r) for r in c.execute('SELECT * FROM campaigns WHERE is_active=1 AND starts_at<=? AND ends_at>=? ORDER BY id DESC', (t, t))], None
        if m == 'POST' and p == '/api/payments/razorpay/order':
            kid, sec, _ = rzp_keys()
            if not (kid and sec): raise Err('Online payment is not configured yet. Pay with the UPI QR instead.', 503)
            o = c.execute('SELECT o.id,o.total,o.status FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=? AND u.phone=?', (b.get('order_id'), b.get('phone'))).fetchone()
            if not o or o['status'] != 'PAYMENT_PENDING': raise Err('Order not found or not awaiting payment', 404)
            try: data = rzp_api(kid, sec, {'amount': o['total'], 'currency': 'INR', 'receipt': o['id']})
            except Exception: raise Err('Payment provider is unavailable. Try again shortly.', 502)
            c.execute("INSERT INTO payments(order_id,provider,provider_order_id,amount,status,created_at) VALUES(?,?,?,?,'CREATED',?)", (o['id'], 'razorpay', data['id'], o['total'], now()))
            return 200, {'key_id': kid, 'razorpay_order_id': data['id'], 'amount': o['total']}, None
        if m == 'POST' and p == '/api/payments/razorpay/verify':
            _, sec, _ = rzp_keys()
            if not sec: raise Err('Online payment is not configured yet.', 503)
            ro, rp = str(b.get('razorpay_order_id') or ''), str(b.get('razorpay_payment_id') or '')
            pr = c.execute('SELECT * FROM payments WHERE order_id=? AND provider_order_id=?', (b.get('order_id'), ro)).fetchone()
            if not pr or not sig_ok(sec, (ro + '|' + rp).encode(), b.get('razorpay_signature')): raise Err('Payment could not be verified', 400)
            mark_paid(c, pr, rp)
            return 200, summary(c, pr['order_id']), None
        if m == 'POST' and p == '/api/payments/razorpay/webhook':
            _, _, wsec = rzp_keys()
            if not wsec: raise Err('Webhook is not configured', 503)
            if not sig_ok(wsec, getattr(s, '_raw', b''), s.headers.get('X-Razorpay-Signature')): raise Err('Bad signature', 400)
            eid = s.headers.get('X-Razorpay-Event-Id') or ''
            if not eid: raise Err('Missing event id')
            if c.execute('SELECT 1 FROM payment_events WHERE event_id=?', (eid,)).fetchone(): return 200, {'duplicate': True}, None
            ent = ((b.get('payload') or {}).get('payment') or {}).get('entity') or {}
            pr = c.execute('SELECT * FROM payments WHERE provider_order_id=?', (ent.get('order_id'),)).fetchone()
            res = 'ignored'
            if pr and b.get('event') in ('payment.captured', 'order.paid'):
                if ent.get('amount') == pr['amount']: mark_paid(c, pr, ent.get('id')); res = 'paid'
                else: audit(c, None, 'webhook_amount_mismatch', pr['order_id']); res = 'amount mismatch'
            elif pr and b.get('event') == 'payment.failed':
                c.execute("UPDATE payments SET status='FAILED' WHERE id=?", (pr['id'],)); res = 'failed recorded'
            c.execute('INSERT OR IGNORE INTO payment_events VALUES(?,?,?)', (eid, str(b.get('event')), now()))
            return 200, {'result': res}, None
        if m == 'POST' and p == '/api/owner/login':
            return login(c, b, s)
        if not p.startswith('/api/owner/'): raise Err('Not found', 404)
        admin = auth(c, s, m)
        if p == '/api/owner/coupons' and m == 'GET':
            return 200, [coupon_row(r) for r in c.execute('SELECT * FROM coupons WHERE is_archived=0 ORDER BY id DESC')], None
        if p == '/api/owner/coupons' and m == 'POST':
            code, ty = (b.get('code') or '').strip().upper(), b.get('discount_type')
            if not re.fullmatch(r'[A-Z0-9]{3,20}', code): raise Err('Code: 3 to 20 letters or digits')
            if not (b.get('name') or '').strip(): raise Err('Enter a coupon name')
            if ty not in ('percent', 'fixed', 'free_shipping'): raise Err('Choose a discount type')
            v = int_field(b, 'discount_value', 1 if ty != 'free_shipping' else 0)
            if ty == 'percent' and v > 100: raise Err('Percentage must be 1 to 100')
            if c.execute('SELECT 1 FROM coupons WHERE code=?', (code,)).fetchone(): raise Err('That code already exists', 409)
            t = now()
            cur = c.execute('INSERT INTO coupons(name,code,discount_type,discount_value,minimum_order_amount,maximum_discount,global_usage_limit,per_customer_limit,starts_at,expires_at,is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            (b['name'].strip(), code, ty, v, int_field(b, 'minimum_order_amount'), int_field(b, 'maximum_discount'), int_field(b, 'global_usage_limit'),
                             int_field(b, 'per_customer_limit'), norm_date(b.get('starts_at'), False), norm_date(b.get('expires_at'), True), 0 if b.get('is_active') is False else 1, t, t))
            audit(c, admin, 'coupon_create', code)
            return 201, coupon_row(c.execute('SELECT * FROM coupons WHERE id=?', (cur.lastrowid,)).fetchone()), None
        mt = re.fullmatch(r'/api/owner/coupons/(\d+)', p)
        if mt and m in ('PATCH', 'DELETE'):
            cid = int(mt.group(1))
            if not c.execute('SELECT 1 FROM coupons WHERE id=?', (cid,)).fetchone(): raise Err('Coupon not found', 404)
            if m == 'DELETE':
                c.execute('UPDATE coupons SET is_archived=1,is_active=0,updated_at=? WHERE id=?', (now(), cid))
                audit(c, admin, 'coupon_archive', cid)
                return 200, {'archived': True, 'note': 'Redemption history is kept.'}, None
            sets, vals = [], []
            for k in ('discount_value', 'minimum_order_amount', 'maximum_discount', 'global_usage_limit', 'per_customer_limit'):
                if k in b: sets.append(k + '=?'); vals.append(int_field(b, k))
            if 'name' in b and b['name'].strip(): sets.append('name=?'); vals.append(b['name'].strip())
            if 'is_active' in b: sets.append('is_active=?'); vals.append(1 if b['is_active'] else 0)
            if 'starts_at' in b: sets.append('starts_at=?'); vals.append(norm_date(b['starts_at'], False))
            if 'expires_at' in b: sets.append('expires_at=?'); vals.append(norm_date(b['expires_at'], True))
            if sets:
                c.execute('UPDATE coupons SET %s,updated_at=? WHERE id=?' % ','.join(sets), vals + [now(), cid])
                audit(c, admin, 'coupon_update', cid)
            return 200, coupon_row(c.execute('SELECT * FROM coupons WHERE id=?', (cid,)).fetchone()), None
        if p == '/api/owner/redemptions' and m == 'GET':
            w, a = ['1=1'], []
            if q.get('q'):
                w.append('(customer_name_snapshot LIKE ? OR customer_phone_snapshot LIKE ? OR coupon_code_snapshot LIKE ? OR order_id LIKE ?)'); a += ['%' + q['q'] + '%'] * 4
            if q.get('coupon'): w.append('coupon_code_snapshot=?'); a.append(q['coupon'].upper())
            if q.get('status'): w.append('redemption_status=?'); a.append(q['status'].upper())
            if q.get('from'): w.append('redeemed_at>=?'); a.append(norm_date(q['from'], False))
            if q.get('to'): w.append('redeemed_at<=?'); a.append(norm_date(q['to'], True))
            return 200, [dict(r) for r in c.execute('SELECT * FROM coupon_redemptions WHERE ' + ' AND '.join(w) + ' ORDER BY id DESC LIMIT 500', a)], None
        if p == '/api/owner/orders' and m == 'GET':
            a = ['%' + q.get('q', '') + '%'] * 3
            return 200, [dict(r) for r in c.execute('SELECT o.id,o.status,o.payment_status,o.total,o.coupon_code,o.created_at,u.name,u.phone FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id LIKE ? OR u.name LIKE ? OR u.phone LIKE ? ORDER BY o.created_at DESC LIMIT 200', a)], None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)/proof', p)
        if mt and m == 'GET':
            import base64
            out = []
            for r in c.execute('SELECT * FROM payment_proofs WHERE order_id=? ORDER BY id', (mt.group(1),)):
                with open(os.path.join(os.path.dirname(DB_PATH), 'proofs', os.path.basename(r['file'])), 'rb') as f:
                    out.append({'mime': r['mime'], 'at': r['created_at'], 'data': base64.b64encode(f.read()).decode()})
            return 200, out, None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)', p)
        if mt and m == 'GET':
            o = c.execute('SELECT o.*,u.name,u.phone,u.email FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=?', (mt.group(1),)).fetchone()
            if not o: raise Err('Order not found', 404)
            d = dict(o); d['address'] = json.loads(o['address'])
            d['items'] = [dict(r) for r in c.execute('SELECT * FROM order_items WHERE order_id=?', (o['id'],))]
            d['history'] = [dict(r) for r in c.execute('SELECT status,note,at FROM order_history WHERE order_id=? ORDER BY id', (o['id'],))]
            rd = c.execute('SELECT * FROM coupon_redemptions WHERE order_id=?', (o['id'],)).fetchone()
            d['redemption'] = dict(rd) if rd else None
            return 200, d, None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)/status', p)
        if mt and m == 'POST':
            set_status(c, mt.group(1), b.get('status'), admin, b.get('note') or '')
            return 200, summary(c, mt.group(1)), None
        mt = re.fullmatch(r'/api/owner/customers/(\d{10})', p)
        if mt and m == 'GET':
            u = c.execute('SELECT * FROM customers WHERE phone=?', (mt.group(1),)).fetchone()
            if not u: raise Err('Customer not found', 404)
            os_ = [dict(r) for r in c.execute('SELECT id,status,total,coupon_code,created_at FROM orders WHERE customer_id=? ORDER BY created_at DESC', (u['id'],))]
            reds = [dict(r) for r in c.execute("SELECT coupon_code_snapshot,order_id,discount_amount,redemption_status FROM coupon_redemptions WHERE customer_id=?", (u['id'],))]
            return 200, {'customer': dict(u), 'orders': os_, 'total_order_value': sum(o['total'] for o in os_ if o['status'] not in ('CANCELLED', 'PAYMENT_REJECTED')),
                         'coupons_used': reds, 'total_discounts': sum(r['discount_amount'] for r in reds if r['redemption_status'] == 'ACTIVE')}, None
        if p == '/api/owner/settings' and m == 'PATCH':
            for k, v in b.items():
                if k not in SETTING_KEYS: raise Err('Unknown setting ' + str(k))
                v = str(v).strip()
                if k in ('shipping_fee', 'free_shipping_threshold') and not re.fullmatch(r'\d{1,9}', v): raise Err(k + ' must be a whole number of paise')
                if k == 'whatsapp' and v and not re.fullmatch(r'\d{10,15}', v): raise Err('WhatsApp: digits with country code, no spaces or +')
                if len(v) > 2000: raise Err(k + ' is too long')
                c.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v))
            audit(c, admin, 'settings_update', ','.join(b))
            return 200, {r['key']: r['value'] for r in c.execute('SELECT * FROM settings')}, None
        if p == '/api/owner/campaigns' and m == 'GET':
            return 200, [dict(r) for r in c.execute('SELECT * FROM campaigns ORDER BY id DESC')], None
        if p == '/api/owner/campaigns' and m == 'POST':
            if not (b.get('title') or '').strip(): raise Err('Enter a campaign title')
            st, en = check_dates(b)
            cur = c.execute('INSERT INTO campaigns(title,description,banner_image,discount_text,position,starts_at,ends_at,is_active,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                            (b['title'].strip(), (b.get('description') or '')[:500], check_banner(b.get('banner_image')), (b.get('discount_text') or '')[:100], b.get('position') or 'home_top', st, en, 0 if b.get('is_active') is False else 1, now()))
            audit(c, admin, 'campaign_create', b['title'])
            return 201, dict(c.execute('SELECT * FROM campaigns WHERE id=?', (cur.lastrowid,)).fetchone()), None
        mt = re.fullmatch(r'/api/owner/campaigns/(\d+)', p)
        if mt and m in ('PATCH', 'DELETE'):
            cid = int(mt.group(1))
            if not c.execute('SELECT 1 FROM campaigns WHERE id=?', (cid,)).fetchone(): raise Err('Campaign not found', 404)
            if m == 'DELETE':
                c.execute('DELETE FROM campaigns WHERE id=?', (cid,)); audit(c, admin, 'campaign_delete', cid); return 200, {'deleted': True}, None
            if 'is_active' in b: c.execute('UPDATE campaigns SET is_active=? WHERE id=?', (1 if b['is_active'] else 0, cid))
            if 'title' in b and b['title'].strip(): c.execute('UPDATE campaigns SET title=? WHERE id=?', (b['title'].strip(), cid))
            if 'banner_image' in b: c.execute('UPDATE campaigns SET banner_image=? WHERE id=?', (check_banner(b['banner_image']), cid))
            if 'starts_at' in b or 'ends_at' in b:
                st, en = check_dates({**dict(c.execute('SELECT substr(starts_at,1,10) starts_at, substr(ends_at,1,10) ends_at FROM campaigns WHERE id=?', (cid,)).fetchone()), **b})
                c.execute('UPDATE campaigns SET starts_at=?,ends_at=? WHERE id=?', (st, en, cid))
            audit(c, admin, 'campaign_update', cid)
            return 200, dict(c.execute('SELECT * FROM campaigns WHERE id=?', (cid,)).fetchone()), None
        if p == '/api/owner/notifications' and m == 'GET':
            return 200, [dict(r) for r in c.execute('SELECT * FROM notifications ORDER BY id DESC LIMIT 100')], None
        raise Err('Not found', 404)
    finally:
        c.close()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, obj, hdr=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in {'Content-Type': 'application/json', 'Content-Length': str(len(b)), 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store', **({'Strict-Transport-Security': 'max-age=31536000; includeSubDomains'} if SECURE_COOKIE else {}), **(hdr or {})}.items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)

    def static(self, p):
        f = STATIC.get(p)
        try:
            with open(os.path.join(WEB, f[0]), 'rb') as fh: data = fh.read()
        except (TypeError, OSError):
            return self.reply(404, {'error': 'Not found'})
        self.send_response(200)
        for k, v in {'Content-Type': f[1], 'Content-Length': str(len(data)), 'Content-Security-Policy': CSP, 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin', 'Cache-Control': 'no-cache', **({'Strict-Transport-Security': 'max-age=31536000; includeSubDomains'} if SECURE_COOKIE else {})}.items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(data)

    def go(self, m):
        u = urlparse(self.path)
        if m == 'GET' and u.path == '/healthz': return self.reply(200, {'ok': True})
        if m == 'GET' and not u.path.startswith('/api/'): return self.static(u.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}; body = {}
        n = int(self.headers.get('Content-Length') or 0)
        if n > 6_000_000: return self.reply(413, {'error': 'Request too large'})
        if n:
            self._raw = self.rfile.read(n)
            try: body = json.loads(self._raw)
            except ValueError: return self.reply(400, {'error': 'Invalid JSON'})
            if not isinstance(body, dict): return self.reply(400, {'error': 'Invalid JSON'})
        try: code, obj, h = route(m, u.path, q, body, self)
        except Err as e: code, obj, h = e.code, {'error': e.msg}, None
        except Exception as e:
            sys.stderr.write('server error: %r\n' % e); code, obj, h = 500, {'error': 'Server error'}, None
        self.reply(code, obj, h)

    def do_GET(self): self.go('GET')
    def do_POST(self): self.go('POST')
    def do_PATCH(self): self.go('PATCH')
    def do_DELETE(self): self.go('DELETE')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'create-owner':
        init(); pw = getpass.getpass('Choose owner password (10+ characters): ')
        try: create_admin(sys.argv[2], pw); print('Owner created.')
        except Err as e: sys.exit(e.msg)
        except sqlite3.IntegrityError: sys.exit('That username already exists.')
    else:
        init(); port = int(os.environ.get('PORT') or os.environ.get('GV_PORT', 8000)); host = os.environ.get('GV_HOST', '127.0.0.1')
        if bootstrap_admin(): print('Owner account created from GV_BOOTSTRAP_*. Remove those variables now.')
        print('GOOD VIBES on http://%s:%d (database: %s)' % (host, port, DB_PATH))
        ThreadingHTTPServer((host, port), H).serve_forever()
