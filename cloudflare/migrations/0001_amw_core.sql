PRAGMA foreign_keys = ON;

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE transaction_assertions (
    operation_id TEXT PRIMARY KEY,
    passed INTEGER NOT NULL CONSTRAINT transaction_assertions_passed CHECK (passed = 1)
) STRICT;

CREATE TABLE admin_users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    username_norm TEXT NOT NULL UNIQUE,
    salt TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    must_change INTEGER NOT NULL DEFAULT 0 CHECK (must_change IN (0, 1)),
    pw_changed_at TEXT
) STRICT;

CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    admin_id INTEGER NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
) STRICT;
CREATE INDEX sessions_expiry ON sessions(expires_at);

CREATE TABLE login_rate_limits (
    key TEXT PRIMARY KEY,
    window_start INTEGER NOT NULL,
    failures INTEGER NOT NULL CHECK (failures >= 0)
) STRICT;

CREATE TABLE request_rate_limits (
    key TEXT PRIMARY KEY,
    window_start INTEGER NOT NULL,
    hits INTEGER NOT NULL CHECK (hits >= 0)
) STRICT;

CREATE TABLE categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id)
) STRICT;
CREATE UNIQUE INDEX categories_name_parent_ci
    ON categories(lower(name), coalesce(parent_id, 0));

CREATE TABLE products (
    id TEXT PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    mrp INTEGER NOT NULL CHECK (mrp >= price),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    is_sample INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0, 1)),
    details TEXT NOT NULL DEFAULT '{}',
    is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1))
) STRICT;

CREATE TABLE variants (
    id INTEGER PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products(id),
    color TEXT NOT NULL,
    size TEXT NOT NULL,
    stock INTEGER NOT NULL CONSTRAINT variants_stock_nonnegative CHECK (stock >= 0),
    is_removed INTEGER NOT NULL DEFAULT 0 CHECK (is_removed IN (0, 1)),
    UNIQUE (product_id, color, size)
) STRICT;
CREATE INDEX variants_product ON variants(product_id);

CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    email TEXT,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE coupons (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    discount_type TEXT NOT NULL CHECK (discount_type IN ('percent', 'fixed', 'free_shipping')),
    discount_value INTEGER NOT NULL DEFAULT 0 CHECK (discount_value >= 0),
    minimum_order_amount INTEGER NOT NULL DEFAULT 0 CHECK (minimum_order_amount >= 0),
    maximum_discount INTEGER NOT NULL DEFAULT 0 CHECK (maximum_discount >= 0),
    global_usage_limit INTEGER NOT NULL DEFAULT 0 CHECK (global_usage_limit >= 0),
    usage_count INTEGER NOT NULL DEFAULT 0 CHECK (usage_count >= 0),
    per_customer_limit INTEGER NOT NULL DEFAULT 0 CHECK (per_customer_limit >= 0),
    starts_at TEXT,
    expires_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE orders (
    id TEXT PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL,
    payment_status TEXT NOT NULL,
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    discount INTEGER NOT NULL CHECK (discount >= 0),
    shipping INTEGER NOT NULL CHECK (shipping >= 0),
    total INTEGER NOT NULL CHECK (total >= 0),
    coupon_code TEXT,
    address TEXT NOT NULL,
    payment_ref TEXT,
    idem_key TEXT UNIQUE,
    created_at TEXT NOT NULL,
    payment_verified_by TEXT,
    payment_verified_at TEXT,
    offer_discount INTEGER NOT NULL DEFAULT 0 CHECK (offer_discount >= 0),
    tracking_token TEXT NOT NULL UNIQUE,
    fulfillment_status TEXT NOT NULL DEFAULT 'ORDER_PLACED',
    expected_delivery_date TEXT,
    delivery_note TEXT,
    courier_tracking_number TEXT,
    fulfillment_updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX orders_customer ON orders(customer_id);
CREATE INDEX orders_created ON orders(created_at, id);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    product_id TEXT NOT NULL REFERENCES products(id),
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    size TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_price INTEGER NOT NULL CHECK (unit_price > 0)
) STRICT;
CREATE INDEX order_items_order ON order_items(order_id, id);

CREATE TABLE coupon_redemptions (
    id INTEGER PRIMARY KEY,
    coupon_id INTEGER NOT NULL REFERENCES coupons(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(id),
    coupon_code_snapshot TEXT NOT NULL,
    coupon_name_snapshot TEXT NOT NULL,
    customer_name_snapshot TEXT NOT NULL,
    customer_phone_snapshot TEXT NOT NULL,
    customer_email_snapshot TEXT,
    original_order_amount INTEGER NOT NULL,
    discount_amount INTEGER NOT NULL,
    final_order_amount INTEGER NOT NULL,
    redemption_status TEXT NOT NULL CHECK (redemption_status IN ('ACTIVE', 'RELEASED')),
    redeemed_at TEXT NOT NULL
) STRICT;
CREATE INDEX coupon_redemptions_customer ON coupon_redemptions(coupon_id, customer_id, redemption_status);

CREATE TRIGGER coupon_redemption_guard
BEFORE INSERT ON coupon_redemptions
WHEN NEW.redemption_status = 'ACTIVE'
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM coupons c
        WHERE c.id = NEW.coupon_id
          AND c.is_active = 1
          AND c.is_archived = 0
          AND (c.global_usage_limit = 0 OR c.usage_count < c.global_usage_limit)
          AND (c.starts_at IS NULL OR julianday(c.starts_at) <= julianday('now'))
          AND (c.expires_at IS NULL OR julianday(c.expires_at) >= julianday('now'))
    ) THEN RAISE(ABORT, 'coupon_unavailable') END;
    SELECT CASE WHEN (
        SELECT c.per_customer_limit FROM coupons c WHERE c.id = NEW.coupon_id
    ) > 0 AND (
        SELECT count(*) FROM coupon_redemptions r
        WHERE r.coupon_id = NEW.coupon_id
          AND r.customer_id = NEW.customer_id
          AND r.redemption_status = 'ACTIVE'
    ) >= (
        SELECT c.per_customer_limit FROM coupons c WHERE c.id = NEW.coupon_id
    ) THEN RAISE(ABORT, 'coupon_customer_limit') END;
END;

CREATE TABLE order_history (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    status TEXT NOT NULL,
    note TEXT,
    at TEXT NOT NULL,
    admin_id INTEGER REFERENCES admin_users(id)
) STRICT;

CREATE TABLE order_tracking_history (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    status TEXT NOT NULL,
    event TEXT NOT NULL,
    note TEXT,
    at TEXT NOT NULL,
    admin_id INTEGER REFERENCES admin_users(id)
) STRICT;

CREATE TABLE customer_order_notifications (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX customer_order_notifications_order ON customer_order_notifications(order_id, id);

CREATE TABLE notifications (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL,
    ref TEXT
) STRICT;

CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY,
    admin_id INTEGER REFERENCES admin_users(id),
    action TEXT NOT NULL,
    detail TEXT,
    at TEXT NOT NULL
) STRICT;

CREATE TABLE payments (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    provider TEXT NOT NULL,
    provider_order_id TEXT UNIQUE,
    provider_payment_id TEXT,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE payment_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    received_at TEXT NOT NULL
) STRICT;

CREATE TABLE campaigns (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT,
    banner_image TEXT,
    discount_text TEXT,
    position TEXT NOT NULL DEFAULT 'home_top',
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE payment_proofs (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    file TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL CHECK (size > 0),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products(id),
    order_id TEXT REFERENCES orders(id),
    customer_name TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    owner_note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (order_id, product_id)
) STRICT;

CREATE TABLE return_requests (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    kind TEXT NOT NULL DEFAULT 'RETURN',
    items TEXT NOT NULL DEFAULT '[]',
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    refund_amount INTEGER NOT NULL DEFAULT 0,
    refund_method TEXT,
    refund_ref TEXT,
    restocked INTEGER NOT NULL DEFAULT 0 CHECK (restocked IN (0, 1)),
    owner_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT,
    email TEXT,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'NEW',
    owner_reply TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE offers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('PRODUCT', 'COMBO')),
    discount_type TEXT NOT NULL CHECK (discount_type IN ('percent', 'fixed', 'bundle_price', 'cheapest_free')),
    discount_value INTEGER NOT NULL CHECK (discount_value >= 0),
    scope TEXT NOT NULL DEFAULT '{}',
    rules TEXT NOT NULL DEFAULT '[]',
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    is_paused INTEGER NOT NULL DEFAULT 0 CHECK (is_paused IN (0, 1)),
    ended_at TEXT,
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    max_uses INTEGER NOT NULL DEFAULT 0 CHECK (max_uses >= 0),
    used_count INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    allow_coupon INTEGER NOT NULL DEFAULT 1 CHECK (allow_coupon IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE order_offers (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    offer_id INTEGER NOT NULL REFERENCES offers(id),
    offer_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    times INTEGER NOT NULL,
    discount INTEGER NOT NULL,
    UNIQUE (order_id, offer_id)
) STRICT;

CREATE TRIGGER order_offer_usage_guard
BEFORE INSERT ON order_offers
WHEN NEW.times > 0
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM offers o
        WHERE o.id = NEW.offer_id
          AND o.is_archived = 0
          AND o.is_paused = 0
          AND o.ended_at IS NULL
          AND julianday(o.starts_at) <= julianday('now')
          AND julianday(o.ends_at) > julianday('now')
          AND (o.max_uses = 0 OR o.used_count + NEW.times <= o.max_uses)
    ) THEN RAISE(ABORT, 'offer_unavailable') END;
END;
