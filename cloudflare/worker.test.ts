import { SELF } from "cloudflare:test";
import { beforeEach, describe, expect, it } from "vitest";
import { passwordHash, validateNewPassword } from "./auth.ts";
import { env } from "cloudflare:workers";

const now = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
const password = "Store-Owner-Strong8";
const salt = "0123456789abcdef0123456789abcdef";

async function request(
  method: string,
  path: string,
  body?: Record<string, unknown>,
  cookie?: string
): Promise<Response> {
  const headers = new Headers({
    Origin: "https://good-vibes.test",
    "X-Requested-With": "good-vibes"
  });
  if (body) headers.set("Content-Type", "application/json");
  if (cookie) headers.set("Cookie", cookie);
  return SELF.fetch(new Request(`https://good-vibes.test${path}`, {
    method,
    headers,
    ...(body ? { body: JSON.stringify(body) } : {})
  }));
}

async function addProduct(stock = 5): Promise<void> {
  await env.DB.batch([
    env.DB.prepare("INSERT INTO categories(id, name) VALUES(1, 'Tees')"),
    env.DB.prepare(
      `INSERT INTO products(id, sku, name, category, price, mrp, is_active, is_sample, details, is_deleted)
       VALUES('p-shirt', 'SKU-SHIRT', 'Test Shirt', 'Tees', 10000, 15000, 1, 0, '{}', 0)`
    ),
    env.DB.prepare(
      `INSERT INTO variants(id, product_id, color, size, stock)
       VALUES(1, 'p-shirt', 'Navy', 'M', ?)`
    ).bind(stock)
  ]);
}

async function addOwner(): Promise<void> {
  await env.DB.prepare(
    `INSERT INTO admin_users(id, username, username_norm, salt, pw_hash, created_at, must_change)
     VALUES(1, 'store-owner', 'store-owner', ?, ?, ?, 0)`
  ).bind(salt, await passwordHash(password, salt), now()).run();
}

async function login(): Promise<string> {
  const response = await request("POST", "/api/owner/login", { username: "store-owner", password });
  expect(response.status).toBe(200);
  const cookie = response.headers.get("Set-Cookie")?.split(";")[0];
  if (!cookie) throw new Error("Owner login did not set a session cookie");
  return cookie;
}

async function checkout(phone: string, coupon?: string): Promise<Response> {
  return request("POST", "/api/orders", {
    items: [{ product_id: "p-shirt", color: "Navy", size: "M", qty: 1 }],
    customer: { name: "Test Customer", phone },
    address: { line1: "12 Example Road", city: "Mumbai", state: "Maharashtra", pin: "400001" },
    ...(coupon ? { coupon } : {})
  });
}

const tables = [
  "payment_events", "payments", "payment_proofs", "return_requests", "reviews", "messages",
  "order_offers", "coupon_redemptions", "order_items", "order_tracking_history",
  "customer_order_notifications", "order_history", "orders", "sessions", "login_rate_limits",
  "request_rate_limits", "audit_logs", "notifications", "offers", "campaigns", "coupons",
  "variants", "products", "categories", "customers", "settings", "admin_users", "transaction_assertions"
];

beforeEach(async () => {
  await env.DB.batch(tables.map((table) => env.DB.prepare(`DELETE FROM ${table}`)));
});

describe("GOOD VIBES Worker", () => {
  it("serves health and the public product API", async () => {
    const health = await request("GET", "/healthz");
    expect(health.status).toBe(200);
    expect(await health.json()).toEqual({ ok: true });

    await addProduct();
    const products = await request("GET", "/api/products");
    expect(products.status).toBe(200);
    expect(await products.json()).toMatchObject([{ id: "p-shirt", sku: "SKU-SHIRT" }]);
  });

  it("preserves PBKDF2 owner login and enforces the original password policy", async () => {
    await addOwner();
    const cookie = await login();
    const dashboard = await request("GET", "/api/owner/dashboard", undefined, cookie);
    expect(dashboard.status).toBe(200);

    expect(() => validateNewPassword("short7", "store-owner", password)).toThrow(/at least 12/);
    expect(() => validateNewPassword("StoreOwner-Better8", "store-owner", password)).toThrow(/brand name|login ID/);
    expect(() => validateNewPassword("alllowercaseword", "store-owner", password)).toThrow(/two kinds/);
    expect(() => validateNewPassword("Strong-Change-89", "store-owner", password)).not.toThrow();

    const changed = await request("POST", "/api/owner/change-password", {
      current: password,
      new: "Strong-Change-89"
    }, cookie);
    expect(changed.status).toBe(200);
    const renewedCookie = changed.headers.get("Set-Cookie")?.split(";")[0];
    expect(renewedCookie).toBeTruthy();
    const me = await request("GET", "/api/owner/me", undefined, renewedCookie);
    expect(me.status).toBe(200);
    expect(await me.json()).toMatchObject({ username: "store-owner", must_change: false });
  });

  it("supports owner offer create and edit with the one-rupee price floor", async () => {
    await addOwner();
    await addProduct();
    const cookie = await login();
    const starts = new Date(Date.now() - 60_000).toISOString();
    const ends = new Date(Date.now() + 60 * 60_000).toISOString();
    const created = await request("POST", "/api/owner/offers", {
      name: "Shirt Festival",
      description: "",
      kind: "PRODUCT",
      discount_type: "fixed",
      discount_value: 20_000,
      scope: { products: ["p-shirt"], categories: [] },
      starts_at: starts,
      ends_at: ends,
      max_uses: 0,
      allow_coupon: true
    }, cookie);
    expect(created.status).toBe(201);
    const offer = await created.json() as { id: number; status: string; groups: unknown[]; orders: number };
    expect(offer).toMatchObject({ status: "ACTIVE", groups: [], orders: 0 });

    const edit = await request("PATCH", `/api/owner/offers/${offer.id}`, {
      name: "Shirt Week",
      discount_value: 30_000
    }, cookie);
    expect(edit.status).toBe(200);

    const products = await request("GET", "/api/products");
    expect(await products.json()).toMatchObject([{ offer: { price: 100 } }]);
  });

  it("keeps coupon redemption and inventory changes atomic under concurrent checkout", async () => {
    await addProduct(2);
    await env.DB.prepare(
      `INSERT INTO coupons(name, code, discount_type, discount_value, global_usage_limit, per_customer_limit,
       is_active, created_at, updated_at)
       VALUES('One use', 'ONEUSE', 'percent', 10, 1, 0, 1, ?, ?)`
    ).bind(now(), now()).run();

    const results = await Promise.all([
      checkout("9876543210", "ONEUSE"),
      checkout("9876543211", "ONEUSE")
    ]);
    expect(results.filter((response) => response.status === 201)).toHaveLength(1);
    expect(results.every((response) => [201, 400, 409].includes(response.status))).toBe(true);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM orders").first<{ n: number }>())
      .toMatchObject({ n: 1 });
    expect(await env.DB.prepare("SELECT usage_count FROM coupons WHERE code = 'ONEUSE'").first<{ usage_count: number }>())
      .toMatchObject({ usage_count: 1 });
    expect(await env.DB.prepare("SELECT stock FROM variants WHERE id = 1").first<{ stock: number }>())
      .toMatchObject({ stock: 1 });
  });

  it("cancels fulfillment atomically, rejects invalid dates, and releases stock and coupons once", async () => {
    await addOwner();
    await addProduct(1);
    await env.DB.prepare(
      `INSERT INTO coupons(name, code, discount_type, discount_value, global_usage_limit, per_customer_limit,
       is_active, created_at, updated_at)
       VALUES('One use', 'ONEUSE', 'percent', 10, 1, 0, 1, ?, ?)`
    ).bind(now(), now()).run();
    const cookie = await login();
    const created = await checkout("9876543210", "ONEUSE");
    expect(created.status).toBe(201);
    const { id } = await created.json() as { id: string };
    const path = `/api/owner/orders/${id}/fulfillment`;

    const deliveryDate = await request("POST", path, { expected_delivery_date: "2027-02-28" }, cookie);
    expect(deliveryDate.status).toBe(200);
    expect(await env.DB.prepare("SELECT expected_delivery_date FROM orders WHERE id = ?")
      .bind(id).first<{ expected_delivery_date: string }>()).toMatchObject({ expected_delivery_date: "2027-02-28" });
    expect(await env.DB.prepare("SELECT count(*) AS n FROM order_tracking_history WHERE order_id = ? AND event = 'delivery_date'")
      .bind(id).first<{ n: number }>()).toMatchObject({ n: 1 });
    expect(await env.DB.prepare("SELECT count(*) AS n FROM customer_order_notifications WHERE order_id = ? AND kind = 'delivery_date'")
      .bind(id).first<{ n: number }>()).toMatchObject({ n: 1 });

    const invalid = await request("POST", path, {
      status: "CANCELLED",
      reason: "Customer requested cancellation",
      expected_delivery_date: "2027-02-31"
    }, cookie);
    expect(invalid.status).toBe(400);
    expect(await env.DB.prepare("SELECT status FROM orders WHERE id = ?").bind(id).first<{ status: string }>())
      .toMatchObject({ status: "PAYMENT_PENDING" });
    expect(await env.DB.prepare("SELECT expected_delivery_date FROM orders WHERE id = ?")
      .bind(id).first<{ expected_delivery_date: string }>()).toMatchObject({ expected_delivery_date: "2027-02-28" });
    expect(await env.DB.prepare("SELECT stock FROM variants WHERE id = 1").first<{ stock: number }>())
      .toMatchObject({ stock: 0 });
    expect(await env.DB.prepare("SELECT usage_count FROM coupons WHERE code = 'ONEUSE'").first<{ usage_count: number }>())
      .toMatchObject({ usage_count: 1 });

    const results = await Promise.all([
      request("POST", path, { status: "CANCELLED", reason: "Customer requested cancellation" }, cookie),
      request("POST", path, { status: "CANCELLED", reason: "Customer requested cancellation" }, cookie)
    ]);
    expect(results.filter((response) => response.status === 200)).toHaveLength(1);
    expect(results.filter((response) => response.status === 409)).toHaveLength(1);
    expect(await env.DB.prepare("SELECT status, fulfillment_status FROM orders WHERE id = ?").bind(id).first())
      .toMatchObject({ status: "CANCELLED", fulfillment_status: "CANCELLED" });
    expect(await env.DB.prepare("SELECT stock FROM variants WHERE id = 1").first<{ stock: number }>())
      .toMatchObject({ stock: 1 });
    expect(await env.DB.prepare("SELECT usage_count FROM coupons WHERE code = 'ONEUSE'").first<{ usage_count: number }>())
      .toMatchObject({ usage_count: 0 });
    expect(await env.DB.prepare("SELECT count(*) AS n FROM order_history WHERE order_id = ? AND status = 'CANCELLED'")
      .bind(id).first<{ n: number }>()).toMatchObject({ n: 1 });
    expect(await env.DB.prepare("SELECT count(*) AS n FROM transaction_assertions").first<{ n: number }>())
      .toMatchObject({ n: 0 });
  });

  it("rolls back oversold inventory and keeps payment proof access private", async () => {
    await addProduct(1);
    const results = await Promise.all([checkout("9876543210"), checkout("9876543211")]);
    expect(results.map((response) => response.status).sort()).toEqual([201, 409]);

    const createdIndex = results.findIndex((response) => response.status === 201);
    const created = results[createdIndex];
    if (!created) throw new Error("Checkout did not create an order");
    const order = await created.json() as { id: string };
    const proof = await request("POST", `/api/orders/${order.id}/proof`, {
      phone: createdIndex === 0 ? "9876543210" : "9876543211",
      data: "aGVsbG8="
    });
    expect(proof.status).toBe(503);

    const privateProofs = await request("GET", `/api/owner/orders/${order.id}/proof`);
    expect(privateProofs.status).toBe(401);
    expect(await env.DB.prepare("SELECT stock FROM variants WHERE id = 1").first<{ stock: number }>())
      .toMatchObject({ stock: 0 });
  });
});
