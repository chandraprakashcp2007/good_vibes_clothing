#!/usr/bin/env python3
"""GOOD VIBES backend. SQLite + Python standard library only.
Run:            python3 server.py
Create owner:   python3 server.py create-owner <username>
All money is stored as integer paise."""
import json, os, re, sqlite3, hashlib, hmac, secrets, sys, time, getpass
from decimal import Decimal
from db_adapter import apply_postgres_migrations, database_dsn, open_database
import storage_adapter
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')
HTML, JS, CSS = 'text/html; charset=utf-8', 'application/javascript; charset=utf-8', 'text/css; charset=utf-8'
STATIC = {'/': ('index.html', HTML), '/index.html': ('index.html', HTML), '/api-layer.js': ('api-layer.js', JS), '/logo.jpg': ('logo.jpg', 'image/jpeg'),
          '/favicon.png': ('favicon.png', 'image/png'),
          '/good-vibes-original.jpg': ('good-vibes-original.jpg', 'image/jpeg'),
          '/track': ('tracking.html', HTML), '/tracking.js': ('tracking.js', JS), '/tracking.css': ('tracking.css', CSS),
          '/my-orders': ('my-orders.html', HTML), '/my-orders.js': ('my-orders.js', JS), '/my-orders.css': ('my-orders.css', CSS),
          '/owner-login': ('owner-login.html', HTML), '/owner-login.html': ('owner-login.html', HTML), '/owner-login.js': ('owner-login.js', JS)}
OWNER_STATIC = {'/owner/dashboard': ('owner/dashboard.html', HTML), '/owner/dashboard.js': ('owner/dashboard.js', JS), '/owner/dashboard.css': ('owner/dashboard.css', CSS)}
OWNER_PAGES = {'/owner-login', '/owner-login.html', '/owner-login.js', '/owner/dashboard', '/owner/dashboard.js', '/owner/dashboard.css'}
OWNER_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
TRACK_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
IST = timezone(timedelta(hours=5, minutes=30))
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
DB_PATH = os.environ.get('GV_DB', os.path.join(HERE, 'data', 'good-vibes.db'))
STORAGE_DIR = os.environ.get('GV_STORAGE_DIR', os.path.dirname(DB_PATH) or HERE)
UPLOAD_DIR = lambda: os.path.join(STORAGE_DIR, 'uploads', 'products')
SECURE_COOKIE = os.environ.get('GV_SECURE') == '1'
LOGIN_FAILS = {}
HITS = {}
DUMMY_SALT = secrets.token_hex(16)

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
CREATE TABLE IF NOT EXISTS order_tracking_history(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), status TEXT NOT NULL, event TEXT NOT NULL, note TEXT, at TEXT NOT NULL, admin_id INTEGER);
CREATE TABLE IF NOT EXISTS customer_order_notifications(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), kind TEXT NOT NULL, text TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_customer_order_notifications ON customer_order_notifications(order_id,id);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY, admin_id INTEGER, action TEXT NOT NULL, detail TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), provider TEXT NOT NULL, provider_order_id TEXT UNIQUE, provider_payment_id TEXT, amount INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payment_events(event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, received_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT, banner_image TEXT, discount_text TEXT, position TEXT NOT NULL DEFAULT 'home_top', starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payment_proofs(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), file TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent_id INTEGER REFERENCES categories(id));
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id), order_id TEXT, customer_name TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), body TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN('PENDING','APPROVED','REJECTED')), owner_note TEXT, created_at TEXT NOT NULL, UNIQUE(order_id, product_id));
CREATE TABLE IF NOT EXISTS return_requests(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), kind TEXT NOT NULL DEFAULT 'RETURN', items TEXT NOT NULL DEFAULT '[]', reason TEXT NOT NULL,
 status TEXT NOT NULL, refund_amount INTEGER NOT NULL DEFAULT 0, refund_method TEXT, refund_ref TEXT, restocked INTEGER NOT NULL DEFAULT 0, owner_note TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT, email TEXT, subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'NEW', owner_reply TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT, kind TEXT NOT NULL CHECK(kind IN('PRODUCT','COMBO')),
 discount_type TEXT NOT NULL CHECK(discount_type IN('percent','fixed','bundle_price','cheapest_free')), discount_value INTEGER NOT NULL CHECK(discount_value>=0), scope TEXT NOT NULL DEFAULT '{}', rules TEXT NOT NULL DEFAULT '[]',
 starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, is_paused INTEGER NOT NULL DEFAULT 0, ended_at TEXT, is_archived INTEGER NOT NULL DEFAULT 0, max_uses INTEGER NOT NULL DEFAULT 0, used_count INTEGER NOT NULL DEFAULT 0,
 allow_coupon INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_offers(id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), offer_id INTEGER NOT NULL REFERENCES offers(id), offer_name TEXT NOT NULL, kind TEXT NOT NULL, times INTEGER NOT NULL, discount INTEGER NOT NULL, UNIQUE(order_id, offer_id));
CREATE INDEX IF NOT EXISTS ix_red_coupon ON coupon_redemptions(coupon_id, customer_id);
CREATE INDEX IF NOT EXISTS ix_orders_cust ON orders(customer_id);
CREATE INDEX IF NOT EXISTS ix_variants_prod ON variants(product_id);
'''

TRANS = {'PAYMENT_PENDING': {'PAID', 'PAYMENT_REJECTED', 'CANCELLED'}, 'PAID': {'CONFIRMED', 'CANCELLED'},
         'CONFIRMED': {'PROCESSING', 'CANCELLED'}, 'PROCESSING': {'PACKED', 'CANCELLED'}, 'PACKED': {'SHIPPED', 'CANCELLED'},
         'SHIPPED': {'OUT_FOR_DELIVERY', 'DELIVERED'}, 'OUT_FOR_DELIVERY': {'DELIVERED'}}
FULFILLMENT_TRANSITIONS = {
    'ORDER_PLACED': {'ACCEPTED', 'REJECTED', 'CANCELLED'},
    'ACCEPTED': {'PROCESSING', 'REJECTED', 'CANCELLED'},
    'PROCESSING': {'PACKED', 'REJECTED', 'CANCELLED'},
    'PACKED': {'SHIPPED', 'CANCELLED'},
    'SHIPPED': {'OUT_FOR_DELIVERY', 'DELIVERED'},
    'OUT_FOR_DELIVERY': {'DELIVERED'},
    'DELIVERED': set(), 'REJECTED': set(), 'CANCELLED': set()
}
FULFILLMENT_LABELS = {
    'ORDER_PLACED': 'Order placed', 'ACCEPTED': 'Accepted by GOOD VIBES',
    'PROCESSING': 'Preparing your order', 'PACKED': 'Packed',
    'SHIPPED': 'Shipped', 'OUT_FOR_DELIVERY': 'Out for delivery',
    'DELIVERED': 'Delivered', 'REJECTED': 'Order rejected', 'CANCELLED': 'Order cancelled'
}
FULFILLMENT_ACTION_ORDER = ('ACCEPTED', 'PROCESSING', 'PACKED', 'SHIPPED',
                            'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED', 'REJECTED')


class Err(Exception):
    def __init__(self, msg, code=400, extra=None):
        self.msg, self.code, self.extra = msg, code, extra or {}


class ServerlessInitializationError(RuntimeError):
    def __init__(self, stage):
        super().__init__('Serverless initialization failed')
        self.stage = stage


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def db():
    return open_database(DB_PATH)


def col_names(c, t):
    if getattr(c, 'kind', 'sqlite') == 'postgresql':
        return {r['column_name'] for r in c.execute(
            'SELECT column_name FROM information_schema.columns '
            'WHERE table_schema=current_schema() AND table_name=?', (t,)
        ).fetchall()}
    return {r['name'] for r in c.execute('PRAGMA table_info(%s)' % t).fetchall()}


def migrate(c):
    if getattr(c, 'kind', 'sqlite') == 'postgresql':
        apply_postgres_migrations(c, os.path.join(HERE, 'migrations'))
        return
    """Additive, idempotent migrations. Existing rows are never removed or rewritten."""
    ac = col_names(c, 'admin_users')
    if 'username_norm' not in ac: c.execute('ALTER TABLE admin_users ADD COLUMN username_norm TEXT')
    if 'must_change' not in ac: c.execute('ALTER TABLE admin_users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0')
    if 'pw_changed_at' not in ac: c.execute('ALTER TABLE admin_users ADD COLUMN pw_changed_at TEXT')
    for r in c.execute('SELECT id,username FROM admin_users WHERE username_norm IS NULL').fetchall():
        c.execute('UPDATE admin_users SET username_norm=? WHERE id=?', (norm_user(r['username']), r['id']))
    try: c.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_admin_norm ON admin_users(username_norm)')
    except sqlite3.IntegrityError: sys.stderr.write('warning: two owner accounts differ only by case; unique index skipped\n')
    if 'admin_id' not in col_names(c, 'order_history'): c.execute('ALTER TABLE order_history ADD COLUMN admin_id INTEGER')
    oc = col_names(c, 'orders')
    if 'payment_verified_by' not in oc: c.execute('ALTER TABLE orders ADD COLUMN payment_verified_by TEXT')
    if 'payment_verified_at' not in oc: c.execute('ALTER TABLE orders ADD COLUMN payment_verified_at TEXT')
    if 'offer_discount' not in oc: c.execute('ALTER TABLE orders ADD COLUMN offer_discount INTEGER NOT NULL DEFAULT 0')
    if 'tracking_token' not in oc: c.execute('ALTER TABLE orders ADD COLUMN tracking_token TEXT')
    if 'fulfillment_status' not in oc: c.execute("ALTER TABLE orders ADD COLUMN fulfillment_status TEXT NOT NULL DEFAULT 'ORDER_PLACED'")
    if 'expected_delivery_date' not in oc: c.execute('ALTER TABLE orders ADD COLUMN expected_delivery_date TEXT')
    if 'delivery_note' not in oc: c.execute('ALTER TABLE orders ADD COLUMN delivery_note TEXT')
    if 'courier_tracking_number' not in oc: c.execute('ALTER TABLE orders ADD COLUMN courier_tracking_number TEXT')
    if 'fulfillment_updated_at' not in oc: c.execute('ALTER TABLE orders ADD COLUMN fulfillment_updated_at TEXT')
    for r in c.execute('SELECT id,status,tracking_token,fulfillment_updated_at FROM orders').fetchall():
        legacy_status = r['status']
        state = {'CONFIRMED': 'ACCEPTED', 'PROCESSING': 'PROCESSING', 'PACKED': 'PACKED',
                 'SHIPPED': 'SHIPPED', 'OUT_FOR_DELIVERY': 'OUT_FOR_DELIVERY',
                 'DELIVERED': 'DELIVERED', 'CANCELLED': 'CANCELLED',
                 'PAYMENT_REJECTED': 'REJECTED'}.get(legacy_status, 'ORDER_PLACED')
        token = r['tracking_token'] or secrets.token_urlsafe(32)
        updated = r['fulfillment_updated_at'] or now()
        c.execute('UPDATE orders SET tracking_token=?,fulfillment_status=?,fulfillment_updated_at=? WHERE id=?',
                  (token, state, updated, r['id']))
        if not c.execute("SELECT 1 FROM order_tracking_history WHERE order_id=? AND event='status' LIMIT 1", (r['id'],)).fetchone():
            c.execute('INSERT INTO order_tracking_history(order_id,status,event,note,at) VALUES(?,?,?,?,?)',
                      (r['id'], state, 'status', 'Order placed.' if state == 'ORDER_PLACED' else 'Status migrated from existing order.', r['fulfillment_updated_at'] or now()))
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_orders_tracking_token ON orders(tracking_token)')
    if 'ref' not in col_names(c, 'notifications'): c.execute('ALTER TABLE notifications ADD COLUMN ref TEXT')
    if 'is_deleted' not in col_names(c, 'products'): c.execute('ALTER TABLE products ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0')
    if 'is_removed' not in col_names(c, 'variants'): c.execute('ALTER TABLE variants ADD COLUMN is_removed INTEGER NOT NULL DEFAULT 0')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS uq_categories_name_parent_ci ON categories(lower(name), COALESCE(parent_id, 0))')
    if not c.execute('SELECT 1 FROM categories').fetchone():
        seen = set()
        for r in c.execute('SELECT category,details FROM products ORDER BY id').fetchall():
            if r['category'] not in seen:
                seen.add(r['category']); c.execute('INSERT INTO categories(name,parent_id) VALUES(?,NULL)', (r['category'],))
        for r in c.execute('SELECT category,details FROM products ORDER BY id').fetchall():
            sub = (json.loads(r['details'] or '{}').get('subcategory') or '').strip()
            par = c.execute('SELECT id FROM categories WHERE name=? AND parent_id IS NULL', (r['category'],)).fetchone()
            if sub and par and not c.execute('SELECT 1 FROM categories WHERE name=? AND parent_id=?', (sub, par['id'])).fetchone():
                c.execute('INSERT INTO categories(name,parent_id) VALUES(?,?)', (sub, par['id']))


def init(seed=True, apply_migrations=True, seed_defaults=True):
    if not database_dsn():
        os.makedirs(os.path.dirname(DB_PATH) or '.', exist_ok=True)
    c = db()
    if apply_migrations:
        if getattr(c, 'kind', 'sqlite') == 'postgresql':
            migrate(c)
        else:
            c.executescript(SCHEMA)
            migrate(c)
    if seed_defaults:
        c.executemany(
            'INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO NOTHING',
            (('shipping_fee', '9900'), ('free_shipping_threshold', '149900'), ('low_stock_threshold', '5')),
        )
        if not c.execute('SELECT 1 FROM coupons').fetchone():
            t = now()
            for name, code, ty, v, mn, mx, per in (('10% off', 'GOOD10', 'percent', 10, 0, 0, 0), ('\u20b9200 off', 'STYLE200', 'fixed', 20000, 199900, 0, 0),
                                                  ('15% off, up to \u20b9500', 'FIRST15', 'percent', 15, 0, 50000, 1), ('\u20b950 off', 'GOLD50', 'fixed', 5000, 99900, 0, 0),
                                                  ('Free shipping', 'FREESHIP', 'free_shipping', 0, 0, 0, 0)):
                c.execute('INSERT INTO coupons(name,code,discount_type,discount_value,minimum_order_amount,maximum_discount,per_customer_limit,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(code) DO NOTHING', (name, code, ty, v, mn, mx, per, t, t))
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
    if apply_migrations:
        migrate(c)
    c.close()


def initialize_serverless():
    vercel_env = os.environ.get('VERCEL_ENV')
    if vercel_env in ('preview', 'production'):
        stage = 'configuration'
        try:
            if os.environ.get('GV_SECURE') != '1':
                raise RuntimeError('GV_SECURE=1 is required on hosted deployments')
            if not database_dsn():
                raise RuntimeError('GV_DATABASE_URL is required on hosted deployments')
            if not storage_adapter.is_configured():
                raise RuntimeError('Supabase Storage credentials are required on hosted deployments')
            stage = 'storage_preflight'
            storage_adapter.ensure_bucket('product-images', public=True)
            storage_adapter.ensure_bucket('payment-proofs', public=False)
            stage = 'database_connect'
            c = db()
            stage = 'database_preflight'
            try:
                for table in ('settings', 'products', 'admin_users'):
                    c.execute('SELECT 1 FROM %s LIMIT 0' % table)
            finally:
                c.close()
            stage = 'owner_bootstrap'
            bootstrap_admin(strict=True, announce=False)
        except ServerlessInitializationError:
            raise
        except Exception as exc:
            raise ServerlessInitializationError(stage) from exc
        return
    try:
        init(seed=False)
    except Exception as exc:
        raise ServerlessInitializationError('local_initialization') from exc


def sweep_uploads():
    """Remove product images that were uploaded but never saved to a product (older than a day)."""
    d = UPLOAD_DIR()
    if not os.path.isdir(d): return
    c = db()
    try:
        for name in os.listdir(d):
            fp = os.path.join(d, name)
            if time.time() - os.path.getmtime(fp) > 86400 and not c.execute("SELECT 1 FROM products WHERE details LIKE ? ESCAPE '!'", ('%' + name.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%',)).fetchone():
                try: os.remove(fp)
                except OSError: pass
    finally:
        c.close()


def hash_pw(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 200_000).hex()


def norm_user(u):
    """Login IDs compare case-insensitively with whitespace collapsed, so 'avan  mens wear' == 'GOOD VIBES'."""
    return ' '.join(str(u or '').split()).casefold()


USER_RE = re.compile(r"[\w .'-]{3,40}")


def create_admin(username, password, must_change=False):
    username = ' '.join(str(username or '').split())
    if not USER_RE.fullmatch(username):
        raise Err('Login ID: 3 to 40 letters, digits, spaces, dot, dash, apostrophe or underscore')
    if len(password or '') < 10:
        raise Err('Password must be at least 10 characters')
    salt = secrets.token_hex(16)
    c = db()
    try:
        if c.execute('SELECT 1 FROM admin_users WHERE username_norm=?', (norm_user(username),)).fetchone():
            raise Err('That login ID already exists', 409)
        c.execute('INSERT INTO admin_users(username,username_norm,salt,pw_hash,created_at,must_change) VALUES(?,?,?,?,?,?)',
                  (username, norm_user(username), salt, hash_pw(password, salt), now(), 1 if must_change else 0))
    finally:
        c.close()


def check_new_password(pw, username, current):
    if not isinstance(pw, str) or len(pw) < 12: raise Err('The new password must be at least 12 characters')
    if len(pw) > 128: raise Err('The new password is too long (128 characters at most)')
    if pw == current: raise Err('Choose a password that is different from the current one')
    flat = re.sub(r'[\W_]+', '', pw.casefold())
    for bad in (re.sub(r'[\W_]+', '', norm_user(username)), 'goodvibes', 'good vibes', 'good-vibes'):
        if bad and bad in flat: raise Err('Do not include your login ID or the brand name in the password')
    if sum(bool(re.search(p, pw)) for p in (r'[a-z]', r'[A-Z]', r'\d', r'[^A-Za-z0-9]')) < 2:
        raise Err('Mix at least two kinds of characters: lowercase, capitals, digits or symbols')


def setting(c, k):
    return int(c.execute('SELECT value FROM settings WHERE key=?', (k,)).fetchone()[0])


def norm_date(d, end):
    if not d:
        return None
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', d):
        raise Err('Dates must look like 2026-12-31')
    return d + ('T23:59:59+00:00' if end else 'T00:00:00+00:00')


def eval_coupon(c, code, subtotal, phone=None, lock=False):
    lock_sql = ' FOR UPDATE' if lock and getattr(c, 'kind', 'sqlite') == 'postgresql' else ''
    r = c.execute('SELECT * FROM coupons WHERE code=? AND is_archived=0' + lock_sql, ((code or '').strip().upper(),)).fetchone()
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
        r = c.execute('SELECT v.id vid,v.stock,v.color vcolor,v.size vsize,p.* FROM variants v JOIN products p ON p.id=v.product_id WHERE p.id=? AND v.color=? AND v.size=? AND p.is_active=1 AND p.is_deleted=0 AND v.is_removed=0',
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


def remaining_delivery_days(value, today=None):
    if not value:
        return None
    try:
        due = datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None
    return (due - (today or datetime.now(IST).date())).days


def customer_order_notice(c, oid, kind, text):
    c.execute('INSERT INTO customer_order_notifications(order_id,kind,text,created_at) VALUES(?,?,?,?)',
              (oid, kind, text[:300], now()))


def fulfillment_summary(c, oid):
    row = c.execute('SELECT fulfillment_status,fulfillment_updated_at,expected_delivery_date,delivery_note,courier_tracking_number FROM orders WHERE id=?', (oid,)).fetchone()
    return {
        'fulfillment_status': row['fulfillment_status'],
        'fulfillment_updated_at': row['fulfillment_updated_at'],
        'expected_delivery_date': row['expected_delivery_date'],
        'remaining_days': remaining_delivery_days(row['expected_delivery_date']),
        'delivery_note': row['delivery_note'],
        'courier_tracking_number': row['courier_tracking_number']
    }


def customer_tracking_data(c, token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise Err('This tracking link is invalid or has expired.', 404)
    o = c.execute('SELECT id,status,payment_status,total,created_at,fulfillment_status,fulfillment_updated_at,expected_delivery_date,delivery_note,courier_tracking_number FROM orders WHERE tracking_token=?', (token,)).fetchone()
    if not o: raise Err('This tracking link is invalid or has expired.', 404)
    items = []
    for r in c.execute('SELECT i.id,i.product_id,i.name,i.color,i.size,i.qty,i.unit_price,p.details FROM order_items i LEFT JOIN products p ON p.id=i.product_id WHERE i.order_id=? ORDER BY i.id', (o['id'],)):
        try: images = json.loads(r['details'] or '{}').get('images', [])
        except (ValueError, TypeError): images = []
        image = next((v for v in images if isinstance(v, str) and IMG_RE.fullmatch(v)), None) if isinstance(images, list) else None
        items.append({'item_id': r['id'], 'product_id': r['product_id'], 'name': r['name'], 'color': r['color'], 'size': r['size'], 'qty': r['qty'], 'image': image})
    notices = [dict(r) for r in c.execute('SELECT id,kind,text,is_read,created_at FROM customer_order_notifications WHERE order_id=? ORDER BY id DESC LIMIT 100', (o['id'],))]
    return {
        'id': o['id'], 'order_date': o['created_at'], 'total': o['total'], 'fulfillment_status': o['fulfillment_status'],
        'payment_status': o['payment_status'], 'fulfillment_updated_at': o['fulfillment_updated_at'],
        'expected_delivery_date': o['expected_delivery_date'],
        'remaining_days': remaining_delivery_days(o['expected_delivery_date']),
        'delivery_note': o['delivery_note'], 'courier_tracking_number': o['courier_tracking_number'],
        'items': items,
        'history': [dict(r) for r in c.execute("SELECT status,at FROM order_tracking_history WHERE order_id=? AND event='status' ORDER BY id", (o['id'],))],
        'notifications': notices, 'unread_count': sum(not n['is_read'] for n in notices),
        'server_time': now()
    }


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
            if getattr(c, 'kind', 'sqlite') == 'postgresql':
                c.execute('SELECT pg_advisory_xact_lock(hashtextextended(?, 0))', (str(key),))
            o = c.execute('SELECT id,tracking_token FROM orders WHERE idem_key=?', (key,)).fetchone()
            if o:
                s = summary(c, o['id'])
                s['tracking_url'] = '/track?token=' + o['tracking_token']
                c.execute('COMMIT'); return s
        items, sub = load_items(c, b.get('items'), True)
        qd, op, coupon, disc = quote(c, items, sub, b.get('coupon') or None, phone, strict=True)
        ship, total, odisc = qd['shipping'], qd['total'], op['discount']
        exp = b.get('expected_total')
        if exp is not None and (not isinstance(exp, int) or isinstance(exp, bool) or exp != total):
            raise Err('Prices or offers changed since you opened your bag. Please review the new total of Rs %.2f.' % (total / 100), 409, {'total': total})
        row = c.execute('SELECT id FROM customers WHERE phone=?', (phone,)).fetchone()
        if row:
            cid = row['id']; c.execute('UPDATE customers SET name=?, email=COALESCE(NULLIF(?,\'\'),email) WHERE id=?', (name, email, cid))
        else:
            customer = c.execute(
                'INSERT INTO customers(phone,name,email,created_at) VALUES(?,?,?,?) '
                'ON CONFLICT(phone) DO UPDATE SET name=excluded.name,'
                "email=COALESCE(NULLIF(excluded.email,''),customers.email) RETURNING id",
                (phone, name, email or None, now()),
            ).fetchone()
            cid = customer['id']
        if getattr(c, 'kind', 'sqlite') == 'postgresql':
            c.execute('SELECT pg_advisory_xact_lock(1095585537, ?)', (datetime.now().year,))
        n = c.execute('SELECT COUNT(*) FROM orders').fetchone()[0] + 1
        oid = 'AVN-%d-%06d' % (datetime.now().year, n)
        token, created = secrets.token_urlsafe(32), now()
        c.execute('INSERT INTO orders(id,customer_id,status,payment_status,subtotal,discount,shipping,total,coupon_code,address,payment_ref,idem_key,created_at,tracking_token,fulfillment_status,fulfillment_updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (oid, cid, 'PAYMENT_PENDING', 'PENDING', sub, disc + odisc, ship, total,
                  coupon['code'] if coupon else None, json.dumps(ad), (b.get('payment_ref') or '').strip()[:40] or None, key, created, token, 'ORDER_PLACED', created))
        c.execute('INSERT INTO order_history(order_id,status,note,at) VALUES(?,?,?,?)', (oid, 'PAYMENT_PENDING', 'Order placed. Payment not yet verified.', now()))
        c.execute('INSERT INTO order_tracking_history(order_id,status,event,note,at) VALUES(?,?,?,?,?)', (oid, 'ORDER_PLACED', 'status', 'Order placed.', created))
        for r, q in items:
            c.execute('INSERT INTO order_items(order_id,variant_id,product_id,sku,name,color,size,qty,unit_price) VALUES(?,?,?,?,?,?,?,?,?)',
                      (oid, r['vid'], r['id'], r['sku'], r['name'], r['vcolor'], r['vsize'], q, r['price']))
        for a in op['applied']:
            c.execute('INSERT INTO order_offers(order_id,offer_id,offer_name,kind,times,discount) VALUES(?,?,?,?,?,?)', (oid, a['id'], a['name'], a['kind'], a['times'], a['discount']))
            if a['times']:
                cu = c.execute('UPDATE offers SET used_count=used_count+? WHERE id=? AND (max_uses=0 OR used_count+?<=max_uses)', (a['times'], a['id'], a['times']))
                if cu.rowcount != 1: raise Err('That offer has just ended or been used up. Please review your bag.', 409)
        c.execute('UPDATE orders SET offer_discount=? WHERE id=?', (odisc, oid))
        if coupon:
            c.execute("INSERT INTO coupon_redemptions(coupon_id,customer_id,order_id,coupon_code_snapshot,coupon_name_snapshot,customer_name_snapshot,customer_phone_snapshot,customer_email_snapshot,original_order_amount,discount_amount,final_order_amount,redemption_status,redeemed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,'ACTIVE',?)",
                      (coupon['id'], cid, oid, coupon['code'], coupon['name'], name, phone, email or None, sub, disc, total, now()))
            c.execute('UPDATE coupons SET usage_count=usage_count+1 WHERE id=?', (coupon['id'],))
        c.execute('INSERT INTO notifications(kind,text,created_at,ref) VALUES(?,?,?,?)', ('new_order', 'New order %s from %s. Payment awaiting your check.' % (oid, name), now(), oid))
        th = low_threshold(c)
        for r, q in items:
            if r['stock'] - q <= th:
                c.execute('INSERT INTO notifications(kind,text,created_at) VALUES(?,?,?)', ('low_stock', 'Low stock: %s (%s, %s) has %d left.' % (r['name'], r['vcolor'], r['vsize'], r['stock'] - q), now()))
        s = summary(c, oid)
        s['tracking_url'] = '/track?token=' + token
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
        c.execute('UPDATE coupons SET usage_count=CASE WHEN usage_count>0 THEN usage_count-1 ELSE 0 END WHERE id=?', (red['coupon_id'],))


def record_fulfillment_transition(c, oid, new, note='', admin=None):
    row = c.execute('SELECT fulfillment_status FROM orders WHERE id=?', (oid,)).fetchone()
    current = row['fulfillment_status']
    if new == current or new not in FULFILLMENT_TRANSITIONS.get(current, set()):
        return False
    at = now()
    c.execute('UPDATE orders SET fulfillment_status=?,fulfillment_updated_at=? WHERE id=?', (new, at, oid))
    c.execute('INSERT INTO order_tracking_history(order_id,status,event,note,at,admin_id) VALUES(?,?,?,?,?,?)',
              (oid, new, 'status', note[:500] or None, at, admin))
    if new == 'ACCEPTED':
        customer_order_notice(c, oid, 'accepted', 'Your order has been accepted by GOOD VIBES.')
    elif new == 'REJECTED':
        customer_order_notice(c, oid, 'rejected', 'GOOD VIBES could not accept your order: ' + (note[:220] or 'the order was rejected.'))
    elif new == 'CANCELLED':
        customer_order_notice(c, oid, 'cancelled', 'Your order was cancelled: ' + (note[:220] or 'please contact GOOD VIBES for details.'))
    else:
        messages = {
            'PROCESSING': ('preparation_started', 'Your order preparation has started.'),
            'PACKED': ('packed', 'Your order has been packed.'),
            'SHIPPED': ('shipped', 'Your order has been shipped!'),
            'OUT_FOR_DELIVERY': ('out_for_delivery', 'Your order is out for delivery.'),
            'DELIVERED': ('delivered', 'Your order has been delivered.')
        }
        kind, text = messages[new]
        customer_order_notice(c, oid, kind, text)
    return True


def _apply_status(c, oid, new, admin, note='', sync_fulfillment=True):
    lock_sql = ' FOR UPDATE' if getattr(c, 'kind', 'sqlite') == 'postgresql' else ''
    o = c.execute('SELECT status FROM orders WHERE id=?' + lock_sql, (oid,)).fetchone()
    if not o: raise Err('Order not found', 404)
    if new not in TRANS.get(o['status'], set()): raise Err('Cannot change %s to %s' % (o['status'], new))
    pay = {'PAID': 'VERIFIED', 'PAYMENT_REJECTED': 'REJECTED'}.get(new)
    c.execute('UPDATE orders SET status=?, payment_status=COALESCE(?,payment_status) WHERE id=?', (new, pay, oid))
    if pay:  # who confirmed or rejected the payment, and when
        who = c.execute('SELECT username FROM admin_users WHERE id=?', (admin,)).fetchone()
        c.execute('UPDATE orders SET payment_verified_by=?, payment_verified_at=? WHERE id=?', (who['username'] if who else None, now(), oid))
    if new in ('CANCELLED', 'PAYMENT_REJECTED'): release(c, oid)
    c.execute('INSERT INTO order_history(order_id,status,note,at,admin_id) VALUES(?,?,?,?,?)', (oid, new, note[:200], now(), admin))
    mapped = {'CONFIRMED': 'ACCEPTED', 'PROCESSING': 'PROCESSING', 'PACKED': 'PACKED',
              'SHIPPED': 'SHIPPED', 'OUT_FOR_DELIVERY': 'OUT_FOR_DELIVERY',
              'DELIVERED': 'DELIVERED', 'CANCELLED': 'CANCELLED',
              'PAYMENT_REJECTED': 'REJECTED'}.get(new)
    if mapped and sync_fulfillment: record_fulfillment_transition(c, oid, mapped, note, admin)
    c.execute('INSERT INTO audit_logs(admin_id,action,detail,at) VALUES(?,?,?,?)', (admin, 'order_status', '%s -> %s' % (oid, new), now()))


def set_status(c, oid, new, admin, note=''):
    c.execute('BEGIN IMMEDIATE')
    try:
        _apply_status(c, oid, new, admin, note)
        c.execute('COMMIT')
    except BaseException:
        if c.in_transaction: c.execute('ROLLBACK')
        raise


def update_fulfillment(c, oid, admin, body):
    allowed = {'status', 'reason', 'expected_delivery_date', 'delivery_note', 'courier_tracking_number'}
    if set(body) - allowed: raise Err('Unknown order update field')
    c.execute('BEGIN IMMEDIATE')
    try:
        lock_sql = ' FOR UPDATE' if getattr(c, 'kind', 'sqlite') == 'postgresql' else ''
        order = c.execute('SELECT status,payment_status,fulfillment_status,expected_delivery_date,delivery_note,courier_tracking_number FROM orders WHERE id=?' + lock_sql, (oid,)).fetchone()
        if not order: raise Err('Order not found', 404)
        changed = False
        if 'status' in body:
            target = body['status']
            if not isinstance(target, str) or target not in FULFILLMENT_TRANSITIONS:
                raise Err('Unknown fulfilment status')
            if target not in FULFILLMENT_TRANSITIONS.get(order['fulfillment_status'], set()):
                raise Err('Cannot change %s to %s' % (order['fulfillment_status'], target), 409)
            if target in ('REJECTED', 'CANCELLED'):
                reason = body.get('reason')
                if not isinstance(reason, str) or len(reason.strip()) < 3 or len(reason) > 500:
                    raise Err('Please give a reason (at least 3 characters)')
            else:
                reason = body.get('reason') or ''
                if not isinstance(reason, str) or len(reason) > 500:
                    raise Err('Reason must be text with 500 characters or fewer')
            if order['status'] in ('CANCELLED', 'PAYMENT_REJECTED', 'DELIVERED'):
                raise Err('This order is already closed', 409)
            if target in ('CANCELLED', 'REJECTED') and order['status'] not in ('CANCELLED', 'PAYMENT_REJECTED'):
                _apply_status(c, oid, 'CANCELLED', admin, reason.strip(), target != 'REJECTED')
                if target == 'REJECTED':
                    record_fulfillment_transition(c, oid, 'REJECTED', reason.strip(), admin)
            else:
                changed = record_fulfillment_transition(c, oid, target, reason.strip(), admin)
            if not changed and target not in ('CANCELLED', 'REJECTED'):
                raise Err('Order status was not changed', 409)
            changed = True
        eta = order['expected_delivery_date']
        if 'expected_delivery_date' in body:
            raw = body['expected_delivery_date']
            if raw in (None, ''):
                eta = None
            elif not isinstance(raw, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
                raise Err('Expected delivery date must look like 2026-12-31')
            else:
                try: datetime.strptime(raw, '%Y-%m-%d')
                except ValueError: raise Err('Expected delivery date is not a valid calendar date')
                eta = raw
            if eta != order['expected_delivery_date']:
                at = now()
                c.execute('UPDATE orders SET expected_delivery_date=?,fulfillment_updated_at=? WHERE id=?', (eta, at, oid))
                state = c.execute('SELECT fulfillment_status FROM orders WHERE id=?', (oid,)).fetchone()['fulfillment_status']
                text = 'Expected delivery date changed to %s.' % eta if eta else 'Expected delivery date was removed.'
                c.execute('INSERT INTO order_tracking_history(order_id,status,event,note,at,admin_id) VALUES(?,?,?,?,?,?)',
                          (oid, state, 'delivery_date', text, at, admin))
                customer_order_notice(c, oid, 'delivery_date', text)
                changed = True
        sets, values = [], []
        if 'delivery_note' in body:
            note = body['delivery_note']
            if note is not None and not isinstance(note, str): raise Err('Delivery note must be text')
            note = (note or '').strip()
            if len(note) > 500: raise Err('Delivery note must be 500 characters or fewer')
            if note != order['delivery_note']:
                sets.append('delivery_note=?'); values.append(note or None); changed = True
        if 'courier_tracking_number' in body:
            number = body['courier_tracking_number']
            if number is not None and not isinstance(number, str): raise Err('Courier tracking number must be text')
            number = (number or '').strip()
            if len(number) > 80 or (number and not re.fullmatch(r'[A-Za-z0-9 ./#-]{1,80}', number)):
                raise Err('Courier tracking number contains unsupported characters')
            if number != order['courier_tracking_number']:
                sets.append('courier_tracking_number=?'); values.append(number or None); changed = True
        if sets:
            values.append(oid)
            c.execute('UPDATE orders SET %s,fulfillment_updated_at=? WHERE id=?' %
                      (','.join(sets)), values[:-1] + [now(), oid])
        if not changed: raise Err('No order changes were supplied', 409)
        c.execute('INSERT INTO audit_logs(admin_id,action,detail,at) VALUES(?,?,?,?)',
                  (admin, 'order_fulfillment', oid, now()))
        c.execute('COMMIT')
    except BaseException:
        if c.in_transaction: c.execute('ROLLBACK')
        raise
    return fulfillment_summary(c, oid)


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


def bootstrap_admin(strict=False, announce=True):
    """First start only. The initial owner is created from GV_BOOTSTRAP_USER / GV_BOOTSTRAP_PASSWORD (never from source code),
    with a forced password change at first login. Nothing is created if any owner already exists, and no password is ever reset."""
    c = db()
    try:
        c.execute('BEGIN IMMEDIATE')
        if getattr(c, 'kind', 'sqlite') == 'postgresql':
            c.execute('SELECT pg_advisory_xact_lock(1095585538, 1)')
        if c.execute('SELECT 1 FROM admin_users').fetchone():
            c.execute('COMMIT')
            return False
        user, pw = os.environ.get('GV_BOOTSTRAP_USER'), os.environ.get('GV_BOOTSTRAP_PASSWORD')
        if not (user and pw):
            c.execute('ROLLBACK')
            if strict:
                raise RuntimeError('Owner bootstrap credentials are required until the first owner exists')
            if announce:
                print('No owner account exists. Set GV_BOOTSTRAP_USER and GV_BOOTSTRAP_PASSWORD for the first start, or run: python3 server.py create-owner <username>')
            return False
        user = ' '.join(str(user).split())
        if not USER_RE.fullmatch(user):
            raise RuntimeError('GV_BOOTSTRAP_USER is not a valid login ID')
        if len(pw) < 10:
            raise RuntimeError('GV_BOOTSTRAP_PASSWORD must contain at least 10 characters')
        salt = secrets.token_hex(16)
        c.execute(
            'INSERT INTO admin_users(username,username_norm,salt,pw_hash,created_at,must_change) VALUES(?,?,?,?,?,1)',
            (user, norm_user(user), salt, hash_pw(pw, salt), now()),
        )
        c.execute('COMMIT')
        if announce:
            print('Initial owner account created. Change its password and remove GV_BOOTSTRAP_* variables.')
        return True
    except BaseException:
        if c.in_transaction:
            c.execute('ROLLBACK')
        raise
    finally:
        c.close()


def cookie(tok, age):
    return 'good-vibes_sess=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d' % (tok, age) + ('; Secure' if SECURE_COOKIE else '')


def failures(key):
    t = time.time()
    if len(LOGIN_FAILS) > 5000:
        for k in [k for k, v in LOGIN_FAILS.items() if not [x for x in v if t - x < 900]]: LOGIN_FAILS.pop(k, None)
    return [x for x in LOGIN_FAILS.get(key, []) if t - x < 900]


def new_session(c, admin_id):
    tok = secrets.token_urlsafe(32)
    c.execute('DELETE FROM sessions WHERE expires_at<?', (time.time(),))
    c.execute('INSERT INTO sessions VALUES(?,?,?)', (hashlib.sha256(tok.encode()).hexdigest(), admin_id, time.time() + 8 * 3600))
    return tok


def login(c, b, s):
    if s.headers.get('X-Requested-With') != 'good-vibes': raise Err('Blocked request', 403)
    uin, pin = b.get('username'), b.get('password')
    if not isinstance(uin, str) or not isinstance(pin, str) or not uin.strip() or not pin or len(uin) > 100 or len(pin) > 200:
        raise Err('Enter your login ID and password')
    ip, ku = client_ip(s), 'u:' + norm_user(uin)
    if len(failures(ip)) >= 5 or len(failures(ku)) >= 20: raise Err('Too many attempts. Try again in 15 minutes.', 429)
    u = c.execute('SELECT * FROM admin_users WHERE username_norm=?', (norm_user(uin),)).fetchone()
    calc = hash_pw(pin, u['salt'] if u else DUMMY_SALT)
    if not (u and hmac.compare_digest(calc, u['pw_hash'])):
        for k in (ip, ku): LOGIN_FAILS[k] = failures(k) + [time.time()]
        raise Err('Wrong login ID or password', 401)
    LOGIN_FAILS.pop(ip, None); LOGIN_FAILS.pop(ku, None)
    tok = new_session(c, u['id'])
    audit(c, u['id'], 'login', ip)
    return 200, {'ok': True, 'must_change': bool(u['must_change'])}, {'Set-Cookie': cookie(tok, 28800)}


def session_token(s):
    mt = re.search(r'(?:^|;\s*)good-vibes_sess=([\w-]+)', s.headers.get('Cookie') or '')
    return mt.group(1) if mt else None


def session_row(c, s):
    tok = session_token(s)
    if not tok: return None
    return c.execute('SELECT a.id,a.username,a.must_change FROM sessions x JOIN admin_users a ON a.id=x.admin_id WHERE x.token_hash=? AND x.expires_at>?',
                     (hashlib.sha256(tok.encode()).hexdigest(), time.time())).fetchone()


def auth(c, s, m, allow_pending=False):
    if not session_token(s): raise Err('Sign in required', 401)
    r = session_row(c, s)
    if not r: raise Err('Session expired. Sign in again.', 401)
    if m != 'GET' and s.headers.get('X-Requested-With') != 'good-vibes': raise Err('Blocked request', 403)
    if r['must_change'] and not allow_pending: raise Err('Change your temporary password first.', 403, {'must_change': True})
    return r


def logout(c, s):
    if s.headers.get('X-Requested-With') != 'good-vibes': raise Err('Blocked request', 403)
    tok = session_token(s)
    if tok:
        r = session_row(c, s)
        c.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(tok.encode()).hexdigest(),))
        if r: audit(c, r['id'], 'logout', client_ip(s))
    return 200, {'ok': True}, {'Set-Cookie': cookie('', 0)}


def change_password(c, a, b, s):
    cur, new = b.get('current'), b.get('new')
    if not isinstance(cur, str) or not isinstance(new, str): raise Err('Enter your current and new password')
    ip = client_ip(s)
    if len(failures(ip)) >= 5: raise Err('Too many attempts. Try again in 15 minutes.', 429)
    u = c.execute('SELECT * FROM admin_users WHERE id=?', (a['id'],)).fetchone()
    if not hmac.compare_digest(hash_pw(cur, u['salt']), u['pw_hash']):
        LOGIN_FAILS[ip] = failures(ip) + [time.time()]
        raise Err('Your current password is not correct')
    check_new_password(new, u['username'], cur)
    salt = secrets.token_hex(16)
    c.execute('UPDATE admin_users SET salt=?,pw_hash=?,must_change=0,pw_changed_at=? WHERE id=?', (salt, hash_pw(new, salt), now(), u['id']))
    c.execute('DELETE FROM sessions WHERE admin_id=?', (u['id'],))  # every other device is signed out
    tok = new_session(c, u['id'])
    audit(c, u['id'], 'password_change', ip)
    return 200, {'ok': True}, {'Set-Cookie': cookie(tok, 28800)}


SETTING_KEYS = ('low_stock_threshold', 'store_name', 'phone', 'whatsapp', 'email', 'address', 'opening_hours', 'map_url', 'return_policy', 'announcement', 'shipping_fee', 'free_shipping_threshold')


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


# ======================= Owner dashboard backend =======================
from contextlib import contextmanager

VALID_PAID = ('PAID', 'CONFIRMED', 'PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY', 'DELIVERED')
ALL_STATUSES = ('PAYMENT_PENDING', 'PAYMENT_REJECTED', 'CANCELLED') + VALID_PAID
IN_PAID = ','.join("'%s'" % x for x in VALID_PAID)
IN_OPEN = ','.join("'%s'" % x for x in ('PAYMENT_PENDING',) + VALID_PAID[:-1])
PAY_STATUSES = ('PENDING', 'VERIFIED', 'REJECTED')
RET_STATUSES = ('REQUESTED', 'APPROVED', 'RECEIVED', 'REFUNDED', 'REJECTED')
MSG_STATUSES = ('NEW', 'READ', 'REPLIED', 'CLOSED')
REFUND_METHODS = ('UPI', 'Bank transfer', 'Cash', 'Store credit', 'Other')
SIZE_RANK = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL', '3XL', '4XL', '5XL']
NAME_RE = re.compile(r"[\w &/,.()+-]{1,60}")  # no quotes or angle brackets: these names reach inline storefront handlers
IMG_RE = re.compile(r'/uploads/products/([A-Za-z0-9]{8,40}\.(?:jpg|png|webp))')
PRODUCT_FIELDS = ('sku', 'name', 'category', 'subcategory', 'description', 'fabric', 'fit', 'care', 'price', 'mrp', 'is_active', 'is_sample', 'is_new', 'is_featured', 'is_trending', 'images', 'variants', 'swatches')


@contextmanager
def tx(c):
    c.execute('BEGIN IMMEDIATE')
    try:
        yield
        c.execute('COMMIT')
    except BaseException:
        if c.in_transaction: c.execute('ROLLBACK')
        raise


def like(v):
    return '%' + str(v)[:100].replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'


LK = " LIKE ? ESCAPE '!'"


def qi(q, k, default, lo, hi):
    try: v = int(q.get(k, default))
    except (TypeError, ValueError): raise Err('%s must be a number' % k)
    return max(lo, min(hi, v))


def paged(c, frm, where, args, cols, sorts, q, default):
    page, per = qi(q, 'page', 1, 1, 100000), qi(q, 'per_page', 20, 5, 100)
    order = sorts.get(q.get('sort') or default) or sorts[default]
    total = c.execute('SELECT COUNT(*) FROM %s WHERE %s' % (frm, where), args).fetchone()[0]
    pages = max(1, -(-total // per)); page = min(page, pages)
    rows = c.execute('SELECT %s FROM %s WHERE %s ORDER BY %s LIMIT ? OFFSET ?' % (cols, frm, where, order), args + [per, (page - 1) * per]).fetchall()
    return {'items': [dict(r) for r in rows], 'total': total, 'page': page, 'pages': pages, 'per_page': per}


def s_(b, k, mx, mn=0, ml=False):
    v = b.get(k)
    v = '' if v is None else v
    if not isinstance(v, str): raise Err('%s must be text' % k.replace('_', ' '))
    v = v.strip() if ml else ' '.join(v.split())
    if len(v) < mn: raise Err('%s is required' % k.replace('_', ' ').capitalize() if mn == 1 else '%s must be at least %d characters' % (k.replace('_', ' ').capitalize(), mn))
    if len(v) > mx: raise Err('%s is too long (%d characters at most)' % (k.replace('_', ' ').capitalize(), mx))
    return v


def flag(b, k, default=True):
    v = b.get(k, default)
    if not isinstance(v, bool): raise Err('%s must be true or false' % k)
    return v


def throttle(s, kind, n, window):
    t, k = time.time(), (client_ip(s), kind)
    hits = [x for x in HITS.get(k, []) if t - x < window]
    if len(hits) >= n: raise Err('Too many requests. Please try again later.', 429)
    if len(HITS) > 5000:
        for kk in [kk for kk, v in HITS.items() if not [x for x in v if t - x < 3600]]: HITS.pop(kk, None)
    HITS[k] = hits + [t]


def notify(c, kind, text):
    c.execute('INSERT INTO notifications(kind,text,created_at) VALUES(?,?,?)', (kind, text[:300], now()))


def low_threshold(c):
    try: return setting(c, 'low_stock_threshold')
    except Exception: return 5


def pct(mrp, price):
    return round((mrp - price) * 100 / mrp) if mrp else 0


def sniff_image(raw):
    if raw[:3] == b'\xff\xd8\xff': return 'jpg', 'image/jpeg'
    if raw[:8] == b'\x89PNG\r\n\x1a\n': return 'png', 'image/png'
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP': return 'webp', 'image/webp'
    return None


def img_ok(u):
    m = IMG_RE.fullmatch(u) if isinstance(u, str) else None
    if not m:
        return False
    if storage_adapter.is_configured():
        return storage_adapter.object_exists('product-images', m.group(1))
    return os.path.exists(os.path.join(UPLOAD_DIR(), m.group(1)))


def drop_images(c, urls, except_pid=None):
    for u in urls:
        m = IMG_RE.fullmatch(u)
        if not m or c.execute("SELECT 1 FROM products WHERE details LIKE ? ESCAPE '!' AND id IS DISTINCT FROM ?",
                              ('%' + u.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%', except_pid)).fetchone(): continue
        if storage_adapter.is_configured():
            storage_adapter.delete_object('product-images', m.group(1))
        else:
            try: os.remove(os.path.join(UPLOAD_DIR(), m.group(1)))
            except OSError: pass


# ---------- dashboard ----------
def dashboard(c):
    one = lambda sql, a=(): c.execute(sql, a).fetchone()[0]
    th = low_threshold(c)
    n = datetime.now(IST); t0 = n.replace(hour=0, minute=0, second=0, microsecond=0)
    iso = lambda d: d.astimezone(timezone.utc).isoformat(timespec='seconds')
    m0 = t0.replace(day=1)
    gross = one('SELECT COALESCE(SUM(total),0) FROM orders WHERE status IN (%s)' % IN_PAID)
    refunded = one("SELECT COALESCE(SUM(r.refund_amount),0) FROM return_requests r JOIN orders o ON o.id=r.order_id WHERE r.status='REFUNDED' AND o.status IN (%s)" % IN_PAID)
    rev_since = lambda d: one('SELECT COALESCE(SUM(total),0) FROM orders WHERE status IN (%s) AND created_at>=?' % IN_PAID, (iso(d),))
    start = t0 - timedelta(days=13)
    days = {(start + timedelta(days=i)).date().isoformat(): {'date': (start + timedelta(days=i)).date().isoformat(), 'orders': 0, 'revenue': 0} for i in range(14)}
    for r in c.execute('SELECT created_at,total,status FROM orders WHERE created_at>=?', (iso(start),)):
        k = datetime.fromisoformat(r['created_at']).astimezone(IST).date().isoformat()
        if k in days:
            days[k]['orders'] += 1
            if r['status'] in VALID_PAID: days[k]['revenue'] += r['total']
    by_status = {r['status']: r['n'] for r in c.execute('SELECT status,COUNT(*) n FROM orders GROUP BY status')}
    return {
        'total_orders': one('SELECT COUNT(*) FROM orders'),
        'pending_orders': one('SELECT COUNT(*) FROM orders WHERE status IN (%s)' % IN_OPEN),
        'awaiting_payment': by_status.get('PAYMENT_PENDING', 0),
        'accepted_orders': sum(by_status.get(k, 0) for k in ('CONFIRMED', 'PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY')),
        'completed_orders': by_status.get('DELIVERED', 0),
        'cancelled_orders': by_status.get('CANCELLED', 0) + by_status.get('PAYMENT_REJECTED', 0),
        'revenue': gross - refunded, 'gross_revenue': gross, 'refunded': refunded,
        'revenue_today': rev_since(t0), 'revenue_month': rev_since(m0),
        'orders_today': one('SELECT COUNT(*) FROM orders WHERE created_at>=?', (iso(t0),)),
        'customers': one('SELECT COUNT(*) FROM customers'),
        'products': one('SELECT COUNT(*) FROM products WHERE is_deleted=0'),
        'active_products': one('SELECT COUNT(*) FROM products WHERE is_deleted=0 AND is_active=1'),
        'low_stock': one('SELECT COUNT(*) FROM variants v JOIN products p ON p.id=v.product_id WHERE p.is_deleted=0 AND p.is_active=1 AND v.is_removed=0 AND v.stock<=?', (th,)),
        'out_of_stock': one('SELECT COUNT(*) FROM variants v JOIN products p ON p.id=v.product_id WHERE p.is_deleted=0 AND p.is_active=1 AND v.is_removed=0 AND v.stock=0'),
        'low_stock_threshold': th, 'by_status': by_status, 'series': list(days.values()),
        'pending_reviews': one("SELECT COUNT(*) FROM reviews WHERE status='PENDING'"),
        'open_returns': one("SELECT COUNT(*) FROM return_requests WHERE status IN ('REQUESTED','APPROVED','RECEIVED')"),
        'new_messages': one("SELECT COUNT(*) FROM messages WHERE status='NEW'"),
        'unread_alerts': one('SELECT COUNT(*) FROM notifications WHERE is_read=0'),
        'active_coupons': one('SELECT COUNT(*) FROM coupons WHERE is_archived=0 AND is_active=1'),
        'recent_orders': [dict(r) for r in c.execute('SELECT o.id,o.status,o.payment_status,o.total,o.created_at,u.name FROM orders o JOIN customers u ON u.id=o.customer_id ORDER BY o.created_at DESC,o.id DESC LIMIT 6')],
        'top_products': [dict(r) for r in c.execute('SELECT i.name,i.sku,SUM(i.qty) qty,SUM(i.qty*i.unit_price) revenue FROM order_items i JOIN orders o ON o.id=i.order_id WHERE o.status IN (%s) GROUP BY i.product_id,i.name,i.sku ORDER BY qty DESC LIMIT 5' % IN_PAID)],
    }


def low_stock(c):
    th = low_threshold(c)
    return {'threshold': th, 'items': [dict(r) for r in c.execute(
        'SELECT v.id variant_id,p.id product_id,p.sku,p.name,v.color,v.size,v.stock FROM variants v JOIN products p ON p.id=v.product_id '
        'WHERE p.is_deleted=0 AND p.is_active=1 AND v.is_removed=0 AND v.stock<=? ORDER BY v.stock,lower(p.name),v.color,v.size LIMIT 500', (th,))]}


# ---------- products ----------
def size_key(sz):
    u = sz.upper()
    if u in SIZE_RANK: return (0, SIZE_RANK.index(u), '')
    if re.fullmatch(r'\d+', sz): return (1, int(sz), '')
    return (2, 0, sz)


def product_full(c, pid):
    r = c.execute('SELECT * FROM products WHERE id=? AND is_deleted=0', (pid,)).fetchone()
    if not r: raise Err('Product not found', 404)
    d = json.loads(r['details'] or '{}')
    vs = [dict(x) for x in c.execute('SELECT id,color,size,stock FROM variants WHERE product_id=? AND is_removed=0 ORDER BY id', (pid,))]
    return {'id': r['id'], 'sku': r['sku'], 'name': r['name'], 'category': r['category'], 'subcategory': d.get('subcategory', ''), 'description': d.get('description', ''),
            'fabric': d.get('fabric', ''), 'fit': d.get('fit', ''), 'care': d.get('care', ''), 'price': r['price'], 'mrp': r['mrp'], 'discount': pct(r['mrp'], r['price']),
            'is_active': bool(r['is_active']), 'is_sample': bool(r['is_sample']), 'is_new': bool(d.get('isNew')), 'is_featured': bool(d.get('feat')), 'is_trending': (d.get('pop') or 0) >= 90, 'images': d.get('images', []), 'swatches': d.get('swatches', {}),
            'variants': vs, 'total_stock': sum(v['stock'] for v in vs)}


def parse_product(c, b):
    sku = s_(b, 'sku', 40, 2).upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]+', sku): raise Err('SKU: letters, digits, dot, dash or underscore only')
    name = s_(b, 'name', 120, 2)
    cat = s_(b, 'category', 60, 1)
    if not NAME_RE.fullmatch(cat): raise Err('Category names may use letters, digits, spaces and & / , . ( ) + - only')
    row = c.execute('SELECT id,name FROM categories WHERE parent_id IS NULL AND lower(name)=lower(?)', (cat,)).fetchone()
    if not row: raise Err('Choose an existing category. Add new ones under Categories first.')
    sub = s_(b, 'subcategory', 60)
    if sub:
        sr = c.execute('SELECT name FROM categories WHERE parent_id=? AND lower(name)=lower(?)', (row['id'], sub)).fetchone()
        if not sr: raise Err('That subcategory does not belong to the chosen category')
        sub = sr['name']
    price, mrp = int_field(b, 'price', 1), int_field(b, 'mrp', 1)
    if price > 50_000_000 or mrp > 50_000_000: raise Err('Price is too high')
    if mrp < price: raise Err('MRP cannot be lower than the selling price')
    imgs = b.get('images', [])
    if not isinstance(imgs, list) or len(imgs) > 8: raise Err('Add at most 8 images')
    if len(set(imgs)) != len(imgs): raise Err('The same image is listed twice')
    for u in imgs:
        if not img_ok(u): raise Err('An image is missing. Upload it again.')
    vs = b.get('variants')
    if not isinstance(vs, list) or not 1 <= len(vs) <= 300: raise Err('Add at least one colour and size (300 at most)')
    seen, out = set(), []
    for v in vs:
        if not isinstance(v, dict): raise Err('Invalid colour or size row')
        col, sz = s_(v, 'color', 30, 1), s_(v, 'size', 12, 1)
        if not NAME_RE.fullmatch(col) or not NAME_RE.fullmatch(sz): raise Err('Colour and size names may use letters, digits, spaces and & / , . ( ) + - only')
        if re.fullmatch(r'[A-Za-z]{1,4}', sz): sz = sz.upper()
        st = v.get('stock')
        if not isinstance(st, int) or isinstance(st, bool) or not 0 <= st <= 100000: raise Err('Stock for %s / %s must be a whole number from 0 to 100000' % (col, sz))
        k = (col.casefold(), sz.casefold())
        if k in seen: raise Err('%s / %s is listed twice' % (col, sz))
        seen.add(k); out.append({'color': col, 'size': sz, 'stock': st})
    sw = b.get('swatches') or {}
    if not isinstance(sw, dict): raise Err('Invalid colour swatches')
    sw = {str(k)[:30]: v for k, v in sw.items() if isinstance(v, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', v)}
    return {'sku': sku, 'name': name, 'category': row['name'], 'subcategory': sub, 'price': price, 'mrp': mrp, 'images': imgs, 'variants': out, 'swatches': sw,
            'description': s_(b, 'description', 2000, ml=True), 'fabric': s_(b, 'fabric', 60), 'fit': s_(b, 'fit', 30), 'care': s_(b, 'care', 300),
            'is_active': flag(b, 'is_active'), 'is_sample': flag(b, 'is_sample', False), 'is_new': flag(b, 'is_new', False),
            'is_featured': flag(b, 'is_featured', False), 'is_trending': flag(b, 'is_trending', False)}


def save_product(c, admin, b, pid=None):
    P = parse_product(c, b)
    removed_imgs = []
    with tx(c):
        if c.execute('SELECT 1 FROM products WHERE sku=? AND id IS DISTINCT FROM ?', (P['sku'], pid)).fetchone(): raise Err('That SKU is already used by another product', 409)
        cols, sizes = [], []
        for v in P['variants']:
            if v['color'] not in cols: cols.append(v['color'])
            if v['size'] not in sizes: sizes.append(v['size'])
        sizes.sort(key=size_key)
        if pid is None:
            pid = 'p-' + secrets.token_hex(4); old = {}
        else:
            r = c.execute('SELECT details FROM products WHERE id=? AND is_deleted=0', (pid,)).fetchone()
            if not r: raise Err('Product not found', 404)
            old = json.loads(r['details'] or '{}')
            removed_imgs = [u for u in old.get('images', []) if u not in P['images']]
        det = dict(old, sizes=sizes, cols=cols, fabric=P['fabric'], fit=P['fit'], care=P['care'], isNew=P['is_new'], disc=pct(P['mrp'], P['price']),
                   description=P['description'], subcategory=P['subcategory'], images=P['images'], swatches=P['swatches'], feat=P['is_featured'])
        det['pop'] = max(det.get('pop') or 0, 90) if P['is_trending'] else min(det.get('pop') or 0, 89)
        if old:
            c.execute('UPDATE products SET sku=?,name=?,category=?,price=?,mrp=?,is_active=?,is_sample=?,details=? WHERE id=?',
                      (P['sku'], P['name'], P['category'], P['price'], P['mrp'], 1 if P['is_active'] else 0, 1 if P['is_sample'] else 0, json.dumps(det), pid))
        else:
            c.execute('INSERT INTO products(id,sku,name,category,price,mrp,is_active,is_sample,details) VALUES(?,?,?,?,?,?,?,?,?)',
                      (pid, P['sku'], P['name'], P['category'], P['price'], P['mrp'], 1 if P['is_active'] else 0, 1 if P['is_sample'] else 0, json.dumps(det)))
        ex = {(r['color'].casefold(), r['size'].casefold()): r for r in c.execute('SELECT id,color,size,is_removed FROM variants WHERE product_id=?', (pid,)).fetchall()}
        keep = set()
        for v in P['variants']:
            k = (v['color'].casefold(), v['size'].casefold()); keep.add(k)
            if k in ex: c.execute('UPDATE variants SET stock=?,is_removed=0,color=?,size=? WHERE id=?', (v['stock'], v['color'], v['size'], ex[k]['id']))
            else: c.execute('INSERT INTO variants(product_id,color,size,stock) VALUES(?,?,?,?)', (pid, v['color'], v['size'], v['stock']))
        for k, r in ex.items():
            if k in keep or r['is_removed']: continue
            if c.execute('SELECT 1 FROM order_items WHERE variant_id=?', (r['id'],)).fetchone(): c.execute('UPDATE variants SET is_removed=1,stock=0 WHERE id=?', (r['id'],))
            else: c.execute('DELETE FROM variants WHERE id=?', (r['id'],))
        audit(c, admin, 'product_update' if old else 'product_create', '%s %s' % (P['sku'], pid))
    drop_images(c, removed_imgs, pid)
    return product_full(c, pid)


def delete_product(c, admin, pid):
    r = c.execute('SELECT sku,details FROM products WHERE id=? AND is_deleted=0', (pid,)).fetchone()
    if not r: raise Err('Product not found', 404)
    imgs = json.loads(r['details'] or '{}').get('images', [])
    used = c.execute('SELECT 1 FROM order_items WHERE product_id=?', (pid,)).fetchone()
    with tx(c):
        if used:  # order history keeps pointing at it, so it is archived, not erased
            c.execute("UPDATE products SET is_deleted=1,is_active=0,sku=? WHERE id=?", (r['sku'] + '~deleted-' + pid, pid))
            c.execute('UPDATE variants SET is_removed=1 WHERE product_id=?', (pid,))
        else:
            c.execute('DELETE FROM reviews WHERE product_id=?', (pid,)); c.execute('DELETE FROM variants WHERE product_id=?', (pid,)); c.execute('DELETE FROM products WHERE id=?', (pid,))
        audit(c, admin, 'product_delete', '%s %s%s' % (r['sku'], pid, ' (archived: has orders)' if used else ''))
    if not used: drop_images(c, imgs)
    return {'deleted': True, 'archived': bool(used)}


def products_list(c, q):
    th = low_threshold(c)
    frm = ('(SELECT p.*,(SELECT COALESCE(SUM(stock),0) FROM variants WHERE product_id=p.id AND is_removed=0) stock,'
           '(SELECT COUNT(*) FROM variants WHERE product_id=p.id AND is_removed=0 AND stock<=%d) low FROM products p WHERE p.is_deleted=0) p' % th)
    w, a = ['1=1'], []
    if q.get('q'): w.append('(p.name%s OR p.sku%s OR p.category%s)' % (LK, LK, LK)); a += [like(q['q'])] * 3
    if q.get('category'): w.append('p.category=?'); a.append(q['category'])
    st = q.get('status')
    if st == 'active': w.append('p.is_active=1')
    elif st == 'hidden': w.append('p.is_active=0')
    sk = q.get('stock')
    if sk == 'low': w.append('p.low>0')
    elif sk == 'out': w.append('p.stock=0')
    elif sk == 'in': w.append('p.stock>0')
    sorts = {'new': 'p.id DESC', 'name': 'lower(p.name)', 'price_lo': 'p.price,p.id', 'price_hi': 'p.price DESC,p.id', 'stock_lo': 'p.stock,p.id', 'stock_hi': 'p.stock DESC,p.id'}
    res = paged(c, frm, ' AND '.join(w), a, 'p.id,p.sku,p.name,p.category,p.price,p.mrp,p.is_active,p.is_sample,p.details,p.stock,p.low', sorts, q, 'new')
    for it in res['items']:
        d = json.loads(it.pop('details') or '{}'); imgs = d.get('images') or []
        it['subcategory'] = d.get('subcategory', ''); it['image'] = imgs[0] if imgs else None; it['discount'] = pct(it['mrp'], it['price'])
    return res


# ---------- categories ----------
def categories_tree(c):
    pc, sc = {}, {}
    for r in c.execute('SELECT category,details FROM products WHERE is_deleted=0'):
        pc[r['category']] = pc.get(r['category'], 0) + 1
        sub = json.loads(r['details'] or '{}').get('subcategory') or ''
        if sub: sc[(r['category'], sub)] = sc.get((r['category'], sub), 0) + 1
    tops = [dict(r) for r in c.execute('SELECT id,name FROM categories WHERE parent_id IS NULL ORDER BY id')]
    for t in tops:
        t['products'] = pc.get(t['name'], 0)
        t['children'] = [{'id': r['id'], 'name': r['name'], 'products': sc.get((t['name'], r['name']), 0)} for r in c.execute('SELECT id,name FROM categories WHERE parent_id=? ORDER BY id', (t['id'],))]
    return tops


def category_write(c, admin, m, cid, b):
    if m == 'POST':
        name = s_(b, 'name', 60, 2)
        if not NAME_RE.fullmatch(name): raise Err('Names may use letters, digits, spaces and & / , . ( ) + - only')
        par = b.get('parent_id')
        if par is not None:
            if not isinstance(par, int) or isinstance(par, bool) or not c.execute('SELECT 1 FROM categories WHERE id=? AND parent_id IS NULL', (par,)).fetchone(): raise Err('Parent category not found', 404)
        if c.execute('SELECT 1 FROM categories WHERE lower(name)=lower(?) AND parent_id IS NOT DISTINCT FROM ?', (name, par)).fetchone(): raise Err('That name already exists here', 409)
        cur = c.execute('INSERT INTO categories(name,parent_id) VALUES(?,?) RETURNING id', (name, par)); audit(c, admin, 'category_create', name)
        return 201, {'id': cur.fetchone()['id'], 'name': name}
    row = c.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not row: raise Err('Category not found', 404)
    if m == 'PATCH':
        name = s_(b, 'name', 60, 2)
        if not NAME_RE.fullmatch(name): raise Err('Names may use letters, digits, spaces and & / , . ( ) + - only')
        if c.execute('SELECT 1 FROM categories WHERE lower(name)=lower(?) AND parent_id IS NOT DISTINCT FROM ? AND id!=?', (name, row['parent_id'], cid)).fetchone(): raise Err('That name already exists here', 409)
        with tx(c):
            if row['parent_id'] is None:
                c.execute('UPDATE products SET category=? WHERE category=?', (name, row['name']))
            else:
                par = c.execute('SELECT name FROM categories WHERE id=?', (row['parent_id'],)).fetchone()['name']
                for r in c.execute('SELECT id,details FROM products WHERE category=?', (par,)).fetchall():
                    d = json.loads(r['details'] or '{}')
                    if d.get('subcategory') == row['name']: d['subcategory'] = name; c.execute('UPDATE products SET details=? WHERE id=?', (json.dumps(d), r['id']))
            c.execute('UPDATE categories SET name=? WHERE id=?', (name, cid)); audit(c, admin, 'category_rename', '%s -> %s' % (row['name'], name))
        return 200, {'id': cid, 'name': name}
    # DELETE
    if row['parent_id'] is None:
        if c.execute('SELECT 1 FROM categories WHERE parent_id=?', (cid,)).fetchone(): raise Err('Delete its subcategories first', 409)
        if c.execute('SELECT 1 FROM products WHERE category=? AND is_deleted=0', (row['name'],)).fetchone(): raise Err('Products still use this category. Move or delete them first.', 409)
    else:
        par = c.execute('SELECT name FROM categories WHERE id=?', (row['parent_id'],)).fetchone()['name']
        for r in c.execute('SELECT details FROM products WHERE category=? AND is_deleted=0', (par,)):
            if json.loads(r['details'] or '{}').get('subcategory') == row['name']: raise Err('Products still use this subcategory. Move them first.', 409)
    c.execute('DELETE FROM categories WHERE id=?', (cid,)); audit(c, admin, 'category_delete', row['name'])
    return 200, {'deleted': True}


# ---------- returns & refunds ----------
def ret_next(r):
    st = r['status']
    if st == 'REQUESTED': return {'APPROVED', 'REJECTED'}
    if st == 'APPROVED': return {'RECEIVED', 'REJECTED'} if r['kind'] == 'RETURN' else {'REFUNDED', 'REJECTED'}
    if st == 'RECEIVED': return {'REFUNDED'}
    return set()


def ret_row(c, r):
    d = dict(r); d['items'] = json.loads(r['items'] or '[]'); d['next'] = sorted(ret_next(r))
    return d


def make_return(c, o, items_in, reason, kind, status):
    its = {r['id']: r for r in c.execute('SELECT * FROM order_items WHERE order_id=?', (o['id'],)).fetchall()}
    if kind == 'RETURN':
        if not isinstance(items_in, list) or not items_in: raise Err('Choose at least one item')
        taken = {}
        for r in c.execute("SELECT items FROM return_requests WHERE order_id=? AND kind='RETURN' AND status!='REJECTED'", (o['id'],)):
            for x in json.loads(r['items']): taken[x['item_id']] = taken.get(x['item_id'], 0) + x['qty']
        out = []
        for x in items_in:
            iid, qty = (x.get('item_id'), x.get('qty')) if isinstance(x, dict) else (None, None)
            if not isinstance(iid, int) or iid not in its or not isinstance(qty, int) or isinstance(qty, bool) or qty < 1: raise Err('Invalid item or quantity')
            if qty + taken.get(iid, 0) > its[iid]['qty']: raise Err('You cannot return more than was ordered (%s)' % its[iid]['name'])
            taken[iid] = taken.get(iid, 0) + qty
            out.append({'item_id': iid, 'qty': qty, 'name': its[iid]['name'], 'size': its[iid]['size'], 'color': its[iid]['color']})
    else:
        out = [{'item_id': i, 'qty': r['qty'], 'name': r['name'], 'size': r['size'], 'color': r['color']} for i, r in its.items()]
    t = now()
    cur = c.execute('INSERT INTO return_requests(order_id,kind,items,reason,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?) RETURNING id', (o['id'], kind, json.dumps(out), reason, status, t, t))
    return cur.fetchone()['id']


def return_update(c, admin, rid, b):
    with tx(c):
        r = c.execute('SELECT * FROM return_requests WHERE id=?', (rid,)).fetchone()
        if not r: raise Err('Return not found', 404)
        new = b.get('status')
        note = s_(b, 'note', 300, ml=True) if 'note' in b else None
        if new is None or new == r['status']:
            if note is None: raise Err('Nothing to update')
            c.execute('UPDATE return_requests SET owner_note=?,updated_at=? WHERE id=?', (note, now(), rid))
            return ret_row(c, c.execute('SELECT * FROM return_requests WHERE id=?', (rid,)).fetchone())
        if new not in ret_next(r): raise Err('Cannot change %s to %s' % (r['status'], new))
        amt, meth, ref, restocked = r['refund_amount'], r['refund_method'], r['refund_ref'], r['restocked']
        o = c.execute('SELECT id,total,payment_status FROM orders WHERE id=?', (r['order_id'],)).fetchone()
        if new == 'RECEIVED' and b.get('restock') is True and not restocked:
            for x in json.loads(r['items']):
                v = c.execute('SELECT variant_id FROM order_items WHERE id=?', (x['item_id'],)).fetchone()
                if v: c.execute('UPDATE variants SET stock=stock+? WHERE id=?', (x['qty'], v['variant_id']))
            restocked = 1
        if new == 'REFUNDED':
            if o['payment_status'] != 'VERIFIED': raise Err('This order has no verified payment to refund')
            amt = int_field(b, 'refund_amount', 1)
            meth = b.get('refund_method')
            if meth not in REFUND_METHODS: raise Err('Choose how the refund was paid')
            ref = s_(b, 'refund_ref', 60)
            done = c.execute("SELECT COALESCE(SUM(refund_amount),0) FROM return_requests WHERE order_id=? AND status='REFUNDED' AND id!=?", (o['id'], rid)).fetchone()[0]
            if amt > o['total'] - done: raise Err('That is more than is left to refund on this order (Rs %.2f)' % ((o['total'] - done) / 100))
        c.execute('UPDATE return_requests SET status=?,refund_amount=?,refund_method=?,refund_ref=?,restocked=?,owner_note=COALESCE(?,owner_note),updated_at=? WHERE id=?',
                  (new, amt, meth, ref, restocked, note, now(), rid))
        audit(c, admin, 'return_' + new.lower(), '#%d %s' % (rid, r['order_id']))
    return ret_row(c, c.execute('SELECT * FROM return_requests WHERE id=?', (rid,)).fetchone())


# ======================= Offers: time-limited and combo =======================
# All money is integer paise. Time is compared as UTC instants on the server; the browser never decides whether an offer is live.
MIN_UNIT = 100  # a discounted unit never falls below Rs 1


def utcnow(): return datetime.now(timezone.utc)


def parse_ts(v):
    if not isinstance(v, str): raise Err('Enter a valid date and time')
    try: d = datetime.fromisoformat(v.strip().replace('Z', '+00:00'))
    except ValueError: raise Err('Enter a valid date and time')
    if d.tzinfo is None: raise Err('Dates must include a time zone')
    return d.astimezone(timezone.utc)


def iso_utc(d): return d.astimezone(timezone.utc).isoformat(timespec='seconds')


def offer_status(o, nowdt):
    if o['is_archived']: return 'ARCHIVED'
    if o['ended_at'] or nowdt >= parse_ts(o['ends_at']) or (o['max_uses'] and o['used_count'] >= o['max_uses']): return 'EXPIRED'
    if o['is_paused']: return 'PAUSED'
    if nowdt < parse_ts(o['starts_at']): return 'SCHEDULED'
    return 'ACTIVE'


def offer_dict(r, nowdt):
    d = dict(r); d['scope'] = json.loads(r['scope'] or '{}'); d['groups'] = json.loads(r['rules'] or '[]'); d['status'] = offer_status(r, nowdt); d.pop('rules', None)
    return d


def active_offers(c, nowdt=None):
    nowdt = nowdt or utcnow()
    return [o for o in (offer_dict(r, nowdt) for r in c.execute('SELECT * FROM offers WHERE is_archived=0')) if o['status'] == 'ACTIVE']


def matches(spec, pid, cat):
    return bool(spec.get('all')) or pid in spec.get('products', []) or str(cat).casefold() in [str(x).casefold() for x in spec.get('categories', [])]


def unit_disc(o, price):
    if price <= MIN_UNIT: return 0
    d = (price * o['discount_value'] + 50) // 100 if o['discount_type'] == 'percent' else o['discount_value']
    return max(0, min(d, price - MIN_UNIT))


def product_offer(offs, pid, cat, price):
    bd, bo = 0, None
    for o in offs:
        if o['kind'] == 'PRODUCT' and matches(o['scope'], pid, cat):
            d = unit_disc(o, price)
            if d > bd or (d == bd and d > 0 and o['id'] < bo['id']): bd, bo = d, o
    if not bo: return None
    return {'id': bo['id'], 'name': bo['name'], 'price': price - bd, 'amount': bd, 'pct': round(bd * 100 / price), 'type': bo['discount_type'], 'value': bo['discount_value'], 'ends_at': bo['ends_at'], 'allow_coupon': bool(bo['allow_coupon'])}


def try_combo(o, units):
    chosen = []
    for g in o['groups']:
        cand = sorted((i for i, u in enumerate(units) if not u['used'] and i not in chosen and matches(g, u['pid'], u['cat'])), key=lambda i: (units[i]['price'], i))
        if len(cand) < g['qty']: return None
        chosen += cand[:g['qty']]
    total = sum(units[i]['price'] for i in chosen); t, v = o['discount_type'], o['discount_value']
    if t == 'percent': d = (total * v + 50) // 100
    elif t == 'fixed': d = v
    elif t == 'bundle_price': d = total - v
    else: d = sum(sorted(units[i]['price'] for i in chosen)[:v])  # cheapest_free
    return max(0, min(d, total - MIN_UNIT * len(chosen))), chosen


def combo_hints(combos, units, left):
    out = []
    for o in combos:
        if left[o['id']] <= 0: continue
        free, taken, short, touched = [u for u in units if not u['used']], set(), [], False
        for g in o['groups']:
            take = [u for u in free if id(u) not in taken and matches(g, u['pid'], u['cat'])][:g['qty']]
            taken.update(id(u) for u in take); touched = touched or bool(take)
            if len(take) < g['qty']: short.append((g, g['qty'] - len(take)))
        if short and touched:
            out.append({'offer_id': o['id'], 'name': o['name'], 'message': 'Add ' + ' and '.join('%d more %s' % (n, g.get('label') or 'item') for g, n in short) + ' to unlock "%s".' % o['name']})
    return out[:3]


def price_offers(c, items, nowdt=None):
    """items: [(product_row, qty)] with authoritative DB prices. Combos claim units first (cheapest eligible units first); the best single
    product offer then applies to each remaining unit. A unit is discounted by at most one offer. Returns integer paise only."""
    offs = active_offers(c, nowdt)
    units = [{'line': li, 'pid': r['id'], 'cat': r['category'], 'price': r['price'], 'used': False} for li, (r, q) in enumerate(items) for _ in range(q)]
    agg, line_disc = {}, [0] * len(items)

    def credit(o, times, amount, per_line):
        a = agg.setdefault(o['id'], {'id': o['id'], 'name': o['name'], 'kind': o['kind'], 'times': 0, 'discount': 0, 'allow_coupon': bool(o['allow_coupon'])})
        a['times'] += times; a['discount'] += amount
        for li, v in per_line.items(): line_disc[li] += v
    combos = [o for o in offs if o['kind'] == 'COMBO' and o['groups']]
    left = {o['id']: (o['max_uses'] - o['used_count']) if o['max_uses'] else 10 ** 6 for o in offs}
    for _ in range(200):
        best = None
        for o in combos:
            if left[o['id']] <= 0: continue
            res = try_combo(o, units)
            if res and res[0] > 0 and (best is None or res[0] > best[1][0] or (res[0] == best[1][0] and o['id'] < best[0]['id'])): best = (o, res)
        if not best: break
        o, (d, chosen) = best
        total, per_line, given = sum(units[i]['price'] for i in chosen), {}, 0
        for i in chosen:
            u = units[i]; u['used'] = True; share = d * u['price'] // total
            per_line[u['line']] = per_line.get(u['line'], 0) + share; given += share
        f = units[chosen[0]]['line']; per_line[f] = per_line.get(f, 0) + (d - given)
        credit(o, 1, d, per_line); left[o['id']] -= 1
    counted = set()
    for u in units:
        if u['used']: continue
        po = product_offer(offs, u['pid'], u['cat'], u['price'])
        if po:
            o = next(x for x in offs if x['id'] == po['id'])
            credit(o, 0 if o['id'] in counted else 1, po['amount'], {u['line']: po['amount']}); counted.add(o['id'])
    applied = list(agg.values())
    return {'discount': sum(a['discount'] for a in applied), 'applied': applied, 'line_discounts': line_disc, 'hints': combo_hints(combos, units, left),
            'blocks_coupon': next((a['name'] for a in applied if not a['allow_coupon']), None)}


def quote(c, items, sub, code, phone, strict=False):
    op = price_offers(c, items); after = sub - op['discount']; cd, free, crow, cerr = 0, False, None, None
    if code:
        try:
            if op['blocks_coupon']: raise Err('This coupon cannot be combined with the "%s" offer in your bag.' % op['blocks_coupon'])
            crow, cd, free = eval_coupon(c, code, after, phone, lock=strict)
        except Err as e:
            if strict: raise
            cerr = e.msg
    ship = shipping(c, after, free)
    return {'subtotal': sub, 'offers': op['applied'], 'offer_discount': op['discount'], 'hints': op['hints'], 'coupon': crow['code'] if crow else None, 'coupon_error': cerr, 'discount': cd,
            'shipping': ship, 'total': after - cd + ship, 'line_discounts': op['line_discounts']}, op, crow, cd


def badge_of(o):
    t, v = o['discount_type'], o['discount_value']
    if t == 'percent': return {'n': v, 'fmt': 'pct', 'label': ''}
    if t == 'fixed': return {'n': v, 'fmt': 'inr', 'label': 'OFF'}
    if t == 'bundle_price': return {'n': v, 'fmt': 'inr', 'label': 'COMBO PRICE'}
    g = sum(x['qty'] for x in o['groups']); return {'n': None, 'fmt': 'text', 'label': 'BUY %d PAY %d' % (g, g - v)}


def offer_public(o, prods):
    def el(spec): return [p for p in prods if matches(spec, p['id'], p['category'])]
    d = {k: o[k] for k in ('id', 'name', 'description', 'kind', 'discount_type', 'discount_value', 'starts_at', 'ends_at', 'allow_coupon')}
    d['badge'] = badge_of(o)
    if o['kind'] == 'PRODUCT':
        e = el(o['scope']); d['eligible'] = [p['id'] for p in e[:12]]; d['eligible_total'] = len(e); d['categories'] = o['scope'].get('categories', []); d['storewide'] = bool(o['scope'].get('all'))
        d['explain'] = 'Applies automatically to %s.' % ('every product' if d['storewide'] else 'the selected products')
    else:
        d['groups'] = [{'label': g.get('label') or 'Items', 'qty': g['qty'], 'categories': g.get('categories', []), 'eligible': [p['id'] for p in el(g)[:8]], 'eligible_total': len(el(g))} for g in o['groups']]
        d['explain'] = 'Add ' + ' + '.join('%d × %s' % (g['qty'], g.get('label') or 'items') for g in o['groups']) + ' to your bag. The combo discount applies automatically.'
    return d


def parse_offer(c, b):
    name = s_(b, 'name', 80, 3); desc = s_(b, 'description', 300, ml=True)
    kind = b.get('kind')
    if kind not in ('PRODUCT', 'COMBO'): raise Err('Choose a product offer or a combo offer')
    dt, dv = b.get('discount_type'), b.get('discount_value')
    allowed = ('percent', 'fixed') if kind == 'PRODUCT' else ('percent', 'fixed', 'bundle_price', 'cheapest_free')
    if dt not in allowed: raise Err('That discount type is not available for this offer type')
    if not isinstance(dv, int) or isinstance(dv, bool): raise Err('Discount value must be a whole number')
    if dt == 'percent' and not 1 <= dv <= 95: raise Err('Percentage must be between 1 and 95')
    if dt == 'fixed' and not 100 <= dv <= 50_000_000: raise Err('Fixed discount must be at least Rs 1')
    if dt == 'bundle_price' and not 100 <= dv <= 50_000_000: raise Err('Bundle price must be at least Rs 1')
    starts, ends = parse_ts(b.get('starts_at')), parse_ts(b.get('ends_at'))
    if ends <= starts: raise Err('The end time must be after the start time')
    if ends - starts > timedelta(days=366): raise Err('An offer can run for 366 days at most')
    mx = b.get('max_uses', 0)
    if not isinstance(mx, int) or isinstance(mx, bool) or not 0 <= mx <= 1_000_000: raise Err('Maximum uses must be 0 (unlimited) or a whole number')
    cats = {r['name'].casefold(): r['name'] for r in c.execute('SELECT name FROM categories WHERE parent_id IS NULL')}
    pids = {r['id'] for r in c.execute('SELECT id FROM products WHERE is_deleted=0')}

    def spec(src, need_label=False):
        if not isinstance(src, dict): raise Err('Choose the eligible products or categories')
        pl, cl = src.get('products') or [], src.get('categories') or []
        if not isinstance(pl, list) or not isinstance(cl, list) or len(pl) > 300 or len(cl) > 30: raise Err('Invalid product or category list')
        if any(not isinstance(x, str) or x not in pids for x in pl): raise Err('One of the selected products no longer exists')
        cn = []
        for x in cl:
            if not isinstance(x, str) or x.casefold() not in cats: raise Err('One of the selected categories does not exist')
            cn.append(cats[x.casefold()])
        out = {'products': sorted(set(pl)), 'categories': sorted(set(cn))}
        if src.get('all') is True: out['all'] = True
        if not (out['products'] or out['categories'] or out.get('all')): raise Err('Choose at least one product or category')
        return out
    scope, groups = {}, []
    if kind == 'PRODUCT': scope = spec(b.get('scope'))
    else:
        gl = b.get('groups')
        if not isinstance(gl, list) or not 1 <= len(gl) <= 4: raise Err('A combo needs 1 to 4 groups of products')
        for g in gl:
            if not isinstance(g, dict): raise Err('Invalid combo group')
            q = g.get('qty')
            if not isinstance(q, int) or isinstance(q, bool) or not 1 <= q <= 10: raise Err('Each group needs a quantity from 1 to 10')
            sp = spec(g); sp['qty'] = q; sp['label'] = s_(g, 'label', 30)
            if sp['label'] and not NAME_RE.fullmatch(sp['label']): raise Err('Group names may use letters, digits, spaces and & / , . ( ) + - only')
            groups.append(sp)
        tot = sum(g['qty'] for g in groups)
        if tot > 12 or tot < 2: raise Err('A combo needs 2 to 12 items in total')
        if dt == 'cheapest_free' and not 1 <= dv < tot: raise Err('Free items must be fewer than the items required')
        if dt == 'percent' or dt == 'fixed' or dt == 'bundle_price': pass
    return {'name': name, 'description': desc, 'kind': kind, 'discount_type': dt, 'discount_value': dv, 'scope': scope, 'rules': groups, 'starts_at': iso_utc(starts), 'ends_at': iso_utc(ends),
            'max_uses': mx, 'allow_coupon': 1 if flag(b, 'allow_coupon', True) else 0}


def offer_admin_row(c, r, nowdt):
    d = offer_dict(r, nowdt)
    u = c.execute('SELECT COUNT(*) n, COALESCE(SUM(discount),0) s FROM order_offers WHERE offer_id=?', (r['id'],)).fetchone()
    d['orders'] = u['n']; d['discount_given'] = u['s']; return d


def offers_owner(c, m, p, q, b, admin):
    nowdt = utcnow()
    if p == '/api/owner/offers' and m == 'GET':
        rows = [offer_admin_row(c, r, nowdt) for r in c.execute('SELECT * FROM offers WHERE is_archived=0 ORDER BY id DESC')]
        if q.get('status'): rows = [r for r in rows if r['status'] == q['status']]
        return 200, rows
    if p == '/api/owner/offers' and m == 'POST':
        P = parse_offer(c, b); t = now()
        cur = c.execute('INSERT INTO offers(name,description,kind,discount_type,discount_value,scope,rules,starts_at,ends_at,max_uses,allow_coupon,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id',
                        (P['name'], P['description'], P['kind'], P['discount_type'], P['discount_value'], json.dumps(P['scope']), json.dumps(P['rules']), P['starts_at'], P['ends_at'], P['max_uses'], P['allow_coupon'], t, t))
        offer_id = cur.fetchone()['id']
        audit(c, admin, 'offer_create', '%s #%d' % (P['name'], offer_id))
        return 201, offer_admin_row(c, c.execute('SELECT * FROM offers WHERE id=?', (offer_id,)).fetchone(), nowdt)
    x = re.fullmatch(r'/api/owner/offers/(\d+)(?:/(pause|resume|end|usage))?', p)
    if not x: return None
    oid, act = int(x.group(1)), x.group(2)
    r = c.execute('SELECT * FROM offers WHERE id=? AND is_archived=0', (oid,)).fetchone()
    if not r: raise Err('Offer not found', 404)
    st = offer_status(r, nowdt)
    if act == 'usage' and m == 'GET':
        return 200, [dict(u) for u in c.execute('SELECT oo.order_id,oo.times,oo.discount,o.created_at,u.name FROM order_offers oo JOIN orders o ON o.id=oo.order_id JOIN customers u ON u.id=o.customer_id WHERE oo.offer_id=? ORDER BY oo.id DESC LIMIT 200', (oid,))]
    if act and m == 'POST':
        if act == 'pause':
            if st not in ('ACTIVE', 'SCHEDULED'): raise Err('Only a running or scheduled offer can be paused')
            c.execute('UPDATE offers SET is_paused=1,updated_at=? WHERE id=?', (now(), oid))
        elif act == 'resume':
            if not r['is_paused'] or r['ended_at']: raise Err('This offer is not paused')
            c.execute('UPDATE offers SET is_paused=0,updated_at=? WHERE id=?', (now(), oid))
        else:
            if st == 'EXPIRED': raise Err('This offer has already ended')
            c.execute('UPDATE offers SET ended_at=?,updated_at=? WHERE id=?', (now(), now(), oid))
        audit(c, admin, 'offer_' + act, '%s #%d' % (r['name'], oid))
        return 200, offer_admin_row(c, c.execute('SELECT * FROM offers WHERE id=?', (oid,)).fetchone(), utcnow())
    if m == 'GET' and not act: return 200, offer_admin_row(c, r, nowdt)
    if m == 'PATCH' and not act:
        if r['ended_at']: raise Err('This offer was ended by you. Create a new offer instead.')
        cur_ = offer_dict(r, nowdt); merged = {k: cur_[k] for k in ('name', 'description', 'kind', 'discount_type', 'discount_value', 'starts_at', 'ends_at', 'max_uses', 'scope')}
        merged['groups'] = cur_['groups']; merged['allow_coupon'] = bool(r['allow_coupon']); merged.update(b)
        P = parse_offer(c, merged)
        c.execute('UPDATE offers SET name=?,description=?,kind=?,discount_type=?,discount_value=?,scope=?,rules=?,starts_at=?,ends_at=?,max_uses=?,allow_coupon=?,updated_at=? WHERE id=?',
                  (P['name'], P['description'], P['kind'], P['discount_type'], P['discount_value'], json.dumps(P['scope']), json.dumps(P['rules']), P['starts_at'], P['ends_at'], P['max_uses'], P['allow_coupon'], now(), oid))
        audit(c, admin, 'offer_update', '%s #%d' % (P['name'], oid))
        return 200, offer_admin_row(c, c.execute('SELECT * FROM offers WHERE id=?', (oid,)).fetchone(), utcnow())
    if m == 'DELETE' and not act:
        used = c.execute('SELECT 1 FROM order_offers WHERE offer_id=?', (oid,)).fetchone()
        if used: c.execute('UPDATE offers SET is_archived=1,updated_at=? WHERE id=?', (now(), oid))
        else: c.execute('DELETE FROM offers WHERE id=?', (oid,))
        audit(c, admin, 'offer_delete', '%s #%d%s' % (r['name'], oid, ' (archived: has orders)' if used else ''))
        return 200, {'deleted': True, 'archived': bool(used)}
    return None


# ---------- public endpoints used by the storefront ----------
def public_extra(c, m, p, q, b, s):
    if m == 'GET' and p == '/api/reviews':
        return 200, [{'sku': r['sku'], 'rating': r['rating'], 'body': r['body'], 'name': (r['customer_name'] or 'Customer').split()[0], 'at': r['created_at']} for r in c.execute(
            "SELECT r.rating,r.body,r.customer_name,r.created_at,p.sku FROM reviews r JOIN products p ON p.id=r.product_id WHERE r.status='APPROVED' AND p.is_deleted=0 ORDER BY r.id DESC LIMIT 500")], None
    if m == 'POST' and p == '/api/reviews':
        throttle(s, 'review', 10, 3600)
        if b.get('tracking_token'):
            tracked = customer_tracking_data(c, b.get('tracking_token'))
            o = c.execute('SELECT o.id,o.status,o.fulfillment_status,u.name FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=?', (tracked['id'],)).fetchone()
        else:
            o = c.execute('SELECT o.id,o.status,o.fulfillment_status,u.name FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=? AND u.phone=?', (str(b.get('order_id') or '').upper(), str(b.get('phone') or ''))).fetchone()
        if not o: raise Err('No order matches that number and mobile', 404)
        if o['fulfillment_status'] != 'DELIVERED': raise Err('You can review items once the order is delivered.', 403)
        pid = b.get('product_id')
        if not isinstance(pid, str) or not c.execute('SELECT 1 FROM order_items WHERE order_id=? AND product_id=?', (o['id'], pid)).fetchone(): raise Err('That product is not in this order')
        rt = b.get('rating')
        if not isinstance(rt, int) or isinstance(rt, bool) or not 1 <= rt <= 5: raise Err('Choose a rating from 1 to 5')
        body = s_(b, 'body', 1000, 5, ml=True)
        try: c.execute('INSERT INTO reviews(product_id,order_id,customer_name,rating,body,created_at) VALUES(?,?,?,?,?,?)', (pid, o['id'], o['name'], rt, body, now()))
        except sqlite3.IntegrityError: raise Err('You have already reviewed this item for this order', 409)
        notify(c, 'review', 'New %d-star review from %s awaiting moderation.' % (rt, o['name']))
        return 201, {'stored': True, 'note': 'Thank you. Your review appears after the store approves it.'}, None
    if m == 'POST' and p == '/api/returns':
        throttle(s, 'return', 10, 3600)
        if b.get('tracking_token'):
            tracked = customer_tracking_data(c, b.get('tracking_token'))
            o = c.execute('SELECT o.id,o.status,o.fulfillment_status,u.name FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=?', (tracked['id'],)).fetchone()
        else:
            o = c.execute('SELECT o.id,o.status,o.fulfillment_status,u.name FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=? AND u.phone=?', (str(b.get('order_id') or '').upper(), str(b.get('phone') or ''))).fetchone()
        if not o: raise Err('No order matches that number and mobile', 404)
        if o['fulfillment_status'] != 'DELIVERED': raise Err('Returns can be requested once the order is delivered.', 403)
        with tx(c):
            rid = make_return(c, o, b.get('items'), s_(b, 'reason', 500, 5, ml=True), 'RETURN', 'REQUESTED')
            notify(c, 'return', 'Return requested for %s by %s.' % (o['id'], o['name']))
        return 201, {'id': rid, 'status': 'REQUESTED'}, None
    if m == 'POST' and p == '/api/messages':
        throttle(s, 'message', 5, 3600)
        name, phone, email = s_(b, 'name', 60, 2), s_(b, 'phone', 15), s_(b, 'email', 120)
        if phone and not re.fullmatch(r'[6-9]\d{9}', phone): raise Err('Enter a valid 10-digit mobile number')
        if email and not re.fullmatch(r'\S+@\S+\.\S+', email): raise Err('Enter a valid email')
        if not phone and not email: raise Err('Add a mobile number or email so the store can reply')
        subj, body = s_(b, 'subject', 100, 3), s_(b, 'body', 2000, 10, ml=True)
        t = now()
        c.execute('INSERT INTO messages(name,phone,email,subject,body,created_at,updated_at) VALUES(?,?,?,?,?,?,?)', (name, phone or None, email or None, subj, body, t, t))
        notify(c, 'message', 'New message from %s: %s' % (name, subj))
        return 201, {'stored': True}, None
    return None


# ---------- owner endpoints ----------
def owner_extra(c, m, p, q, b, s, admin):
    mt = lambda pat: re.fullmatch(pat, p)
    if p.startswith('/api/owner/offers'):
        r_ = offers_owner(c, m, p, q, b, admin)
        if r_: return r_[0], r_[1], None
    if m == 'GET' and p == '/api/owner/dashboard': return 200, dashboard(c), None
    if m == 'GET' and p == '/api/owner/low-stock': return 200, low_stock(c), None
    if m == 'GET' and p == '/api/owner/summary':
        d = dashboard(c)
        return 200, {k: d[k] for k in ('unread_alerts', 'awaiting_payment', 'new_messages', 'pending_reviews', 'open_returns', 'low_stock')}, None
    if m == 'POST' and p == '/api/owner/uploads':
        import base64
        try: raw = base64.b64decode(b.get('data') or '', validate=True)
        except Exception: raise Err('Invalid file')
        if not raw or len(raw) > 3_000_000: raise Err('Each image must be under 3 MB')
        ext = sniff_image(raw)
        if not ext: raise Err('Images must be JPG, PNG or WebP')
        name = secrets.token_hex(12) + '.' + ext[0]
        if storage_adapter.is_configured():
            storage_adapter.upload_object('product-images', name, raw, ext[1])
        else:
            os.makedirs(UPLOAD_DIR(), exist_ok=True)
            with open(os.path.join(UPLOAD_DIR(), name), 'wb') as f: f.write(raw)
        return 201, {'url': '/uploads/products/' + name}, None
    # orders
    if m == 'GET' and p == '/api/owner/orders':
        w, a = ['1=1'], []
        if q.get('q'): w.append('(o.id%s OR u.name%s OR u.phone%s)' % (LK, LK, LK)); a += [like(q['q'])] * 3
        if q.get('status'):
            if q['status'] not in ALL_STATUSES + tuple(FULFILLMENT_LABELS): raise Err('Unknown status')
            w.append('(o.status=? OR o.fulfillment_status=?)'); a.extend((q['status'], q['status']))
        if q.get('payment'):
            if q['payment'] not in PAY_STATUSES: raise Err('Unknown payment status')
            w.append('o.payment_status=?'); a.append(q['payment'])
        if q.get('from'): w.append('o.created_at>=?'); a.append(norm_date(q['from'], False))
        if q.get('to'): w.append('o.created_at<=?'); a.append(norm_date(q['to'], True))
        cols = ('o.id,o.status,o.payment_status,o.fulfillment_status,o.expected_delivery_date,o.fulfillment_updated_at,o.total,o.coupon_code,o.payment_ref,o.created_at,u.name,u.phone,(SELECT COALESCE(SUM(qty),0) FROM order_items WHERE order_id=o.id) items,'
                '(SELECT COUNT(*) FROM payment_proofs WHERE order_id=o.id) proofs')
        sorts = {'new': 'o.created_at DESC,o.id DESC', 'old': 'o.created_at,o.id', 'high': 'o.total DESC,o.id', 'low': 'o.total,o.id'}
        return 200, paged(c, 'orders o JOIN customers u ON u.id=o.customer_id', ' AND '.join(w), a, cols, sorts, q, 'new'), None
    # customers
    if m == 'GET' and p == '/api/owner/customers':
        w, a = ['1=1'], []
        if q.get('q'): w.append('(u.name%s OR u.phone%s OR u.email%s)' % (LK, LK, LK)); a += [like(q['q'])] * 3
        cols = ('u.id,u.name,u.phone,u.email,u.created_at,(SELECT COUNT(*) FROM orders WHERE customer_id=u.id) orders,'
                '(SELECT COALESCE(SUM(total),0) FROM orders WHERE customer_id=u.id AND status IN (%s)) spent,(SELECT MAX(created_at) FROM orders WHERE customer_id=u.id) last_order' % IN_PAID)
        sorts = {'recent': 'u.id DESC', 'name': 'lower(u.name)', 'orders': 'orders DESC,u.id', 'spent': 'spent DESC,u.id'}
        return 200, paged(c, 'customers u', ' AND '.join(w), a, cols, sorts, q, 'recent'), None
    # products
    if p == '/api/owner/products' and m == 'GET': return 200, products_list(c, q), None
    if p == '/api/owner/products' and m == 'POST': return 201, save_product(c, admin, b), None
    x = mt(r'/api/owner/products/([\w-]+)')
    if x:
        pid = x.group(1)
        if m == 'GET': return 200, product_full(c, pid), None
        if m == 'DELETE': return 200, delete_product(c, admin, pid), None
        if m == 'PATCH':
            merged = {k: v for k, v in product_full(c, pid).items() if k in PRODUCT_FIELDS}
            merged['variants'] = [{k: v[k] for k in ('color', 'size', 'stock')} for v in merged['variants']]
            merged.update(b)
            return 200, save_product(c, admin, merged, pid), None
    x = mt(r'/api/owner/variants/(\d+)')
    if x and m == 'PATCH':
        st = b.get('stock')
        if not isinstance(st, int) or isinstance(st, bool) or not 0 <= st <= 100000: raise Err('Stock must be a whole number from 0 to 100000')
        with tx(c):
            r = c.execute('SELECT v.id,p.sku,v.color,v.size FROM variants v JOIN products p ON p.id=v.product_id WHERE v.id=? AND v.is_removed=0 AND p.is_deleted=0', (int(x.group(1)),)).fetchone()
            if not r: raise Err('Variant not found', 404)
            c.execute('UPDATE variants SET stock=? WHERE id=?', (st, r['id']))
            audit(c, admin, 'stock_update', '%s %s/%s = %d' % (r['sku'], r['color'], r['size'], st))
        return 200, {'id': r['id'], 'stock': st}, None
    # categories
    if p == '/api/owner/categories' and m == 'GET': return 200, categories_tree(c), None
    if p == '/api/owner/categories' and m == 'POST': code, d = category_write(c, admin, 'POST', None, b); return code, d, None
    x = mt(r'/api/owner/categories/(\d+)')
    if x and m in ('PATCH', 'DELETE'): code, d = category_write(c, admin, m, int(x.group(1)), b); return code, d, None
    # reviews
    if p == '/api/owner/reviews' and m == 'GET':
        w, a = ['1=1'], []
        if q.get('status'):
            if q['status'] not in ('PENDING', 'APPROVED', 'REJECTED'): raise Err('Unknown status')
            w.append('r.status=?'); a.append(q['status'])
        if q.get('rating'): w.append('r.rating=?'); a.append(qi(q, 'rating', 5, 1, 5))
        if q.get('q'): w.append('(r.customer_name%s OR r.body%s OR p.name%s OR p.sku%s)' % (LK, LK, LK, LK)); a += [like(q['q'])] * 4
        sorts = {'new': 'r.id DESC', 'old': 'r.id', 'high': 'r.rating DESC,r.id DESC', 'low': 'r.rating,r.id DESC'}
        return 200, paged(c, 'reviews r JOIN products p ON p.id=r.product_id', ' AND '.join(w), a, 'r.id,r.order_id,r.customer_name,r.rating,r.body,r.status,r.owner_note,r.created_at,p.name product_name,p.sku', sorts, q, 'new'), None
    x = mt(r'/api/owner/reviews/(\d+)')
    if x and m == 'PATCH':
        if b.get('status') not in ('PENDING', 'APPROVED', 'REJECTED'): raise Err('Choose Approved, Rejected or Pending')
        if not c.execute('SELECT 1 FROM reviews WHERE id=?', (int(x.group(1)),)).fetchone(): raise Err('Review not found', 404)
        c.execute('UPDATE reviews SET status=?,owner_note=COALESCE(?,owner_note) WHERE id=?', (b['status'], s_(b, 'owner_note', 300) if 'owner_note' in b else None, int(x.group(1))))
        audit(c, admin, 'review_' + b['status'].lower(), x.group(1)); return 200, {'id': int(x.group(1)), 'status': b['status']}, None
    if x and m == 'DELETE':
        if not c.execute('SELECT 1 FROM reviews WHERE id=?', (int(x.group(1)),)).fetchone(): raise Err('Review not found', 404)
        c.execute('DELETE FROM reviews WHERE id=?', (int(x.group(1)),)); audit(c, admin, 'review_delete', x.group(1)); return 200, {'deleted': True}, None
    # returns
    if p == '/api/owner/returns' and m == 'GET':
        w, a = ['1=1'], []
        if q.get('status'):
            if q['status'] not in RET_STATUSES: raise Err('Unknown status')
            w.append('r.status=?'); a.append(q['status'])
        if q.get('q'): w.append('(r.order_id%s OR u.name%s OR u.phone%s)' % (LK, LK, LK)); a += [like(q['q'])] * 3
        sorts = {'new': 'r.id DESC', 'old': 'r.id', 'high': 'r.refund_amount DESC,r.id DESC'}
        res = paged(c, 'return_requests r JOIN orders o ON o.id=r.order_id JOIN customers u ON u.id=o.customer_id', ' AND '.join(w), a,
                    'r.*,u.name,u.phone,o.total order_total,o.payment_status', sorts, q, 'new')
        for it in res['items']:
            it['items'] = json.loads(it['items'] or '[]'); it['next'] = sorted(ret_next(it))
        return 200, res, None
    if p == '/api/owner/returns' and m == 'POST':
        o = c.execute('SELECT id,status,payment_status,fulfillment_status FROM orders WHERE id=?', (str(b.get('order_id') or '').upper(),)).fetchone()
        if not o: raise Err('Order not found', 404)
        kind = b.get('kind', 'RETURN')
        if kind == 'RETURN' and o['fulfillment_status'] != 'DELIVERED': raise Err('Returns can only be logged for delivered orders')
        if kind == 'CANCELLED_ORDER' and not (o['status'] == 'CANCELLED' and o['payment_status'] == 'VERIFIED'): raise Err('A cancelled-order refund needs a cancelled order whose payment was verified')
        if kind not in ('RETURN', 'CANCELLED_ORDER'): raise Err('Unknown refund type')
        with tx(c):
            rid = make_return(c, o, b.get('items'), s_(b, 'reason', 500, 5, ml=True), kind, 'APPROVED')
            audit(c, admin, 'return_create', '#%d %s %s' % (rid, o['id'], kind))
        return 201, ret_row(c, c.execute('SELECT * FROM return_requests WHERE id=?', (rid,)).fetchone()), None
    x = mt(r'/api/owner/returns/(\d+)/status')
    if x and m == 'POST': return 200, return_update(c, admin, int(x.group(1)), b), None
    # messages
    if p == '/api/owner/messages' and m == 'GET':
        w, a = ['1=1'], []
        if q.get('status'):
            if q['status'] not in MSG_STATUSES: raise Err('Unknown status')
            w.append('status=?'); a.append(q['status'])
        if q.get('q'): w.append('(name%s OR phone%s OR email%s OR subject%s OR body%s)' % (LK, LK, LK, LK, LK)); a += [like(q['q'])] * 5
        return 200, paged(c, 'messages', ' AND '.join(w), a, '*', {'new': 'id DESC', 'old': 'id'}, q, 'new'), None
    x = mt(r'/api/owner/messages/(\d+)')
    if x and m == 'PATCH':
        mid = int(x.group(1))
        if not c.execute('SELECT 1 FROM messages WHERE id=?', (mid,)).fetchone(): raise Err('Message not found', 404)
        if 'status' in b:
            if b['status'] not in MSG_STATUSES: raise Err('Unknown status')
            c.execute('UPDATE messages SET status=?,updated_at=? WHERE id=?', (b['status'], now(), mid))
        if 'owner_reply' in b: c.execute('UPDATE messages SET owner_reply=?,updated_at=? WHERE id=?', (s_(b, 'owner_reply', 2000, ml=True), now(), mid))
        audit(c, admin, 'message_update', mid); return 200, dict(c.execute('SELECT * FROM messages WHERE id=?', (mid,)).fetchone()), None
    if x and m == 'DELETE':
        if not c.execute('SELECT 1 FROM messages WHERE id=?', (int(x.group(1)),)).fetchone(): raise Err('Message not found', 404)
        c.execute('DELETE FROM messages WHERE id=?', (int(x.group(1)),)); audit(c, admin, 'message_delete', x.group(1)); return 200, {'deleted': True}, None
    # alerts
    if p == '/api/owner/notifications' and m == 'GET':
        w, a = ['1=1'], []
        if q.get('since'): w.append('id>?'); a.append(qi(q, 'since', 0, 0, 10 ** 12))
        if q.get('unread') == '1': w.append('is_read=0')
        return 200, [dict(r) for r in c.execute('SELECT * FROM notifications WHERE %s ORDER BY id DESC LIMIT 100' % ' AND '.join(w), a)], None
    if p == '/api/owner/notifications/read' and m == 'POST':
        if isinstance(b.get('id'), int): c.execute('UPDATE notifications SET is_read=1 WHERE id=?', (b['id'],))
        else: c.execute('UPDATE notifications SET is_read=1 WHERE is_read=0')
        return 200, {'ok': True}, None
    if p == '/api/owner/audit' and m == 'GET':
        return 200, paged(c, 'audit_logs l LEFT JOIN admin_users a ON a.id=l.admin_id', '1=1', [], 'l.id,l.action,l.detail,l.at,a.username', {'new': 'l.id DESC'}, q, 'new'), None
    return None


def route(m, p, q, b, s):
    c = db()
    try:
        if m == 'GET' and p == '/api/products':
            vs = {}
            for v in c.execute('SELECT product_id,color,size,stock FROM variants WHERE is_removed=0').fetchall():
                vs.setdefault(v['product_id'], []).append({'color': v['color'], 'size': v['size'], 'stock': v['stock']})
            offs = active_offers(c)
            return 200, [{**{k: r[k] for k in ('id', 'sku', 'name', 'category', 'price', 'mrp')}, 'is_sample': bool(r['is_sample']), 'details': json.loads(r['details']), 'variants': vs.get(r['id'], []),
                          'offer': product_offer(offs, r['id'], r['category'], r['price']),
                          'combos': [{'id': o['id'], 'name': o['name']} for o in offs if o['kind'] == 'COMBO' and any(matches(g, r['id'], r['category']) for g in o['groups'])][:3]}
                         for r in c.execute('SELECT * FROM products WHERE is_active=1 AND is_deleted=0 ORDER BY id').fetchall()], None
        if m == 'POST' and p == '/api/coupons/validate':
            items, sub = load_items(c, b.get('items'), False)
            qd, op, r, d = quote(c, items, sub, b.get('code'), (b.get('phone') or '').strip() or None, strict=True)
            if not r: raise Err('Enter a coupon code')
            return 200, {'code': r['code'], 'discount': d, 'offer_discount': op['discount'], 'shipping': qd['shipping'], 'total': qd['total']}, None
        if m == 'POST' and p == '/api/quote':
            items, sub = load_items(c, b.get('items'), False)
            qd, *_ = quote(c, items, sub, b.get('coupon') or None, (b.get('phone') or '').strip() or None)
            return 200, qd, None
        if m == 'GET' and p == '/api/offers':
            nd = utcnow(); prods = [dict(r) for r in c.execute('SELECT id,category FROM products WHERE is_active=1 AND is_deleted=0 ORDER BY id')]
            return 200, {'now': iso_utc(nd), 'offers': [offer_public(o, prods) for o in active_offers(c, nd)]}, None
        if m == 'POST' and p == '/api/orders':
            return 201, place_order(b), None
        if m == 'GET' and p == '/api/orders/track':
            throttle(s, 'customer_tracking', 120, 60)
            return 200, customer_tracking_data(c, q.get('token')), None
        if m == 'POST' and p == '/api/orders/tracking/notifications/read':
            if s.headers.get('X-Requested-With') != 'good-vibes': raise Err('Blocked request', 403)
            throttle(s, 'customer_tracking_read', 60, 60)
            data = customer_tracking_data(c, b.get('token'))
            if 'id' in b:
                nid = b['id']
                if not isinstance(nid, int) or isinstance(nid, bool): raise Err('Notification ID must be a whole number')
                c.execute('UPDATE customer_order_notifications SET is_read=1 WHERE order_id=? AND id=?', (data['id'], nid))
            else:
                c.execute('UPDATE customer_order_notifications SET is_read=1 WHERE order_id=? AND is_read=0', (data['id'],))
            return 200, {'ok': True, 'unread_count': c.execute('SELECT COUNT(*) FROM customer_order_notifications WHERE order_id=? AND is_read=0', (data['id'],)).fetchone()[0]}, None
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
            name = '%s-%s.%s' % (o['id'], secrets.token_hex(8), ext[0])
            if storage_adapter.is_configured():
                storage_adapter.upload_object('payment-proofs', name, raw, ext[1])
            else:
                d = os.path.join(STORAGE_DIR, 'proofs')
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, name), 'wb') as f: f.write(raw)
            c.execute('INSERT INTO payment_proofs(order_id,file,mime,size,created_at) VALUES(?,?,?,?,?)', (o['id'], name, ext[1], len(raw), now()))
            c.execute('INSERT INTO notifications(kind,text,created_at,ref) VALUES(?,?,?,?)', ('payment_proof', 'Payment proof uploaded for %s. Check your UPI account before approving.' % o['id'], now(), o['id']))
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
            c.execute('INSERT INTO payment_events(event_id,event_type,received_at) VALUES(?,?,?) ON CONFLICT(event_id) DO NOTHING', (eid, str(b.get('event')), now()))
            return 200, {'result': res}, None
        res = public_extra(c, m, p, q, b, s)
        if res: return res
        if m == 'POST' and p == '/api/owner/login':
            return login(c, b, s)
        if not p.startswith('/api/owner/'): raise Err('Not found', 404)
        if p == '/api/owner/logout' and m == 'POST': return logout(c, s)
        a = auth(c, s, m, allow_pending=p in ('/api/owner/me', '/api/owner/change-password'))
        admin = a['id']
        if p == '/api/owner/me' and m == 'GET': return 200, {'username': a['username'], 'must_change': bool(a['must_change'])}, None
        if p == '/api/owner/change-password' and m == 'POST': return change_password(c, a, b, s)
        res = owner_extra(c, m, p, q, b, s, admin)
        if res: return res
        if p == '/api/owner/coupons' and m == 'GET':
            return 200, [coupon_row(r) for r in c.execute('SELECT * FROM coupons WHERE is_archived=0 ORDER BY id DESC')], None
        if p == '/api/owner/coupons' and m == 'POST':
            code, ty = s_(b, 'code', 20).upper(), b.get('discount_type')
            if not re.fullmatch(r'[A-Z0-9]{3,20}', code): raise Err('Code: 3 to 20 letters or digits')
            b['name'] = s_(b, 'name', 80, 1)
            if ty not in ('percent', 'fixed', 'free_shipping'): raise Err('Choose a discount type')
            v = int_field(b, 'discount_value', 1 if ty != 'free_shipping' else 0)
            if ty == 'percent' and v > 100: raise Err('Percentage must be 1 to 100')
            if c.execute('SELECT 1 FROM coupons WHERE code=?', (code,)).fetchone(): raise Err('That code already exists', 409)
            st_, en_ = norm_date(b.get('starts_at'), False), norm_date(b.get('expires_at'), True)
            if st_ and en_ and en_ < st_: raise Err('The expiry date cannot be before the start date')
            if ty == 'fixed' and v > 50_000_000: raise Err('Discount is too large')
            t = now()
            cur = c.execute('INSERT INTO coupons(name,code,discount_type,discount_value,minimum_order_amount,maximum_discount,global_usage_limit,per_customer_limit,starts_at,expires_at,is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id',
                            (b['name'].strip(), code, ty, v, int_field(b, 'minimum_order_amount'), int_field(b, 'maximum_discount'), int_field(b, 'global_usage_limit'),
                             int_field(b, 'per_customer_limit'), norm_date(b.get('starts_at'), False), norm_date(b.get('expires_at'), True), 0 if b.get('is_active') is False else 1, t, t))
            audit(c, admin, 'coupon_create', code)
            return 201, coupon_row(c.execute('SELECT * FROM coupons WHERE id=?', (cur.fetchone()['id'],)).fetchone()), None
        mt = re.fullmatch(r'/api/owner/coupons/(\d+)', p)
        if mt and m in ('PATCH', 'DELETE'):
            cid = int(mt.group(1))
            if not c.execute('SELECT 1 FROM coupons WHERE id=?', (cid,)).fetchone(): raise Err('Coupon not found', 404)
            if m == 'DELETE':
                c.execute('UPDATE coupons SET is_archived=1,is_active=0,updated_at=? WHERE id=?', (now(), cid))
                audit(c, admin, 'coupon_archive', cid)
                return 200, {'archived': True, 'note': 'Redemption history is kept.'}, None
            cur_ = c.execute('SELECT * FROM coupons WHERE id=?', (cid,)).fetchone()
            if 'discount_value' in b:
                if cur_['discount_type'] == 'free_shipping': raise Err('A free-shipping coupon has no discount value')
                if int_field(b, 'discount_value', 1) > (100 if cur_['discount_type'] == 'percent' else 50_000_000): raise Err('Percentage must be 1 to 100' if cur_['discount_type'] == 'percent' else 'Discount is too large')
            ns, ne = (norm_date(b['starts_at'], False) if 'starts_at' in b else cur_['starts_at']), (norm_date(b['expires_at'], True) if 'expires_at' in b else cur_['expires_at'])
            if ns and ne and ne < ns: raise Err('The expiry date cannot be before the start date')
            if 'name' in b: b['name'] = s_(b, 'name', 80, 1)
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
                w.append('(lower(customer_name_snapshot) LIKE lower(?) OR customer_phone_snapshot LIKE ? OR lower(coupon_code_snapshot) LIKE lower(?) OR lower(order_id) LIKE lower(?))'); a += [like(q['q']), '%' + q['q'] + '%', like(q['q']), like(q['q'])]
            if q.get('coupon'): w.append('coupon_code_snapshot=?'); a.append(q['coupon'].upper())
            if q.get('status'): w.append('redemption_status=?'); a.append(q['status'].upper())
            if q.get('from'): w.append('redeemed_at>=?'); a.append(norm_date(q['from'], False))
            if q.get('to'): w.append('redeemed_at<=?'); a.append(norm_date(q['to'], True))
            return 200, [dict(r) for r in c.execute('SELECT * FROM coupon_redemptions WHERE ' + ' AND '.join(w) + ' ORDER BY id DESC LIMIT 500', a)], None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)/proof', p)
        if mt and m == 'GET':
            import base64
            out = []
            for r in c.execute('SELECT * FROM payment_proofs WHERE order_id=? ORDER BY id', (mt.group(1),)):
                name = os.path.basename(r['file'])
                if storage_adapter.is_configured():
                    try:
                        raw = storage_adapter.read_object('payment-proofs', name)
                    except storage_adapter.StorageError as exc:
                        if exc.status == 404:
                            raise Err('Payment proof file is missing', 404)
                        raise
                else:
                    with open(os.path.join(STORAGE_DIR, 'proofs', name), 'rb') as f:
                        raw = f.read()
                out.append({'mime': r['mime'], 'at': r['created_at'], 'data': base64.b64encode(raw).decode()})
            return 200, out, None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)', p)
        if mt and m == 'GET':
            o = c.execute('SELECT o.*,u.name,u.phone,u.email FROM orders o JOIN customers u ON u.id=o.customer_id WHERE o.id=?', (mt.group(1),)).fetchone()
            if not o: raise Err('Order not found', 404)
            d = dict(o); d['address'] = json.loads(o['address'])
            d.pop('tracking_token', None)
            next_states = FULFILLMENT_TRANSITIONS.get(o['fulfillment_status'], set())
            d['fulfillment_next'] = [state for state in FULFILLMENT_ACTION_ORDER if state in next_states]
            d['items'] = [dict(r) for r in c.execute('SELECT * FROM order_items WHERE order_id=?', (o['id'],))]
            d['history'] = [dict(r) for r in c.execute('SELECT h.status,h.note,h.at,a.username by_user FROM order_history h LEFT JOIN admin_users a ON a.id=h.admin_id WHERE h.order_id=?', (o['id'],))]
            d['history'] += [dict(r) for r in c.execute("SELECT h.status,h.note,h.at,a.username by_user FROM order_tracking_history h LEFT JOIN admin_users a ON a.id=h.admin_id WHERE h.order_id=? AND h.event='status'", (o['id'],))]
            d['history'].sort(key=lambda h: h['at'])
            rd = c.execute('SELECT * FROM coupon_redemptions WHERE order_id=?', (o['id'],)).fetchone()
            d['redemption'] = dict(rd) if rd else None
            d['offers'] = [dict(r) for r in c.execute('SELECT offer_name,kind,times,discount FROM order_offers WHERE order_id=?', (o['id'],))]
            d['proofs'] = c.execute('SELECT COUNT(*) FROM payment_proofs WHERE order_id=?', (o['id'],)).fetchone()[0]
            d['returns'] = [ret_row(c, r) for r in c.execute('SELECT * FROM return_requests WHERE order_id=? ORDER BY id', (o['id'],))]
            return 200, d, None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)/status', p)
        if mt and m == 'POST':
            note = b.get('note') or ''
            if not isinstance(note, str): raise Err('Note must be text')
            if b.get('status') in ('CANCELLED', 'PAYMENT_REJECTED') and len(note.strip()) < 3: raise Err('Please give a reason (at least 3 characters)')
            set_status(c, mt.group(1), b.get('status'), admin, note.strip())
            return 200, summary(c, mt.group(1)), None
        mt = re.fullmatch(r'/api/owner/orders/([\w-]+)/fulfillment', p)
        if mt and m == 'POST':
            throttle(s, 'order_fulfillment', 60, 60)
            return 200, update_fulfillment(c, mt.group(1), admin, b), None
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
                if k == 'low_stock_threshold' and not re.fullmatch(r'\d{1,4}', v): raise Err('Low-stock level must be a whole number from 0 to 9999')
                if k == 'email' and v and not re.fullmatch(r'\S+@\S+\.\S+', v): raise Err('Enter a valid email address')
                if k == 'phone' and v and not re.fullmatch(r'[0-9+() -]{6,20}', v): raise Err('Phone: digits, spaces, + ( ) and - only')
                if k == 'map_url' and v and not v.startswith('https://'): raise Err('The map link must start with https://')
                if k == 'store_name' and v and len(v) < 2: raise Err('The store name needs at least 2 characters')
                if len(v) > 2000: raise Err(k + ' is too long')
                c.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v))
            audit(c, admin, 'settings_update', ','.join(b))
            return 200, {r['key']: r['value'] for r in c.execute('SELECT * FROM settings')}, None
        if p == '/api/owner/campaigns' and m == 'GET':
            return 200, [dict(r) for r in c.execute('SELECT * FROM campaigns ORDER BY id DESC')], None
        if p == '/api/owner/campaigns' and m == 'POST':
            b['title'] = s_(b, 'title', 100, 1); b['description'] = s_(b, 'description', 500, ml=True); b['discount_text'] = s_(b, 'discount_text', 100)
            if b.get('position') not in (None, 'home_top'): raise Err('Unknown banner position')
            st, en = check_dates(b)
            cur = c.execute('INSERT INTO campaigns(title,description,banner_image,discount_text,position,starts_at,ends_at,is_active,created_at) VALUES(?,?,?,?,?,?,?,?,?) RETURNING id',
                            (b['title'].strip(), (b.get('description') or '')[:500], check_banner(b.get('banner_image')), (b.get('discount_text') or '')[:100], b.get('position') or 'home_top', st, en, 0 if b.get('is_active') is False else 1, now()))
            audit(c, admin, 'campaign_create', b['title'])
            return 201, dict(c.execute('SELECT * FROM campaigns WHERE id=?', (cur.fetchone()['id'],)).fetchone()), None
        mt = re.fullmatch(r'/api/owner/campaigns/(\d+)', p)
        if mt and m in ('PATCH', 'DELETE'):
            cid = int(mt.group(1))
            if not c.execute('SELECT 1 FROM campaigns WHERE id=?', (cid,)).fetchone(): raise Err('Campaign not found', 404)
            if m == 'DELETE':
                c.execute('DELETE FROM campaigns WHERE id=?', (cid,)); audit(c, admin, 'campaign_delete', cid); return 200, {'deleted': True}, None
            if 'is_active' in b:
                if not isinstance(b['is_active'], bool): raise Err('is_active must be true or false')
                c.execute('UPDATE campaigns SET is_active=? WHERE id=?', (1 if b['is_active'] else 0, cid))
            if 'title' in b: c.execute('UPDATE campaigns SET title=? WHERE id=?', (s_(b, 'title', 100, 1), cid))
            if 'description' in b: c.execute('UPDATE campaigns SET description=? WHERE id=?', (s_(b, 'description', 500, ml=True), cid))
            if 'discount_text' in b: c.execute('UPDATE campaigns SET discount_text=? WHERE id=?', (s_(b, 'discount_text', 100), cid))
            if 'banner_image' in b: c.execute('UPDATE campaigns SET banner_image=? WHERE id=?', (check_banner(b['banner_image']), cid))
            if 'starts_at' in b or 'ends_at' in b:
                st, en = check_dates({**dict(c.execute('SELECT substr(starts_at,1,10) starts_at, substr(ends_at,1,10) ends_at FROM campaigns WHERE id=?', (cid,)).fetchone()), **b})
                c.execute('UPDATE campaigns SET starts_at=?,ends_at=? WHERE id=?', (st, en, cid))
            audit(c, admin, 'campaign_update', cid)
            return 200, dict(c.execute('SELECT * FROM campaigns WHERE id=?', (cid,)).fetchone()), None
        raise Err('Not found', 404)
    finally:
        c.close()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, obj, hdr=None):
        b = json.dumps(obj, default=lambda value: float(value) if isinstance(value, Decimal) else (_ for _ in ()).throw(TypeError('Object of type %s is not JSON serializable' % type(value).__name__))).encode()
        self.send_response(code)
        for k, v in {'Content-Type': 'application/json', 'Content-Length': str(len(b)), 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store', **({'Strict-Transport-Security': 'max-age=31536000; includeSubDomains'} if SECURE_COOKIE else {}), **(hdr or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(b)

    def send_file(self, path, ctype, csp=None, cache='no-cache', extra=None):
        try:
            with open(path, 'rb') as fh: data = fh.read()
        except OSError:
            return self.reply(404, {'error': 'Not found'})
        return self.send_bytes(data, ctype, csp, cache, extra)

    def send_bytes(self, data, ctype, csp=None, cache='no-cache', extra=None):
        self.send_response(200)
        hdr = {'Content-Type': ctype, 'Content-Length': str(len(data)), 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin', 'Cache-Control': cache,
               **({'Content-Security-Policy': csp} if csp else {}), **({'Strict-Transport-Security': 'max-age=31536000; includeSubDomains'} if SECURE_COOKIE else {}), **(extra or {})}
        for k, v in hdr.items(): self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(data)

    def redirect(self, where):
        self.send_response(302)
        for k, v in {'Location': where, 'Content-Length': '0', 'Cache-Control': 'no-store'}.items(): self.send_header(k, v)
        self.end_headers()

    def owner_ok(self):
        c = db()
        try:
            r = session_row(c, self)
            return bool(r) and not r['must_change']
        finally:
            c.close()

    def static(self, p):
        if p in ('/owner', '/owner/'): return self.redirect('/owner/dashboard')
        if p in ('/track', '/tracking.js', '/tracking.css', '/my-orders', '/my-orders.js', '/my-orders.css'):
            f = STATIC[p]
            return self.send_file(os.path.join(WEB, f[0]), f[1], TRACK_CSP, 'no-store', {'Referrer-Policy': 'no-referrer'})
        if p in OWNER_STATIC:  # owner-only pages and scripts: no valid session, no file
            if not self.owner_ok():
                return self.redirect('/owner-login') if p == '/owner/dashboard' else self.reply(401, {'error': 'Sign in required'})
            f = OWNER_STATIC[p]
            return self.send_file(os.path.join(WEB, f[0]), f[1], OWNER_CSP, 'no-store')
        mt = re.fullmatch(r'/uploads/products/([A-Za-z0-9]{8,40}\.(jpg|png|webp))', p)
        if mt:
            ct = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}[mt.group(2)]
            if storage_adapter.is_configured():
                try:
                    data = storage_adapter.read_object('product-images', mt.group(1))
                except storage_adapter.StorageError as exc:
                    if exc.status == 404:
                        return self.reply(404, {'error': 'Not found'})
                    raise
                return self.send_bytes(data, ct, None, 'public, max-age=86400')
            return self.send_file(os.path.join(UPLOAD_DIR(), mt.group(1)), ct, None, 'public, max-age=86400')
        f = STATIC.get(p)
        if not f: return self.reply(404, {'error': 'Not found'})
        if p in OWNER_PAGES: return self.send_file(os.path.join(WEB, f[0]), f[1], OWNER_CSP, 'no-store')
        return self.send_file(os.path.join(WEB, f[0]), f[1], CSP)

    def go(self, m):
        u = urlparse(self.path)
        if m in ('GET', 'HEAD') and u.path == '/healthz': return self.reply(200, {'ok': True})
        if m in ('GET', 'HEAD') and not u.path.startswith('/api/'): return self.static(u.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}; body = {}
        try: n = int(self.headers.get('Content-Length') or 0)
        except ValueError: return self.reply(400, {'error': 'Bad request'})
        if n < 0: return self.reply(400, {'error': 'Bad request'})
        if n > 6_000_000: return self.reply(413, {'error': 'Request too large'})
        if n:
            self._raw = self.rfile.read(n)
            try: body = json.loads(self._raw)
            except ValueError: return self.reply(400, {'error': 'Invalid JSON'})
            if not isinstance(body, dict): return self.reply(400, {'error': 'Invalid JSON'})
        try: code, obj, h = route(m, u.path, q, body, self)
        except Err as e: code, obj, h = e.code, {'error': e.msg, **e.extra}, None
        except sqlite3.IntegrityError:
            code, obj, h = 409, {'error': 'The request conflicts with existing data.'}, None
        except storage_adapter.StorageError as e:
            sys.stderr.write('storage error: status=%s\n' % e.status)
            code, obj, h = 503, {'error': 'File storage is temporarily unavailable.'}, None
        except Exception as e:
            sys.stderr.write('server error: %s\n' % type(e).__name__)
            code, obj, h = 500, {'error': 'Server error'}, None
        self.reply(code, obj, h)

    def do_GET(self): self.go('GET')
    def do_HEAD(self): self.go('HEAD')
    def do_POST(self): self.go('POST')
    def do_PATCH(self): self.go('PATCH')
    def do_DELETE(self): self.go('DELETE')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'create-owner':
        init(); pw = getpass.getpass('Choose owner password (10+ characters): ')
        try: create_admin(sys.argv[2], pw, must_change=False); print('Owner created.')
        except Err as e: sys.exit(e.msg)
        except sqlite3.IntegrityError: sys.exit('That username already exists.')
    else:
        init()
        # Render does not run the Vercel startup preflight. Ensure the two
        # required buckets exist before serving uploads or payment proofs.
        if storage_adapter.is_configured():
            storage_adapter.ensure_bucket('product-images', public=True, create=True)
            storage_adapter.ensure_bucket('payment-proofs', public=False, create=True)
        port = int(os.environ.get('PORT') or os.environ.get('GV_PORT', 8000)); host = os.environ.get('GV_HOST', '127.0.0.1')
        sweep_uploads()
        if bootstrap_admin(): print('Initial owner account created from GV_BOOTSTRAP_* (a password change is required at first login). Remove those variables now.')
        print('GOOD VIBES on http://%s:%d (database: %s)' % (host, port, DB_PATH))
        ThreadingHTTPServer((host, port), H).serve_forever()
