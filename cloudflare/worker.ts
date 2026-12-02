import {
  changeOwnerPassword,
  clearLoginFailures,
  createSession,
  currentOwner,
  findOwner,
  loginFailures,
  normalizeUsername,
  passwordHash,
  recordLoginFailure,
  requireOwner,
  sessionCookie,
  sessionToken,
  verifyPassword,
  type OwnerSession
} from "./auth.ts";
import {
  all,
  errorResponse,
  first,
  hex,
  hmacSha256,
  HttpError,
  intValue,
  isObject,
  isoNow,
  jsonResponse,
  randomHex,
  randomToken,
  readJson,
  requestKey,
  run,
  safeJson,
  sameOriginMutation,
  takeRateLimit,
  textValue,
  type DbRow,
  type Env,
  type JsonObject
} from "./http.ts";
import {
  couponList,
  loadCart,
  productsWithVariants,
  publicOffers,
  quoteCart,
  validateCouponRequest,
  type CartLine
} from "./pricing.ts";

const OWNER_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'";
const TRACK_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'";
const PUBLIC_CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'";
const VALID_STATUSES = [
  "PAYMENT_PENDING", "PAYMENT_REJECTED", "CANCELLED", "PAID",
  "CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED"
] as const;
const PAID_STATUSES = [
  "PAID", "CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED"
] as const;
const STATUS_TRANSITIONS: Record<string, readonly string[]> = {
  PAYMENT_PENDING: ["PAID", "PAYMENT_REJECTED", "CANCELLED"],
  PAID: ["CONFIRMED", "CANCELLED"],
  CONFIRMED: ["PROCESSING", "CANCELLED"],
  PROCESSING: ["PACKED", "CANCELLED"],
  PACKED: ["SHIPPED", "CANCELLED"],
  SHIPPED: ["OUT_FOR_DELIVERY", "DELIVERED"],
  OUT_FOR_DELIVERY: ["DELIVERED"]
};
const FULFILLMENT_MAP: Record<string, string> = {
  CONFIRMED: "ACCEPTED",
  PROCESSING: "PROCESSING",
  PACKED: "PACKED",
  SHIPPED: "SHIPPED",
  OUT_FOR_DELIVERY: "OUT_FOR_DELIVERY",
  DELIVERED: "DELIVERED",
  CANCELLED: "CANCELLED",
  PAYMENT_REJECTED: "REJECTED"
};
const FULFILLMENT_TRANSITIONS: Record<string, readonly string[]> = {
  ORDER_PLACED: ["ACCEPTED", "REJECTED", "CANCELLED"],
  ACCEPTED: ["PROCESSING", "REJECTED", "CANCELLED"],
  PROCESSING: ["PACKED", "REJECTED", "CANCELLED"],
  PACKED: ["SHIPPED", "CANCELLED"],
  SHIPPED: ["OUT_FOR_DELIVERY", "DELIVERED"],
  OUT_FOR_DELIVERY: ["DELIVERED"],
  DELIVERED: [],
  REJECTED: [],
  CANCELLED: []
};
const PUBLIC_FILES: Record<string, { file: string; csp: string | null }> = {
  "/": { file: "/index.html", csp: PUBLIC_CSP },
  "/track": { file: "/tracking.html", csp: TRACK_CSP },
  "/tracking.js": { file: "/tracking.js", csp: TRACK_CSP },
  "/tracking.css": { file: "/tracking.css", csp: TRACK_CSP },
  "/my-orders": { file: "/my-orders.html", csp: TRACK_CSP },
  "/my-orders.js": { file: "/my-orders.js", csp: TRACK_CSP },
  "/my-orders.css": { file: "/my-orders.css", csp: TRACK_CSP },
  "/owner-login": { file: "/owner-login.html", csp: OWNER_CSP },
  "/owner-login.html": { file: "/owner-login.html", csp: OWNER_CSP },
  "/owner-login.js": { file: "/owner-login.js", csp: OWNER_CSP },
  "/owner/dashboard": { file: "/owner/dashboard.html", csp: OWNER_CSP },
  "/owner/dashboard.js": { file: "/owner/dashboard.js", csp: OWNER_CSP },
  "/owner/dashboard.css": { file: "/owner/dashboard.css", csp: OWNER_CSP }
};

interface CustomerInput {
  name: string;
  phone: string;
  email: string;
}

interface AddressInput {
  line1: string;
  area?: string;
  city: string;
  state: string;
  pin: string;
  instructions?: string;
  type?: string;
}

interface OrderRow {
  id: string;
  customer_id: number;
  status: string;
  payment_status: string;
  subtotal: number;
  discount: number;
  shipping: number;
  total: number;
  coupon_code: string | null;
  address: string;
  payment_ref: string | null;
  idem_key: string | null;
  created_at: string;
  payment_verified_by: string | null;
  payment_verified_at: string | null;
  offer_discount: number;
  tracking_token: string;
  fulfillment_status: string;
  expected_delivery_date: string | null;
  delivery_note: string | null;
  courier_tracking_number: string | null;
  fulfillment_updated_at: string;
  customer_name?: string;
  customer_phone?: string;
  customer_email?: string | null;
}

function isMethod(method: string, ...allowed: string[]): boolean {
  return allowed.includes(method);
}

function publicHeaders(response: Response, env: Env, csp: string | null, noStore = false): Response {
  const headers = new Headers(response.headers);
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("X-Frame-Options", "DENY");
  headers.set("Referrer-Policy", csp === TRACK_CSP ? "no-referrer" : "same-origin");
  if (csp) headers.set("Content-Security-Policy", csp);
  if (noStore) headers.set("Cache-Control", "no-store");
  if (env.APP_ENV === "staging") headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

async function serveAsset(request: Request, env: Env, pathname: string): Promise<Response> {
  if (pathname === "/owner" || pathname === "/owner/") {
    return new Response(null, { status: 302, headers: { Location: "/owner/dashboard", "Cache-Control": "no-store" } });
  }
  const asset = PUBLIC_FILES[pathname];
  if (!asset) return publicHeaders(await env.ASSETS.fetch(request), env, null);
  if (pathname.startsWith("/owner/")) {
    const owner = await currentOwner(request, env);
    if (!owner || owner.must_change) {
      if (pathname === "/owner/dashboard") {
        return new Response(null, { status: 302, headers: { Location: "/owner-login", "Cache-Control": "no-store" } });
      }
      return jsonResponse({ error: "Sign in required" }, 401, env);
    }
  }
  const url = new URL(request.url);
  url.pathname = asset.file;
  const response = await env.ASSETS.fetch(new Request(url, request));
  return publicHeaders(response, env, asset.csp, true);
}

function getClientIp(request: Request): string {
  return request.headers.get("CF-Connecting-IP") || "unknown";
}

async function audit(env: Env, adminId: number | null, action: string, detail: string): Promise<D1PreparedStatement> {
  return env.DB.prepare(
    "INSERT INTO audit_logs(admin_id, action, detail, at) VALUES(?, ?, ?, ?)"
  ).bind(adminId, action, detail.slice(0, 300), isoNow());
}

async function notify(env: Env, kind: string, text: string, ref: string | null = null): Promise<D1PreparedStatement> {
  return env.DB.prepare(
    "INSERT INTO notifications(kind, text, is_read, created_at, ref) VALUES(?, ?, 0, ?, ?)"
  ).bind(kind, text.slice(0, 300), isoNow(), ref);
}

function orderSummary(order: OrderRow): JsonObject {
  return {
    id: order.id,
    status: order.status,
    payment_status: order.payment_status,
    subtotal: order.subtotal,
    discount: order.discount,
    shipping: order.shipping,
    total: order.total,
    coupon_code: order.coupon_code
  };
}

async function getOrder(env: Env, orderId: string): Promise<OrderRow | null> {
  return first<OrderRow>(env.DB, "SELECT * FROM orders WHERE id = ?", orderId);
}

async function placeOrder(env: Env, body: JsonObject): Promise<JsonObject> {
  const customer = isObject(body.customer) ? body.customer : {};
  const address = isObject(body.address) ? body.address : {};
  const name = typeof customer.name === "string" ? customer.name.trim() : "";
  const phone = typeof customer.phone === "string" ? customer.phone.trim() : "";
  const email = typeof customer.email === "string" ? customer.email.trim() : "";
  if (!/^[A-Za-z .'-]{2,60}$/.test(name)) throw new HttpError("Enter a valid name");
  if (!/^[6-9]\d{9}$/.test(phone)) throw new HttpError("Enter a valid 10-digit mobile number");
  if (email && !/^\S+@\S+\.\S+$/.test(email)) throw new HttpError("Enter a valid email");

  const line1 = typeof address.line1 === "string" ? address.line1.trim() : "";
  const city = typeof address.city === "string" ? address.city.trim() : "";
  const state = typeof address.state === "string" ? address.state.trim() : "";
  const pin = typeof address.pin === "string" ? address.pin.trim() : "";
  if (line1.length < 5 || !city || !state || !/^[1-9]\d{5}$/.test(pin)) {
    throw new HttpError("Complete the delivery address");
  }
  const cleanAddress: AddressInput = {
    line1,
    area: typeof address.area === "string" ? address.area.trim().slice(0, 100) : "",
    city: city.slice(0, 80),
    state: state.slice(0, 80),
    pin,
    instructions: typeof address.instructions === "string" ? address.instructions.trim().slice(0, 200) : "",
    type: typeof address.type === "string" ? address.type.slice(0, 20) : ""
  };
  const idempotencyKey = typeof body.idempotency_key === "string" ? body.idempotency_key.trim().slice(0, 120) : null;
  if (idempotencyKey) {
    const existing = await first<OrderRow>(
      env.DB,
      "SELECT * FROM orders WHERE idem_key = ?",
      idempotencyKey
    );
    if (existing) {
      const summary = orderSummary(existing);
      summary.tracking_url = `/track?token=${existing.tracking_token}`;
      return summary;
    }
  }

  const priced = await quoteCart(env, body.items, body.coupon ?? null, phone, true);
  const expectedTotal = body.expected_total;
  if (expectedTotal !== undefined && (!Number.isSafeInteger(expectedTotal) || expectedTotal !== priced.quote.total)) {
    throw new HttpError(
      `Prices or offers changed since you opened your bag. Please review the new total of Rs ${(Number(priced.quote.total) / 100).toFixed(2)}.`,
      409,
      { total: priced.quote.total }
    );
  }

  const now = isoNow();
  const orderId = `AVN-${new Date().getUTCFullYear()}-${randomHex(5).toUpperCase()}`;
  const trackingToken = randomToken();
  const total = Number(priced.quote.total);
  const subtotal = Number(priced.quote.subtotal);
  const couponDiscount = priced.couponDiscount;
  const offerDiscount = priced.offerPricing.discount;
  const shipping = Number(priced.quote.shipping);
  const discount = couponDiscount + offerDiscount;
  const paymentRef = typeof body.payment_ref === "string" ? body.payment_ref.trim().slice(0, 40) : "";

  const statements: D1PreparedStatement[] = [
    env.DB.prepare(
      `INSERT INTO customers(phone, name, email, created_at) VALUES(?, ?, ?, ?)
       ON CONFLICT(phone) DO UPDATE SET name = excluded.name,
       email = coalesce(nullif(excluded.email, ''), customers.email)`
    ).bind(phone, name, email || null, now),
    env.DB.prepare(
      `INSERT INTO orders(
        id, customer_id, status, payment_status, subtotal, discount, shipping, total,
        coupon_code, address, payment_ref, idem_key, created_at, tracking_token,
        offer_discount, fulfillment_status, fulfillment_updated_at
      ) VALUES(
        ?, (SELECT id FROM customers WHERE phone = ?), 'PAYMENT_PENDING', 'PENDING',
        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ORDER_PLACED', ?
      )`
    ).bind(
      orderId, phone, subtotal, discount, shipping, total, priced.coupon?.code ?? null,
      JSON.stringify(cleanAddress), paymentRef || null, idempotencyKey, now, trackingToken,
      offerDiscount, now
    ),
    env.DB.prepare(
      "INSERT INTO order_history(order_id, status, note, at) VALUES(?, 'PAYMENT_PENDING', 'Order placed. Payment not yet verified.', ?)"
    ).bind(orderId, now),
    env.DB.prepare(
      "INSERT INTO order_tracking_history(order_id, status, event, note, at) VALUES(?, 'ORDER_PLACED', 'status', 'Order placed.', ?)"
    ).bind(orderId, now)
  ];

  for (const item of priced.items) {
    statements.push(env.DB.prepare(
      `INSERT INTO order_items(order_id, variant_id, product_id, sku, name, color, size, qty, unit_price)
       VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(orderId, item.variant_id, item.product_id, item.sku, item.name, item.color, item.size, item.qty, item.price));
    statements.push(
      env.DB.prepare("UPDATE variants SET stock = stock - ? WHERE id = ?").bind(item.qty, item.variant_id)
    );
  }

  for (const offer of priced.offerPricing.applied) {
    if (!offer.times) continue;
    statements.push(env.DB.prepare(
      "INSERT INTO order_offers(order_id, offer_id, offer_name, kind, times, discount) VALUES(?, ?, ?, ?, ?, ?)"
    ).bind(orderId, offer.id, offer.name, offer.kind, offer.times, offer.discount));
    statements.push(env.DB.prepare(
      "UPDATE offers SET used_count = used_count + ? WHERE id = ?"
    ).bind(offer.times, offer.id));
  }

  if (priced.coupon) {
    statements.push(env.DB.prepare(
      `INSERT INTO coupon_redemptions(
        coupon_id, customer_id, order_id, coupon_code_snapshot, coupon_name_snapshot,
        customer_name_snapshot, customer_phone_snapshot, customer_email_snapshot,
        original_order_amount, discount_amount, final_order_amount, redemption_status, redeemed_at
      ) VALUES(
        ?, (SELECT id FROM customers WHERE phone = ?), ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?
      )`
    ).bind(
      priced.coupon.id, phone, orderId, priced.coupon.code, priced.coupon.name,
      name, phone, email || null, subtotal, couponDiscount, total, now
    ));
    statements.push(env.DB.prepare("UPDATE coupons SET usage_count = usage_count + 1 WHERE id = ?").bind(priced.coupon.id));
  }
  statements.push(await notify(env, "new_order", `New order ${orderId} from ${name}. Payment awaiting your check.`, orderId));

  const thresholdRow = await first<{ value: string }>(env.DB, "SELECT value FROM settings WHERE key = 'low_stock_threshold'");
  const lowThreshold = Number.isSafeInteger(Number(thresholdRow?.value)) ? Number(thresholdRow?.value) : 5;
  for (const item of priced.items) {
    if (item.stock - item.qty <= lowThreshold) {
      statements.push(await notify(
        env,
        "low_stock",
        `Low stock: ${item.name} (${item.color}, ${item.size}) has ${item.stock - item.qty} left.`
      ));
    }
  }

  try {
    await env.DB.batch(statements);
  } catch (error) {
    if (idempotencyKey) {
      const existing = await first<OrderRow>(env.DB, "SELECT * FROM orders WHERE idem_key = ?", idempotencyKey);
      if (existing) {
        const summary = orderSummary(existing);
        summary.tracking_url = `/track?token=${existing.tracking_token}`;
        return summary;
      }
    }
    throw error;
  }

  return {
    id: orderId,
    status: "PAYMENT_PENDING",
    payment_status: "PENDING",
    subtotal,
    discount,
    shipping,
    total,
    coupon_code: priced.coupon?.code ?? null,
    tracking_url: `/track?token=${trackingToken}`
  };
}

function base64Decode(value: unknown): Uint8Array {
  if (typeof value !== "string" || !value || value.length > 4_100_000 || !/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value)) {
    throw new HttpError("Invalid file");
  }
  const decoded = atob(value);
  const bytes = new Uint8Array(decoded.length);
  for (let i = 0; i < decoded.length; i++) bytes[i] = decoded.charCodeAt(i);
  return bytes;
}

function imageType(bytes: Uint8Array): { extension: "jpg" | "png" | "webp"; mime: string } | null {
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return { extension: "jpg", mime: "image/jpeg" };
  }
  if (bytes.length >= 8 && [137, 80, 78, 71, 13, 10, 26, 10].every((v, i) => bytes[i] === v)) {
    return { extension: "png", mime: "image/png" };
  }
  if (bytes.length >= 12 && String.fromCharCode(...bytes.slice(0, 4)) === "RIFF" &&
      String.fromCharCode(...bytes.slice(8, 12)) === "WEBP") {
    return { extension: "webp", mime: "image/webp" };
  }
  return null;
}

function base64Encode(bytes: Uint8Array): string {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, Math.min(offset + 0x8000, bytes.length)));
  }
  return btoa(binary);
}

async function uploadProductImage(env: Env, request: Request, body: JsonObject): Promise<JsonObject> {
  await takeRateLimit(env.DB, requestKey(request, "product_upload"), 20, 3600);
  if (!env.PRODUCT_IMAGES) throw new HttpError("Product image storage is not configured.", 503);
  const raw = base64Decode(body.data);
  if (raw.byteLength > 3_000_000) throw new HttpError("Each image must be under 3 MB");
  const type = imageType(raw);
  if (!type) throw new HttpError("Images must be JPG, PNG or WebP");
  const key = `${randomHex(12)}.${type.extension}`;
  await env.PRODUCT_IMAGES.put(key, raw, { httpMetadata: { contentType: type.mime } });
  return { url: `/uploads/products/${key}` };
}

async function uploadPaymentProof(
  env: Env,
  request: Request,
  body: JsonObject,
  orderId: string
): Promise<JsonObject> {
  await takeRateLimit(env.DB, requestKey(request, "payment_proof"), 12, 3600);
  const phone = typeof body.phone === "string" ? body.phone.trim() : "";
  const order = await first<{ id: string }>(
    env.DB,
    "SELECT o.id FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ? AND c.phone = ?",
    orderId,
    phone
  );
  if (!order) throw new HttpError("Order not found", 404);
  const count = await first<{ count: number }>(env.DB, "SELECT count(*) AS count FROM payment_proofs WHERE order_id = ?", orderId);
  if ((count?.count ?? 0) >= 3) throw new HttpError("Too many uploads for this order", 429);
  if (!env.PAYMENT_PROOFS) throw new HttpError("Payment proof storage is not configured.", 503);
  const bytes = base64Decode(body.data);
  if (!bytes.length || bytes.byteLength > 3_000_000) throw new HttpError("Screenshot must be under 3 MB");
  const type = imageType(bytes);
  if (!type) throw new HttpError("Screenshot must be a JPG, PNG or WebP image");
  const key = `${orderId}-${randomHex(8)}.${type.extension}`;
  const now = isoNow();
  await env.PAYMENT_PROOFS.put(key, bytes, { httpMetadata: { contentType: type.mime } });
  try {
    await env.DB.batch([
      env.DB.prepare(
        "INSERT INTO payment_proofs(order_id, file, mime, size, created_at) VALUES(?, ?, ?, ?, ?)"
      ).bind(orderId, key, type.mime, bytes.byteLength, now),
      await notify(env, "payment_proof", `Payment proof uploaded for ${orderId}. Check your UPI account before approving.`, orderId)
    ]);
  } catch (error) {
    await env.PAYMENT_PROOFS.delete(key);
    throw error;
  }
  return { stored: true };
}

async function getProductImage(env: Env, request: Request, pathname: string): Promise<Response> {
  const match = pathname.match(/^\/uploads\/products\/([A-Fa-f0-9]{16,48}\.(?:jpg|png|webp))$/);
  if (!match) throw new HttpError("Not found", 404);
  if (!env.PRODUCT_IMAGES) throw new HttpError("Product image storage is not configured.", 503);
  const object = await env.PRODUCT_IMAGES.get(match[1]);
  if (!object) throw new HttpError("Not found", 404);
  const headers = new Headers({
    "Content-Type": object.httpMetadata?.contentType ?? "application/octet-stream",
    "Cache-Control": "public, max-age=86400",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY"
  });
  if (env.APP_ENV === "staging") headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  return new Response(request.method === "HEAD" ? null : object.body, { headers });
}

async function getOwnerProofs(env: Env, orderId: string): Promise<JsonObject[]> {
  if (!env.PAYMENT_PROOFS) throw new HttpError("Payment proof storage is not configured.", 503);
  const rows = await all<{ file: string; mime: string; created_at: string }>(
    env.DB,
    "SELECT file, mime, created_at FROM payment_proofs WHERE order_id = ? ORDER BY id",
    orderId
  );
  const proofs: JsonObject[] = [];
  for (const row of rows) {
    if (!new RegExp(`^${orderId.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}-[A-Fa-f0-9]{16}\\.(?:jpg|png|webp)$`).test(row.file)) {
      throw new HttpError("Payment proof metadata is invalid", 500);
    }
    const object = await env.PAYMENT_PROOFS.get(row.file);
    if (!object) throw new HttpError("Payment proof file is missing", 404);
    proofs.push({ mime: row.mime, at: row.created_at, data: base64Encode(new Uint8Array(await object.arrayBuffer())) });
  }
  return proofs;
}

function customerTrackingToken(value: unknown): string {
  if (typeof value !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(value)) {
    throw new HttpError("This tracking link is invalid or has expired.", 404);
  }
  return value;
}

async function customerTracking(env: Env, tokenValue: unknown): Promise<JsonObject> {
  const token = customerTrackingToken(tokenValue);
  const order = await first<OrderRow>(
    env.DB,
    `SELECT id, status, payment_status, total, created_at, fulfillment_status,
            fulfillment_updated_at, expected_delivery_date, delivery_note, courier_tracking_number
       FROM orders WHERE tracking_token = ?`,
    token
  );
  if (!order) throw new HttpError("This tracking link is invalid or has expired.", 404);
  const rows = await all<{
    id: number; product_id: string; name: string; color: string; size: string; qty: number; details: string | null;
  }>(
    env.DB,
    `SELECT i.id, i.product_id, i.name, i.color, i.size, i.qty, p.details
       FROM order_items i LEFT JOIN products p ON p.id = i.product_id
      WHERE i.order_id = ? ORDER BY i.id`,
    order.id
  );
  const items = rows.map((row) => {
    const details = safeJson(row.details, {}) as JsonObject;
    const images = Array.isArray(details.images) ? details.images : [];
    return {
      item_id: row.id,
      product_id: row.product_id,
      name: row.name,
      color: row.color,
      size: row.size,
      qty: row.qty,
      image: images.find((image) => typeof image === "string" && /^\/uploads\/products\/[A-Za-z0-9]{8,40}\.(?:jpg|png|webp)$/.test(image)) ?? null
    };
  });
  const notifications = await all<{
    id: number; kind: string; text: string; is_read: number; created_at: string;
  }>(
    env.DB,
    "SELECT id, kind, text, is_read, created_at FROM customer_order_notifications WHERE order_id = ? ORDER BY id DESC LIMIT 100",
    order.id
  );
  const history = await all<{ status: string; at: string }>(
    env.DB,
    "SELECT status, at FROM order_tracking_history WHERE order_id = ? AND event = 'status' ORDER BY id",
    order.id
  );
  const eta = order.expected_delivery_date ? Date.parse(`${order.expected_delivery_date}T00:00:00Z`) : NaN;
  return {
    id: order.id,
    order_date: order.created_at,
    total: order.total,
    fulfillment_status: order.fulfillment_status,
    payment_status: order.payment_status,
    fulfillment_updated_at: order.fulfillment_updated_at,
    expected_delivery_date: order.expected_delivery_date,
    remaining_days: Number.isFinite(eta) ? Math.floor((eta - Date.now()) / 86_400_000) : null,
    delivery_note: order.delivery_note,
    courier_tracking_number: order.courier_tracking_number,
    items,
    history,
    notifications,
    unread_count: notifications.filter((item) => !item.is_read).length,
    server_time: isoNow()
  };
}

async function readPublicSettings(env: Env): Promise<JsonObject> {
  const rows = await all<{ key: string; value: string }>(env.DB, "SELECT key, value FROM settings");
  return Object.fromEntries(rows.map((row) => [row.key, row.value]));
}

async function publicCampaigns(env: Env): Promise<DbRow[]> {
  const now = isoNow();
  return all<DbRow>(
    env.DB,
    "SELECT * FROM campaigns WHERE is_active = 1 AND starts_at <= ? AND ends_at >= ? ORDER BY id DESC",
    now,
    now
  );
}

async function ownerLogin(env: Env, request: Request, body: JsonObject): Promise<Response> {
  sameOriginMutation(request);
  const username = typeof body.username === "string" ? body.username.trim() : "";
  const password = typeof body.password === "string" ? body.password : "";
  if (!username || !password || username.length > 100 || password.length > 200) {
    throw new HttpError("Enter your login ID and password");
  }
  const ip = getClientIp(request);
  const userKey = `user:${normalizeUsername(username)}`;
  if ((await loginFailures(env, `ip:${ip}`)) >= 5 || (await loginFailures(env, userKey)) >= 20) {
    throw new HttpError("Too many attempts. Try again in 15 minutes.", 429);
  }

  const owner = await findOwner(env, username);
  const salt = owner?.salt ?? randomHex(16);
  const valid = await verifyPassword(password, salt, owner?.pw_hash ?? "0".repeat(64));
  if (!owner || !valid) {
    const ipFailures = await recordLoginFailure(env, `ip:${ip}`);
    const userFailures = await recordLoginFailure(env, userKey);
    if (ipFailures > 5 || userFailures > 20) throw new HttpError("Too many attempts. Try again in 15 minutes.", 429);
    throw new HttpError("Wrong login ID or password", 401);
  }

  await clearLoginFailures(env, `ip:${ip}`, userKey);
  const session = await createSession(env, owner.id);
  await env.DB.prepare("INSERT INTO audit_logs(admin_id, action, detail, at) VALUES(?, 'login', ?, ?)")
    .bind(owner.id, ip, isoNow()).run();
  return jsonResponse(
    { ok: true, must_change: Boolean(owner.must_change) },
    200,
    env,
    { "Set-Cookie": sessionCookie(session.token, 28_800, env) }
  );
}

async function logout(env: Env, request: Request): Promise<Response> {
  sameOriginMutation(request);
  const token = sessionToken(request);
  if (token) {
    const owner = await currentOwner(request, env);
    await env.DB.prepare("DELETE FROM sessions WHERE token_hash = ?")
      .bind(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)).then(hex))
      .run();
    if (owner) {
      await env.DB.prepare("INSERT INTO audit_logs(admin_id, action, detail, at) VALUES(?, 'logout', ?, ?)")
        .bind(owner.id, getClientIp(request), isoNow()).run();
    }
  }
  return jsonResponse({ ok: true }, 200, env, { "Set-Cookie": sessionCookie("", 0, env) });
}

async function ownerMe(env: Env, request: Request): Promise<JsonObject> {
  const owner = await requireOwner(request, env, true);
  return { username: owner.username, must_change: Boolean(owner.must_change) };
}

async function ownerChangePassword(env: Env, request: Request, body: JsonObject): Promise<Response> {
  sameOriginMutation(request);
  const owner = await requireOwner(request, env, true);
  const current = typeof body.current === "string" ? body.current : "";
  const next = typeof body.new === "string" ? body.new : "";
  if (!current || !next) throw new HttpError("Enter your current and new password");
  if ((await loginFailures(env, `ip:${getClientIp(request)}`)) >= 5) {
    throw new HttpError("Too many attempts. Try again in 15 minutes.", 429);
  }
  const token = await changeOwnerPassword(env, owner, current, next, getClientIp(request));
  return jsonResponse({ ok: true }, 200, env, { "Set-Cookie": sessionCookie(token, 28_800, env) });
}

function paginate(pageRaw: string | null, perPageRaw: string | null, defaultPerPage = 25): { page: number; perPage: number; offset: number } {
  const page = Math.max(1, Math.min(10_000, Number(pageRaw) || 1));
  const perPage = Math.max(1, Math.min(100, Number(perPageRaw) || defaultPerPage));
  return { page, perPage, offset: (page - 1) * perPage };
}

async function pagedRows(
  env: Env,
  baseSql: string,
  countSql: string,
  params: (string | number | null)[],
  pageRaw: string | null,
  perPageRaw: string | null,
  defaultPerPage = 25
): Promise<JsonObject> {
  const page = paginate(pageRaw, perPageRaw, defaultPerPage);
  const [items, count] = await Promise.all([
    all<DbRow>(env.DB, `${baseSql} LIMIT ? OFFSET ?`, ...params, page.perPage, page.offset),
    first<{ total: number }>(env.DB, countSql, ...params)
  ]);
  const total = count?.total ?? 0;
  return { items, total, page: page.page, pages: Math.ceil(total / page.perPage), per_page: page.perPage };
}

async function categoriesTree(env: Env): Promise<JsonObject[]> {
  const categories = await all<{ id: number; name: string; parent_id: number | null }>(
    env.DB,
    "SELECT id, name, parent_id FROM categories ORDER BY id"
  );
  const products = await all<{ category: string; details: string }>(
    env.DB,
    "SELECT category, details FROM products WHERE is_deleted = 0"
  );
  const countByCategory = new Map<string, number>();
  const countBySubcategory = new Map<string, number>();
  for (const product of products) {
    countByCategory.set(product.category, (countByCategory.get(product.category) ?? 0) + 1);
    const subcategory = (safeJson(product.details, {}) as JsonObject).subcategory;
    if (typeof subcategory === "string" && subcategory) {
      const key = `${product.category}\u0000${subcategory}`;
      countBySubcategory.set(key, (countBySubcategory.get(key) ?? 0) + 1);
    }
  }
  return categories.filter((category) => category.parent_id === null).map((category) => ({
    id: category.id,
    name: category.name,
    products: countByCategory.get(category.name) ?? 0,
    children: categories.filter((child) => child.parent_id === category.id).map((child) => ({
      id: child.id,
      name: child.name,
      products: countBySubcategory.get(`${category.name}\u0000${child.name}`) ?? 0
    }))
  }));
}

async function ownerProducts(env: Env, url: URL): Promise<JsonObject> {
  const where: string[] = ["p.is_deleted = 0"];
  const params: (string | number | null)[] = [];
  const query = url.searchParams.get("q")?.trim();
  if (query) {
    where.push("(p.name LIKE ? OR p.sku LIKE ? OR p.category LIKE ?)");
    params.push(`%${query}%`, `%${query}%`, `%${query}%`);
  }
  const category = url.searchParams.get("category");
  if (category) {
    where.push("p.category = ?");
    params.push(category);
  }
  if (url.searchParams.get("status") === "active") where.push("p.is_active = 1");
  if (url.searchParams.get("status") === "hidden") where.push("p.is_active = 0");
  const sort = url.searchParams.get("sort");
  const orderBy = ({
    name: "lower(p.name)",
    price_lo: "p.price, p.id",
    price_hi: "p.price DESC, p.id",
    stock_lo: "stock, p.id",
    stock_hi: "stock DESC, p.id"
  } as Record<string, string>)[sort ?? ""] ?? "p.id DESC";
  const whereSql = where.join(" AND ");
  const rows = await pagedRows(
    env,
    `SELECT p.id, p.sku, p.name, p.category, p.price, p.mrp, p.is_active, p.is_sample, p.details,
            coalesce((SELECT sum(v.stock) FROM variants v WHERE v.product_id = p.id AND v.is_removed = 0), 0) AS stock
       FROM products p WHERE ${whereSql} ORDER BY ${orderBy}`,
    `SELECT count(*) AS total FROM products p WHERE ${whereSql}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page")
  );
  rows.items = (rows.items as DbRow[]).map((product) => {
    const details = safeJson(String(product.details ?? "{}"), {}) as JsonObject;
    const images = Array.isArray(details.images) ? details.images : [];
    const mrp = Number(product.mrp);
    const price = Number(product.price);
    return {
      ...product,
      details: undefined,
      subcategory: details.subcategory ?? "",
      image: images[0] ?? null,
      discount: mrp > 0 ? Math.round((mrp - price) * 100 / mrp) : 0
    };
  });
  return rows;
}

async function productFull(env: Env, productId: string): Promise<JsonObject> {
  const product = await first<{
    id: string; sku: string; name: string; category: string; price: number; mrp: number;
    is_active: number; is_sample: number; details: string;
  }>(env.DB, "SELECT * FROM products WHERE id = ? AND is_deleted = 0", productId);
  if (!product) throw new HttpError("Product not found", 404);
  const details = safeJson(product.details, {}) as JsonObject;
  const variants = await all<DbRow>(
    env.DB,
    "SELECT id, color, size, stock FROM variants WHERE product_id = ? AND is_removed = 0 ORDER BY id",
    productId
  );
  const mrp = product.mrp;
  return {
    id: product.id,
    sku: product.sku,
    name: product.name,
    category: product.category,
    subcategory: details.subcategory ?? "",
    description: details.description ?? "",
    fabric: details.fabric ?? "",
    fit: details.fit ?? "",
    care: details.care ?? "",
    price: product.price,
    mrp,
    discount: mrp > 0 ? Math.round((mrp - product.price) * 100 / mrp) : 0,
    is_active: Boolean(product.is_active),
    is_sample: Boolean(product.is_sample),
    is_new: Boolean(details.isNew),
    is_featured: Boolean(details.feat),
    is_trending: Number(details.pop ?? 0) >= 90,
    images: details.images ?? [],
    swatches: details.swatches ?? {},
    variants,
    total_stock: variants.reduce((sum, variant) => sum + Number(variant.stock), 0)
  };
}

function safeProductImage(value: unknown): value is string {
  return typeof value === "string" && /^\/uploads\/products\/[A-Za-z0-9]{8,40}\.(?:jpg|png|webp)$/.test(value);
}

async function saveProduct(
  env: Env,
  owner: OwnerSession,
  body: JsonObject,
  productId: string | null
): Promise<JsonObject> {
  const sku = textValue(body.sku, "SKU", 2, 40).toUpperCase();
  if (!/^[A-Z0-9][A-Z0-9._-]+$/.test(sku)) throw new HttpError("SKU: letters, digits, dot, dash or underscore only");
  const name = textValue(body.name, "Name", 2, 120);
  const categoryName = textValue(body.category, "Category", 1, 60);
  const category = await first<{ id: number; name: string }>(
    env.DB,
    "SELECT id, name FROM categories WHERE parent_id IS NULL AND lower(name) = lower(?)",
    categoryName
  );
  if (!category) throw new HttpError("Choose an existing category. Add new ones under Categories first.");
  const subcategory = typeof body.subcategory === "string" ? body.subcategory.trim() : "";
  if (subcategory) {
    const sub = await first<{ id: number }>(
      env.DB,
      "SELECT id FROM categories WHERE parent_id = ? AND lower(name) = lower(?)",
      category.id,
      subcategory
    );
    if (!sub) throw new HttpError("That subcategory does not belong to the chosen category");
  }
  const price = intValue(body.price, "Price", 1, 50_000_000);
  const mrp = intValue(body.mrp, "MRP", price, 50_000_000);
  const images = body.images ?? [];
  if (!Array.isArray(images) || images.length > 8 || new Set(images).size !== images.length || images.some((value) => !safeProductImage(value))) {
    throw new HttpError("An image is missing. Upload it again.");
  }
  if (!Array.isArray(body.variants) || body.variants.length < 1 || body.variants.length > 300) {
    throw new HttpError("Add at least one colour and size (300 at most)");
  }
  const seen = new Set<string>();
  const variants = body.variants.map((raw) => {
    if (!isObject(raw)) throw new HttpError("Invalid colour or size row");
    const color = textValue(raw.color, "Colour", 1, 30);
    let size = textValue(raw.size, "Size", 1, 12);
    if (!/^[\w &/,.()+-]+$/.test(color) || !/^[\w &/,.()+-]+$/.test(size)) {
      throw new HttpError("Colour and size names may use letters, digits, spaces and & / , . ( ) + - only");
    }
    if (/^[A-Za-z]{1,4}$/.test(size)) size = size.toUpperCase();
    const stock = intValue(raw.stock, "Stock", 0, 100_000);
    const key = `${color.toLocaleLowerCase()}\u0000${size.toLocaleLowerCase()}`;
    if (seen.has(key)) throw new HttpError(`${color} / ${size} is listed twice`);
    seen.add(key);
    return { color, size, stock };
  });
  const old = productId ? await first<{ details: string; sku: string }>(
    env.DB,
    "SELECT details, sku FROM products WHERE id = ? AND is_deleted = 0",
    productId
  ) : null;
  if (productId && !old) throw new HttpError("Product not found", 404);
  const duplicate = await first<{ id: string }>(
    env.DB,
    "SELECT id FROM products WHERE sku = ? AND (? IS NULL OR id != ?)",
    sku,
    productId,
    productId
  );
  if (duplicate) throw new HttpError("That SKU is already used by another product", 409);

  const id = productId ?? `p-${randomHex(4)}`;
  const oldDetails = safeJson(old?.details, {}) as JsonObject;
  const colors = [...new Set(variants.map((variant) => variant.color))];
  const sizes = [...new Set(variants.map((variant) => variant.size))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const swatches = isObject(body.swatches)
    ? Object.fromEntries(Object.entries(body.swatches).filter(([, value]) => typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value)))
    : {};
  const details = {
    ...oldDetails,
    sizes,
    cols: colors,
    fabric: typeof body.fabric === "string" ? body.fabric.trim().slice(0, 60) : "",
    fit: typeof body.fit === "string" ? body.fit.trim().slice(0, 30) : "",
    care: typeof body.care === "string" ? body.care.trim().slice(0, 300) : "",
    isNew: body.is_new === true,
    disc: Math.round((mrp - price) * 100 / mrp),
    description: typeof body.description === "string" ? body.description.trim().slice(0, 2000) : "",
    subcategory,
    images,
    swatches,
    feat: body.is_featured === true,
    pop: body.is_trending === true ? Math.max(Number(oldDetails.pop ?? 0), 90) : Math.min(Number(oldDetails.pop ?? 0), 89)
  };
  const statements: D1PreparedStatement[] = [];
  if (productId) {
    statements.push(env.DB.prepare(
      "UPDATE products SET sku = ?, name = ?, category = ?, price = ?, mrp = ?, is_active = ?, is_sample = ?, details = ? WHERE id = ?"
    ).bind(sku, name, category.name, price, mrp, body.is_active === false ? 0 : 1, body.is_sample === true ? 1 : 0, JSON.stringify(details), id));
  } else {
    statements.push(env.DB.prepare(
      "INSERT INTO products(id, sku, name, category, price, mrp, is_active, is_sample, details) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)"
    ).bind(id, sku, name, category.name, price, mrp, body.is_active === false ? 0 : 1, body.is_sample === true ? 1 : 0, JSON.stringify(details)));
  }
  const currentVariants = await all<{ id: number; color: string; size: string; is_removed: number }>(
    env.DB,
    "SELECT id, color, size, is_removed FROM variants WHERE product_id = ?",
    id
  );
  const existing = new Map(currentVariants.map((variant) => [`${variant.color.toLocaleLowerCase()}\u0000${variant.size.toLocaleLowerCase()}`, variant]));
  for (const variant of variants) {
    const key = `${variant.color.toLocaleLowerCase()}\u0000${variant.size.toLocaleLowerCase()}`;
    const match = existing.get(key);
    if (match) {
      statements.push(env.DB.prepare(
        "UPDATE variants SET color = ?, size = ?, stock = ?, is_removed = 0 WHERE id = ?"
      ).bind(variant.color, variant.size, variant.stock, match.id));
    } else {
      statements.push(env.DB.prepare(
        "INSERT INTO variants(product_id, color, size, stock) VALUES(?, ?, ?, ?)"
      ).bind(id, variant.color, variant.size, variant.stock));
    }
  }
  for (const variant of currentVariants) {
    const key = `${variant.color.toLocaleLowerCase()}\u0000${variant.size.toLocaleLowerCase()}`;
    if (seen.has(key) || variant.is_removed) continue;
    const orderUse = await first<{ present: number }>(
      env.DB,
      "SELECT 1 AS present FROM order_items WHERE variant_id = ? LIMIT 1",
      variant.id
    );
    if (orderUse) {
      statements.push(env.DB.prepare("UPDATE variants SET is_removed = 1, stock = 0 WHERE id = ?").bind(variant.id));
    } else {
      statements.push(env.DB.prepare("DELETE FROM variants WHERE id = ?").bind(variant.id));
    }
  }
  statements.push(await audit(env, owner.id, productId ? "product_update" : "product_create", `${sku} ${id}`));
  await env.DB.batch(statements);
  return productFull(env, id);
}

async function deleteProduct(env: Env, owner: OwnerSession, productId: string): Promise<JsonObject> {
  const product = await first<{ sku: string }>(
    env.DB,
    "SELECT sku FROM products WHERE id = ? AND is_deleted = 0",
    productId
  );
  if (!product) throw new HttpError("Product not found", 404);
  const hasOrders = await first<{ present: number }>(
    env.DB,
    "SELECT 1 AS present FROM order_items WHERE product_id = ? LIMIT 1",
    productId
  );
  const statements = hasOrders
    ? [
        env.DB.prepare("UPDATE products SET is_deleted = 1, is_active = 0, sku = ? WHERE id = ?").bind(`${product.sku}~deleted-${productId}`, productId),
        env.DB.prepare("UPDATE variants SET is_removed = 1 WHERE product_id = ?").bind(productId),
        await audit(env, owner.id, "product_delete", `${product.sku} ${productId} (archived: has orders)`)
      ]
    : [
        env.DB.prepare("DELETE FROM reviews WHERE product_id = ?").bind(productId),
        env.DB.prepare("DELETE FROM variants WHERE product_id = ?").bind(productId),
        env.DB.prepare("DELETE FROM products WHERE id = ?").bind(productId),
        await audit(env, owner.id, "product_delete", `${product.sku} ${productId}`)
      ];
  await env.DB.batch(statements);
  return { deleted: true, archived: Boolean(hasOrders) };
}

async function createCategory(env: Env, owner: OwnerSession, body: JsonObject): Promise<{ id: number; name: string }> {
  const name = textValue(body.name, "Name", 2, 60);
  if (!/^[\w &/,.()+-]+$/.test(name)) throw new HttpError("Names may use letters, digits, spaces and & / , . ( ) + - only");
  const parentId = body.parent_id === undefined || body.parent_id === null ? null : intValue(body.parent_id, "Parent category", 1);
  if (parentId !== null) {
    const parent = await first<{ id: number }>(env.DB, "SELECT id FROM categories WHERE id = ? AND parent_id IS NULL", parentId);
    if (!parent) throw new HttpError("Parent category not found", 404);
  }
  const duplicate = await first<{ id: number }>(
    env.DB,
    "SELECT id FROM categories WHERE lower(name) = lower(?) AND coalesce(parent_id, 0) = coalesce(?, 0)",
    name,
    parentId
  );
  if (duplicate) throw new HttpError("That name already exists here", 409);
  const result = await env.DB.prepare("INSERT INTO categories(name, parent_id) VALUES(?, ?)").bind(name, parentId).run();
  await (await audit(env, owner.id, "category_create", name)).run();
  return { id: Number(result.meta.last_row_id), name };
}

async function updateCategory(
  env: Env,
  owner: OwnerSession,
  categoryId: number,
  method: string,
  body: JsonObject
): Promise<JsonObject> {
  const category = await first<{ id: number; name: string; parent_id: number | null }>(
    env.DB,
    "SELECT id, name, parent_id FROM categories WHERE id = ?",
    categoryId
  );
  if (!category) throw new HttpError("Category not found", 404);
  if (method === "PATCH") {
    const name = textValue(body.name, "Name", 2, 60);
    if (!/^[\w &/,.()+-]+$/.test(name)) throw new HttpError("Names may use letters, digits, spaces and & / , . ( ) + - only");
    const duplicate = await first<{ id: number }>(
      env.DB,
      "SELECT id FROM categories WHERE lower(name) = lower(?) AND coalesce(parent_id, 0) = coalesce(?, 0) AND id != ?",
      name,
      category.parent_id,
      categoryId
    );
    if (duplicate) throw new HttpError("That name already exists here", 409);
    const statements: D1PreparedStatement[] = [];
    if (category.parent_id === null) {
      statements.push(env.DB.prepare("UPDATE products SET category = ? WHERE category = ?").bind(name, category.name));
    } else {
      const parent = await first<{ name: string }>(env.DB, "SELECT name FROM categories WHERE id = ?", category.parent_id);
      const products = await all<{ id: string; details: string }>(
        env.DB,
        "SELECT id, details FROM products WHERE category = ?",
        parent?.name ?? ""
      );
      for (const product of products) {
        const details = safeJson(product.details, {}) as JsonObject;
        if (details.subcategory === category.name) {
          details.subcategory = name;
          statements.push(env.DB.prepare("UPDATE products SET details = ? WHERE id = ?").bind(JSON.stringify(details), product.id));
        }
      }
    }
    statements.push(env.DB.prepare("UPDATE categories SET name = ? WHERE id = ?").bind(name, categoryId));
    statements.push(await audit(env, owner.id, "category_rename", `${category.name} -> ${name}`));
    await env.DB.batch(statements);
    return { id: categoryId, name };
  }

  if (category.parent_id === null) {
    const child = await first<{ id: number }>(env.DB, "SELECT id FROM categories WHERE parent_id = ? LIMIT 1", categoryId);
    if (child) throw new HttpError("Delete its subcategories first", 409);
    const product = await first<{ id: string }>(
      env.DB,
      "SELECT id FROM products WHERE category = ? AND is_deleted = 0 LIMIT 1",
      category.name
    );
    if (product) throw new HttpError("Products still use this category. Move or delete them first.", 409);
  } else {
    const parent = await first<{ name: string }>(env.DB, "SELECT name FROM categories WHERE id = ?", category.parent_id);
    const products = await all<{ details: string }>(
      env.DB,
      "SELECT details FROM products WHERE category = ? AND is_deleted = 0",
      parent?.name ?? ""
    );
    if (products.some((product) => (safeJson(product.details, {}) as JsonObject).subcategory === category.name)) {
      throw new HttpError("Products still use this subcategory. Move them first.", 409);
    }
  }
  await env.DB.batch([
    env.DB.prepare("DELETE FROM categories WHERE id = ?").bind(categoryId),
    await audit(env, owner.id, "category_delete", category.name)
  ]);
  return { deleted: true };
}

async function orderList(env: Env, url: URL): Promise<JsonObject> {
  const where = ["1 = 1"];
  const params: (string | number | null)[] = [];
  const query = url.searchParams.get("q")?.trim();
  if (query) {
    where.push("(o.id LIKE ? OR c.name LIKE ? OR c.phone LIKE ?)");
    params.push(`%${query}%`, `%${query}%`, `%${query}%`);
  }
  const status = url.searchParams.get("status");
  if (status) {
    if (!(VALID_STATUSES as readonly string[]).includes(status) && !(Object.values(FULFILLMENT_TRANSITIONS).flat() as string[]).includes(status)) {
      throw new HttpError("Unknown status");
    }
    where.push("(o.status = ? OR o.fulfillment_status = ?)");
    params.push(status, status);
  }
  const payment = url.searchParams.get("payment");
  if (payment) {
    if (!["PENDING", "VERIFIED", "REJECTED"].includes(payment)) throw new HttpError("Unknown payment status");
    where.push("o.payment_status = ?");
    params.push(payment);
  }
  const from = url.searchParams.get("from");
  const to = url.searchParams.get("to");
  if (from && !/^\d{4}-\d{2}-\d{2}$/.test(from)) throw new HttpError("Dates must look like 2026-12-31");
  if (to && !/^\d{4}-\d{2}-\d{2}$/.test(to)) throw new HttpError("Dates must look like 2026-12-31");
  if (from) {
    where.push("o.created_at >= ?");
    params.push(`${from}T00:00:00Z`);
  }
  if (to) {
    where.push("o.created_at <= ?");
    params.push(`${to}T23:59:59Z`);
  }
  const sort = url.searchParams.get("sort");
  const orderBy = ({ old: "o.created_at, o.id", high: "o.total DESC, o.id", low: "o.total, o.id" } as Record<string, string>)[sort ?? ""] ?? "o.created_at DESC, o.id DESC";
  const whereSql = where.join(" AND ");
  return pagedRows(
    env,
    `SELECT o.id, o.status, o.payment_status, o.fulfillment_status, o.expected_delivery_date, o.fulfillment_updated_at,
            o.total, o.coupon_code, o.payment_ref, o.created_at, c.name, c.phone,
            (SELECT coalesce(sum(qty), 0) FROM order_items WHERE order_id = o.id) AS items,
            (SELECT count(*) FROM payment_proofs WHERE order_id = o.id) AS proofs
       FROM orders o JOIN customers c ON c.id = o.customer_id WHERE ${whereSql} ORDER BY ${orderBy}`,
    `SELECT count(*) AS total FROM orders o JOIN customers c ON c.id = o.customer_id WHERE ${whereSql}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page")
  );
}

async function orderDetail(env: Env, orderId: string): Promise<JsonObject> {
  const row = await first<OrderRow & { name: string; phone: string; email: string | null }>(
    env.DB,
    `SELECT o.*, c.name, c.phone, c.email FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ?`,
    orderId
  );
  if (!row) throw new HttpError("Order not found", 404);
  const detail: JsonObject = { ...row, address: safeJson(row.address, {}), items: await all<DbRow>(env.DB, "SELECT * FROM order_items WHERE order_id = ?", orderId) };
  delete detail.tracking_token;
  const history = await all<DbRow>(
    env.DB,
    `SELECT h.status, h.note, h.at, a.username AS by_user FROM order_history h
     LEFT JOIN admin_users a ON a.id = h.admin_id WHERE h.order_id = ?`,
    orderId
  );
  const trackingHistory = await all<DbRow>(
    env.DB,
    `SELECT h.status, h.note, h.at, a.username AS by_user FROM order_tracking_history h
     LEFT JOIN admin_users a ON a.id = h.admin_id WHERE h.order_id = ? AND h.event = 'status'`,
    orderId
  );
  detail.history = [...history, ...trackingHistory].sort((a, b) => String(a.at).localeCompare(String(b.at)));
  detail.redemption = await first<DbRow>(env.DB, "SELECT * FROM coupon_redemptions WHERE order_id = ?", orderId);
  detail.offers = await all<DbRow>(env.DB, "SELECT offer_name, kind, times, discount FROM order_offers WHERE order_id = ?", orderId);
  detail.proofs = (await first<{ count: number }>(env.DB, "SELECT count(*) AS count FROM payment_proofs WHERE order_id = ?", orderId))?.count ?? 0;
  detail.returns = await all<DbRow>(env.DB, "SELECT * FROM return_requests WHERE order_id = ? ORDER BY id", orderId);
  return detail;
}

function transitionAssertion(env: Env, operationId: string): D1PreparedStatement[] {
  return [
    env.DB.prepare("INSERT INTO transaction_assertions(operation_id, passed) VALUES(?, changes())").bind(operationId),
    env.DB.prepare("DELETE FROM transaction_assertions WHERE operation_id = ?").bind(operationId)
  ];
}

function fulfillmentNotice(status: string, note: string): { kind: string; text: string } {
  switch (status) {
    case "ACCEPTED":
      return { kind: "accepted", text: "Your order has been accepted by GOOD VIBES." };
    case "REJECTED":
      return { kind: "rejected", text: `GOOD VIBES could not accept your order: ${note.slice(0, 220) || "the order was rejected."}` };
    case "CANCELLED":
      return { kind: "cancelled", text: `Your order was cancelled: ${note.slice(0, 220) || "please contact GOOD VIBES for details."}` };
    case "PROCESSING":
      return { kind: "preparation_started", text: "Your order preparation has started." };
    case "PACKED":
      return { kind: "packed", text: "Your order has been packed." };
    case "SHIPPED":
      return { kind: "shipped", text: "Your order has been shipped!" };
    case "OUT_FOR_DELIVERY":
      return { kind: "out_for_delivery", text: "Your order is out for delivery." };
    case "DELIVERED":
      return { kind: "delivered", text: "Your order has been delivered." };
    default:
      throw new HttpError("Unknown fulfilment status");
  }
}

function fulfillmentTransitionStatements(
  env: Env,
  orderId: string,
  from: string,
  to: string,
  note: string,
  ownerId: number | null,
  at: string
): D1PreparedStatement[] {
  const notice = fulfillmentNotice(to, note);
  const statements = [
    env.DB.prepare(
      "UPDATE orders SET fulfillment_status = ?, fulfillment_updated_at = ? WHERE id = ? AND fulfillment_status = ?"
    ).bind(to, at, orderId, from),
    ...transitionAssertion(env, randomHex(16)),
    env.DB.prepare(
      "INSERT INTO order_tracking_history(order_id, status, event, note, at, admin_id) VALUES(?, ?, 'status', ?, ?, ?)"
    ).bind(orderId, to, note.slice(0, 500) || null, at, ownerId),
    env.DB.prepare(
      "INSERT INTO customer_order_notifications(order_id, kind, text, created_at) VALUES(?, ?, ?, ?)"
    ).bind(orderId, notice.kind, notice.text, at)
  ];
  return statements;
}

async function updateOrderStatus(
  env: Env,
  orderId: string,
  target: unknown,
  owner: OwnerSession | null,
  noteValue: unknown
): Promise<JsonObject> {
  if (typeof target !== "string" || !(VALID_STATUSES as readonly string[]).includes(target)) {
    throw new HttpError("Unknown order status");
  }
  const order = await getOrder(env, orderId);
  if (!order) throw new HttpError("Order not found", 404);
  if (!STATUS_TRANSITIONS[order.status]?.includes(target)) {
    throw new HttpError(`Cannot change ${order.status} to ${target}`, 409);
  }
  const note = typeof noteValue === "string" ? noteValue.trim() : "";
  if (["CANCELLED", "PAYMENT_REJECTED"].includes(target) && note.length < 3) {
    throw new HttpError("Please give a reason (at least 3 characters)");
  }
  const now = isoNow();
  const paymentStatus = target === "PAID" ? "VERIFIED" : target === "PAYMENT_REJECTED" ? "REJECTED" : order.payment_status;
  const mapped = FULFILLMENT_MAP[target];
  const statements: D1PreparedStatement[] = [
    env.DB.prepare(
      `UPDATE orders SET status = ?, payment_status = ?,
       payment_verified_by = CASE WHEN ? = 'PAID' THEN ? ELSE payment_verified_by END,
       payment_verified_at = CASE WHEN ? = 'PAID' THEN ? ELSE payment_verified_at END
       WHERE id = ? AND status = ?`
    ).bind(target, paymentStatus, target, owner?.username ?? null, target, now, orderId, order.status),
    ...transitionAssertion(env, randomHex(16)),
    env.DB.prepare("INSERT INTO order_history(order_id, status, note, at, admin_id) VALUES(?, ?, ?, ?, ?)")
      .bind(orderId, target, note.slice(0, 200), now, owner?.id ?? null),
    await audit(env, owner?.id ?? null, "order_status", `${orderId} -> ${target}`)
  ];
  if (target === "CANCELLED" || target === "PAYMENT_REJECTED") {
    const items = await all<{ variant_id: number; qty: number }>(
      env.DB,
      "SELECT variant_id, qty FROM order_items WHERE order_id = ?",
      orderId
    );
    for (const item of items) {
      statements.push(env.DB.prepare("UPDATE variants SET stock = stock + ? WHERE id = ?").bind(item.qty, item.variant_id));
    }
    const redemption = await first<{ id: number; coupon_id: number }>(
      env.DB,
      "SELECT id, coupon_id FROM coupon_redemptions WHERE order_id = ? AND redemption_status = 'ACTIVE'",
      orderId
    );
    if (redemption) {
      statements.push(env.DB.prepare("UPDATE coupon_redemptions SET redemption_status = 'RELEASED' WHERE id = ?").bind(redemption.id));
      statements.push(env.DB.prepare("UPDATE coupons SET usage_count = max(0, usage_count - 1) WHERE id = ?").bind(redemption.coupon_id));
    }
  }
  if (mapped) {
    statements.push(...fulfillmentTransitionStatements(
      env, orderId, order.fulfillment_status, mapped, note, owner?.id ?? null, now
    ));
  }
  await env.DB.batch(statements);
  const updated = await getOrder(env, orderId);
  if (!updated) throw new HttpError("Order not found", 404);
  return orderSummary(updated);
}

async function updateFulfillment(env: Env, orderId: string, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const allowed = new Set(["status", "reason", "expected_delivery_date", "delivery_note", "courier_tracking_number"]);
  if (Object.keys(body).some((key) => !allowed.has(key))) throw new HttpError("Unknown order update field");
  const order = await getOrder(env, orderId);
  if (!order) throw new HttpError("Order not found", 404);
  const statements: D1PreparedStatement[] = [];
  let changed = false;
  const now = isoNow();
  if (body.status !== undefined) {
    if (typeof body.status !== "string" || !FULFILLMENT_TRANSITIONS[order.fulfillment_status]?.includes(body.status)) {
      throw new HttpError(`Cannot change ${order.fulfillment_status} to ${String(body.status)}`, 409);
    }
    if (["CANCELLED", "PAYMENT_REJECTED", "DELIVERED"].includes(order.status)) {
      throw new HttpError("This order is already closed", 409);
    }
    const reasonValue = body.reason ?? "";
    if (typeof reasonValue !== "string" || reasonValue.length > 500) {
      throw new HttpError("Reason must be text with 500 characters or fewer");
    }
    const reason = reasonValue.trim();
    const closing = body.status === "CANCELLED" || body.status === "REJECTED";
    if (closing && reason.length < 3) throw new HttpError("Please give a reason (at least 3 characters)");
    if (closing) {
      statements.push(
        env.DB.prepare("UPDATE orders SET status = 'CANCELLED' WHERE id = ? AND status = ?")
          .bind(orderId, order.status),
        ...transitionAssertion(env, randomHex(16)),
        env.DB.prepare("INSERT INTO order_history(order_id, status, note, at, admin_id) VALUES(?, 'CANCELLED', ?, ?, ?)")
          .bind(orderId, reason.slice(0, 200), now, owner.id),
        await audit(env, owner.id, "order_status", `${orderId} -> CANCELLED`)
      );
      const items = await all<{ variant_id: number; qty: number }>(
        env.DB,
        "SELECT variant_id, qty FROM order_items WHERE order_id = ?",
        orderId
      );
      for (const item of items) {
        statements.push(env.DB.prepare("UPDATE variants SET stock = stock + ? WHERE id = ?").bind(item.qty, item.variant_id));
      }
      const redemption = await first<{ id: number; coupon_id: number }>(
        env.DB,
        "SELECT id, coupon_id FROM coupon_redemptions WHERE order_id = ? AND redemption_status = 'ACTIVE'",
        orderId
      );
      if (redemption) {
        statements.push(
          env.DB.prepare("UPDATE coupon_redemptions SET redemption_status = 'RELEASED' WHERE id = ?")
            .bind(redemption.id),
          env.DB.prepare("UPDATE coupons SET usage_count = max(0, usage_count - 1) WHERE id = ?")
            .bind(redemption.coupon_id)
        );
      }
    }
    statements.push(...fulfillmentTransitionStatements(
      env, orderId, order.fulfillment_status, body.status, reason, owner.id, now
    ));
    changed = true;
  }
  const sets: string[] = [];
  const values: (string | null)[] = [];
  let newExpectedDate = order.expected_delivery_date;
  let expectedDateChanged = false;
  if (body.expected_delivery_date !== undefined) {
    const raw = body.expected_delivery_date;
    if (raw === null || raw === "") {
      newExpectedDate = null;
    } else if (typeof raw !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      throw new HttpError("Expected delivery date must look like 2026-12-31");
    } else {
      const parsed = new Date(`${raw}T00:00:00Z`);
      if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== raw) {
        throw new HttpError("Expected delivery date is not a valid calendar date");
      }
      newExpectedDate = raw;
    }
    expectedDateChanged = newExpectedDate !== order.expected_delivery_date;
    if (expectedDateChanged) {
      sets.push("expected_delivery_date = ?");
      values.push(newExpectedDate);
      changed = true;
    }
  }
  let newDeliveryNote = order.delivery_note;
  if (body.delivery_note !== undefined) {
    const value = body.delivery_note === null ? "" : textValue(body.delivery_note, "Delivery note", 0, 500, true);
    newDeliveryNote = value || null;
    if (newDeliveryNote !== order.delivery_note) {
      sets.push("delivery_note = ?");
      values.push(newDeliveryNote);
      changed = true;
    }
  }
  let newTrackingNumber = order.courier_tracking_number;
  if (body.courier_tracking_number !== undefined) {
    const value = body.courier_tracking_number === null ? "" : textValue(body.courier_tracking_number, "Courier tracking number", 0, 80);
    if (value && !/^[A-Za-z0-9 ./#-]{1,80}$/.test(value)) throw new HttpError("Courier tracking number contains unsupported characters");
    newTrackingNumber = value || null;
    if (newTrackingNumber !== order.courier_tracking_number) {
      sets.push("courier_tracking_number = ?");
      values.push(newTrackingNumber);
      changed = true;
    }
  }
  if (!changed) throw new HttpError("No order changes were supplied", 409);
  if (sets.length) {
    statements.push(
      env.DB.prepare(
        `UPDATE orders SET ${sets.join(", ")}, fulfillment_updated_at = ?
         WHERE id = ? AND expected_delivery_date IS ? AND delivery_note IS ? AND courier_tracking_number IS ?`
      ).bind(...values, now, orderId, order.expected_delivery_date, order.delivery_note, order.courier_tracking_number),
      ...transitionAssertion(env, randomHex(16))
    );
    if (expectedDateChanged) {
      const text = newExpectedDate
        ? `Expected delivery date changed to ${newExpectedDate}.`
        : "Expected delivery date was removed.";
      statements.push(
        env.DB.prepare(
          "INSERT INTO order_tracking_history(order_id, status, event, note, at, admin_id) VALUES(?, ?, 'delivery_date', ?, ?, ?)"
        ).bind(orderId, body.status ?? order.fulfillment_status, text, now, owner.id),
        env.DB.prepare(
          "INSERT INTO customer_order_notifications(order_id, kind, text, created_at) VALUES(?, 'delivery_date', ?, ?)"
        ).bind(orderId, text, now)
      );
    }
  }
  statements.push(await audit(env, owner.id, "order_fulfillment", orderId));
  await env.DB.batch(statements);
  const updated = await getOrder(env, orderId);
  return {
    fulfillment_status: updated?.fulfillment_status,
    fulfillment_updated_at: updated?.fulfillment_updated_at,
    expected_delivery_date: updated?.expected_delivery_date,
    remaining_days: updated?.expected_delivery_date
      ? Math.floor((Date.parse(`${updated.expected_delivery_date}T00:00:00Z`) - Date.now()) / 86_400_000)
      : null,
    delivery_note: updated?.delivery_note,
    courier_tracking_number: updated?.courier_tracking_number
  };
}

async function dashboard(env: Env): Promise<JsonObject> {
  const count = async (sql: string, ...params: (string | number | null)[]) =>
    (await first<{ count: number }>(env.DB, sql, ...params))?.count ?? 0;
  const dateParts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(new Date());
  const part = (type: string) => dateParts.find((item) => item.type === type)?.value ?? "";
  const year = Number(part("year"));
  const month = Number(part("month"));
  const day = Number(part("day"));
  const indiaMidnight = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d) - 330 * 60 * 1000;
  const todayStart = indiaMidnight(year, month, day);
  const monthStart = indiaMidnight(year, month, 1);
  const seriesStart = new Date(Date.UTC(year, month - 1, day - 13));
  const series = new Map<string, { date: string; orders: number; revenue: number }>();
  for (let offset = 0; offset < 14; offset++) {
    const date = new Date(seriesStart.getTime() + offset * 86_400_000).toISOString().slice(0, 10);
    series.set(date, { date, orders: 0, revenue: 0 });
  }
  const [orders, pending, awaiting, customers, products, activeProducts, unread, pendingReviews, openReturns, messages, activeCoupons, lowStock, outOfStock] = await Promise.all([
    count("SELECT count(*) AS count FROM orders"),
    count("SELECT count(*) AS count FROM orders WHERE status IN ('PAYMENT_PENDING','PAID','CONFIRMED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY')"),
    count("SELECT count(*) AS count FROM orders WHERE status = 'PAYMENT_PENDING'"),
    count("SELECT count(*) AS count FROM customers"),
    count("SELECT count(*) AS count FROM products WHERE is_deleted = 0"),
    count("SELECT count(*) AS count FROM products WHERE is_deleted = 0 AND is_active = 1"),
    count("SELECT count(*) AS count FROM notifications WHERE is_read = 0"),
    count("SELECT count(*) AS count FROM reviews WHERE status = 'PENDING'"),
    count("SELECT count(*) AS count FROM return_requests WHERE status IN ('REQUESTED','APPROVED','RECEIVED')"),
    count("SELECT count(*) AS count FROM messages WHERE status = 'NEW'"),
    count("SELECT count(*) AS count FROM coupons WHERE is_archived = 0 AND is_active = 1"),
    count("SELECT count(*) AS count FROM variants v JOIN products p ON p.id = v.product_id WHERE p.is_deleted = 0 AND p.is_active = 1 AND v.is_removed = 0 AND v.stock <= coalesce((SELECT CAST(value AS INTEGER) FROM settings WHERE key='low_stock_threshold'), 5)"),
    count("SELECT count(*) AS count FROM variants v JOIN products p ON p.id = v.product_id WHERE p.is_deleted = 0 AND p.is_active = 1 AND v.is_removed = 0 AND v.stock = 0")
  ]);
  const byStatusRows = await all<{ status: string; n: number }>(env.DB, "SELECT status, count(*) AS n FROM orders GROUP BY status");
  const byStatus = Object.fromEntries(byStatusRows.map((row) => [row.status, row.n]));
  const revenue = await first<{ gross: number; refunded: number }>(
    env.DB,
    `SELECT coalesce(sum(CASE WHEN o.status IN ('PAID','CONFIRMED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY','DELIVERED') THEN o.total ELSE 0 END),0) AS gross,
            coalesce((SELECT sum(r.refund_amount) FROM return_requests r JOIN orders refunded_order ON refunded_order.id = r.order_id
                       WHERE r.status='REFUNDED' AND refunded_order.status IN ('PAID','CONFIRMED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY','DELIVERED')),0) AS refunded
       FROM orders o`
  );
  const revenueByPeriod = await first<{ today: number; month: number; orders_today: number }>(
    env.DB,
    `SELECT coalesce(sum(CASE WHEN created_at >= ? AND status IN (${PAID_STATUSES.map(() => "?").join(",")}) THEN total ELSE 0 END),0) AS today,
            coalesce(sum(CASE WHEN created_at >= ? AND status IN (${PAID_STATUSES.map(() => "?").join(",")}) THEN total ELSE 0 END),0) AS month,
            coalesce(sum(CASE WHEN created_at >= ? THEN 1 ELSE 0 END), 0) AS orders_today
       FROM orders`,
    new Date(todayStart).toISOString(),
    ...PAID_STATUSES,
    new Date(monthStart).toISOString(),
    ...PAID_STATUSES,
    new Date(todayStart).toISOString()
  );
  const seriesStartUtc = new Date(seriesStart.getTime() - 330 * 60 * 1000).toISOString();
  const seriesRows = await all<{ created_at: string; total: number; status: string }>(
    env.DB,
    "SELECT created_at, total, status FROM orders WHERE created_at >= ?",
    seriesStartUtc
  );
  for (const row of seriesRows) {
    const localParts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit",
      day: "2-digit"
    }).formatToParts(new Date(row.created_at));
    const localDate = `${localParts.find((item) => item.type === "year")?.value}-${localParts.find((item) => item.type === "month")?.value}-${localParts.find((item) => item.type === "day")?.value}`;
    const entry = series.get(localDate);
    if (!entry) continue;
    entry.orders++;
    if (PAID_STATUSES.includes(row.status as typeof PAID_STATUSES[number])) entry.revenue += row.total;
  }
  const threshold = await first<{ value: string }>(env.DB, "SELECT value FROM settings WHERE key = 'low_stock_threshold'");
  const recentOrders = await all<DbRow>(
    env.DB,
    "SELECT o.id, o.status, o.payment_status, o.total, o.created_at, c.name FROM orders o JOIN customers c ON c.id=o.customer_id ORDER BY o.created_at DESC LIMIT 6"
  );
  const topProducts = await all<DbRow>(
    env.DB,
    `SELECT i.name, i.sku, sum(i.qty) AS qty, sum(i.qty * i.unit_price) AS revenue
       FROM order_items i JOIN orders o ON o.id = i.order_id
      WHERE o.status IN ('PAID','CONFIRMED','PROCESSING','PACKED','SHIPPED','OUT_FOR_DELIVERY','DELIVERED')
      GROUP BY i.product_id ORDER BY qty DESC LIMIT 5`
  );
  return {
    total_orders: orders,
    pending_orders: pending,
    awaiting_payment: awaiting,
    accepted_orders: ["CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "OUT_FOR_DELIVERY"].reduce((sum, status) => sum + (Number(byStatus[status]) || 0), 0),
    completed_orders: byStatus.DELIVERED ?? 0,
    cancelled_orders: (byStatus.CANCELLED ?? 0) + (byStatus.PAYMENT_REJECTED ?? 0),
    revenue: Math.max(0, (revenue?.gross ?? 0) - (revenue?.refunded ?? 0)),
    gross_revenue: revenue?.gross ?? 0,
    refunded: revenue?.refunded ?? 0,
    revenue_today: revenueByPeriod?.today ?? 0,
    revenue_month: revenueByPeriod?.month ?? 0,
    orders_today: revenueByPeriod?.orders_today ?? 0,
    customers,
    products,
    active_products: activeProducts,
    low_stock: lowStock,
    out_of_stock: outOfStock,
    low_stock_threshold: Number(threshold?.value ?? 5),
    by_status: byStatus,
    series: [...series.values()],
    pending_reviews: pendingReviews,
    open_returns: openReturns,
    new_messages: messages,
    unread_alerts: unread,
    active_coupons: activeCoupons,
    recent_orders: recentOrders,
    top_products: topProducts
  };
}

async function lowStock(env: Env): Promise<JsonObject> {
  const threshold = await first<{ value: string }>(env.DB, "SELECT value FROM settings WHERE key = 'low_stock_threshold'");
  const limit = Number(threshold?.value ?? 5);
  const items = await all<DbRow>(
    env.DB,
    `SELECT v.id AS variant_id, p.id AS product_id, p.sku, p.name, v.color, v.size, v.stock
       FROM variants v JOIN products p ON p.id = v.product_id
      WHERE p.is_deleted = 0 AND p.is_active = 1 AND v.is_removed = 0 AND v.stock <= ?
      ORDER BY v.stock, lower(p.name), v.color, v.size LIMIT 500`,
    limit
  );
  return { threshold: limit, items };
}

async function publicReview(env: Env, body: JsonObject, request: Request): Promise<JsonObject> {
  await takeRateLimit(env.DB, requestKey(request, "review"), 10, 3600);
  let order: { id: string; fulfillment_status: string; name: string } | null;
  if (typeof body.tracking_token === "string") {
    const token = customerTrackingToken(body.tracking_token);
    order = await first(env.DB, "SELECT o.id, o.fulfillment_status, c.name FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.tracking_token = ?", token);
  } else {
    const id = typeof body.order_id === "string" ? body.order_id.toUpperCase() : "";
    const phone = typeof body.phone === "string" ? body.phone : "";
    order = await first(env.DB, "SELECT o.id, o.fulfillment_status, c.name FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.id = ? AND c.phone = ?", id, phone);
  }
  if (!order) throw new HttpError("No order matches that number and mobile", 404);
  if (order.fulfillment_status !== "DELIVERED") throw new HttpError("You can review items once the order is delivered.", 403);
  const productId = typeof body.product_id === "string" ? body.product_id : "";
  const purchased = await first<{ present: number }>(
    env.DB,
    "SELECT 1 AS present FROM order_items WHERE order_id = ? AND product_id = ? LIMIT 1",
    order.id,
    productId
  );
  if (!purchased) throw new HttpError("That product is not in this order");
  const rating = intValue(body.rating, "Rating", 1, 5);
  const review = textValue(body.body, "Review", 5, 1000, true);
  try {
    await env.DB.batch([
      env.DB.prepare("INSERT INTO reviews(product_id, order_id, customer_name, rating, body, status, created_at) VALUES(?, ?, ?, ?, ?, 'PENDING', ?)")
        .bind(productId, order.id, order.name, rating, review, isoNow()),
      await notify(env, "review", `New ${rating}-star review from ${order.name} awaiting moderation.`, order.id)
    ]);
  } catch (error) {
    if (error instanceof Error && /UNIQUE constraint failed: reviews/.test(error.message)) {
      throw new HttpError("You have already reviewed this item for this order", 409);
    }
    throw error;
  }
  return { stored: true, note: "Thank you. Your review appears after the store approves it." };
}

async function publicReturn(env: Env, body: JsonObject, request: Request): Promise<JsonObject> {
  await takeRateLimit(env.DB, requestKey(request, "return"), 10, 3600);
  let order: { id: string; fulfillment_status: string } | null;
  if (typeof body.tracking_token === "string") {
    order = await first(env.DB, "SELECT id, fulfillment_status FROM orders WHERE tracking_token = ?", customerTrackingToken(body.tracking_token));
  } else {
    order = await first(
      env.DB,
      "SELECT o.id, o.fulfillment_status FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.id = ? AND c.phone = ?",
      typeof body.order_id === "string" ? body.order_id.toUpperCase() : "",
      typeof body.phone === "string" ? body.phone : ""
    );
  }
  if (!order) throw new HttpError("No order matches that number and mobile", 404);
  if (order.fulfillment_status !== "DELIVERED") throw new HttpError("Returns can be requested once the order is delivered.", 403);
  const reason = textValue(body.reason, "Reason", 5, 500, true);
  const items = await validateReturnItems(env, order.id, body.items);
  const now = isoNow();
  const result = await env.DB.prepare(
    "INSERT INTO return_requests(order_id, kind, items, reason, status, created_at, updated_at) VALUES(?, 'RETURN', ?, ?, 'REQUESTED', ?, ?)"
  ).bind(order.id, JSON.stringify(items), reason, now, now).run();
  await (await notify(env, "return", `Return requested for ${order.id}.`, order.id)).run();
  return { id: Number(result.meta.last_row_id), status: "REQUESTED" };
}

async function validateReturnItems(env: Env, orderId: string, rawItems: unknown): Promise<JsonObject[]> {
  const items = await all<{ id: number; qty: number; name: string; size: string; color: string }>(
    env.DB,
    "SELECT id, qty, name, size, color FROM order_items WHERE order_id = ?",
    orderId
  );
  const itemMap = new Map(items.map((item) => [item.id, item]));
  if (!Array.isArray(rawItems) || !rawItems.length) throw new HttpError("Choose at least one item");
  const taken = new Map<number, number>();
  const previous = await all<{ items: string }>(
    env.DB,
    "SELECT items FROM return_requests WHERE order_id = ? AND kind = 'RETURN' AND status != 'REJECTED'",
    orderId
  );
  for (const row of previous) {
    const recorded = safeJson(row.items, []);
    if (Array.isArray(recorded)) {
      for (const item of recorded) {
        if (isObject(item) && typeof item.item_id === "number" && typeof item.qty === "number") {
          taken.set(item.item_id, (taken.get(item.item_id) ?? 0) + item.qty);
        }
      }
    }
  }
  const result: JsonObject[] = [];
  for (const raw of rawItems) {
    if (!isObject(raw)) throw new HttpError("Invalid item or quantity");
    const itemId = intValue(raw.item_id, "Item", 1);
    const qty = intValue(raw.qty, "Quantity", 1);
    const item = itemMap.get(itemId);
    if (!item) throw new HttpError("Invalid item or quantity");
    if (qty + (taken.get(itemId) ?? 0) > item.qty) throw new HttpError(`You cannot return more than was ordered (${item.name})`);
    taken.set(itemId, (taken.get(itemId) ?? 0) + qty);
    result.push({ item_id: itemId, qty, name: item.name, size: item.size, color: item.color });
  }
  return result;
}

async function publicMessage(env: Env, body: JsonObject, request: Request): Promise<JsonObject> {
  await takeRateLimit(env.DB, requestKey(request, "message"), 5, 3600);
  const name = textValue(body.name, "Name", 2, 60);
  const phone = typeof body.phone === "string" ? body.phone.trim() : "";
  const email = typeof body.email === "string" ? body.email.trim() : "";
  if (phone && !/^[6-9]\d{9}$/.test(phone)) throw new HttpError("Enter a valid 10-digit mobile number");
  if (email && !/^\S+@\S+\.\S+$/.test(email)) throw new HttpError("Enter a valid email");
  if (!phone && !email) throw new HttpError("Add a mobile number or email so the store can reply");
  const subject = textValue(body.subject, "Subject", 3, 100);
  const message = textValue(body.body, "Message", 10, 2000, true);
  const now = isoNow();
  await env.DB.batch([
    env.DB.prepare(
      "INSERT INTO messages(name, phone, email, subject, body, status, created_at, updated_at) VALUES(?, ?, ?, ?, ?, 'NEW', ?, ?)"
    ).bind(name, phone || null, email || null, subject, message, now, now),
    await notify(env, "message", `New message from ${name}: ${subject}`)
  ]);
  return { stored: true };
}

async function publicRoute(
  env: Env,
  request: Request,
  url: URL,
  body: JsonObject
): Promise<Response | null> {
  const method = request.method;
  const path = url.pathname;
  if (method === "GET" && path === "/api/products") {
    return jsonResponse(await productsWithVariants(env), 200, env);
  }
  if (method === "GET" && path === "/api/settings") {
    return jsonResponse(await readPublicSettings(env), 200, env);
  }
  if (method === "GET" && path === "/api/campaigns") {
    return jsonResponse(await publicCampaigns(env), 200, env);
  }
  if (method === "GET" && path === "/api/offers") {
    return jsonResponse(await publicOffers(env), 200, env);
  }
  if (method === "POST" && path === "/api/quote") {
    return jsonResponse((await quoteCart(env, body.items, body.coupon, isObject(body.customer) ? body.customer.phone : body.phone, false)).quote, 200, env);
  }
  if (method === "POST" && path === "/api/coupons/validate") {
    return jsonResponse(await validateCouponRequest(env, body), 200, env);
  }
  if (method === "POST" && path === "/api/orders") {
    sameOriginMutation(request);
    return jsonResponse(await placeOrder(env, body), 201, env);
  }
  if (method === "GET" && path === "/api/orders/track") {
    await takeRateLimit(env.DB, requestKey(request, "customer_tracking"), 120, 60);
    return jsonResponse(await customerTracking(env, url.searchParams.get("token")), 200, env);
  }
  if (method === "POST" && path === "/api/orders/tracking/notifications/read") {
    sameOriginMutation(request);
    await takeRateLimit(env.DB, requestKey(request, "tracking_read"), 60, 60);
    const tracking = await customerTracking(env, body.token);
    const orderId = String(tracking.id);
    if (body.id !== undefined) {
      const notificationId = intValue(body.id, "Notification ID", 1);
      await run(env.DB, "UPDATE customer_order_notifications SET is_read = 1 WHERE order_id = ? AND id = ?", orderId, notificationId);
    } else {
      await run(env.DB, "UPDATE customer_order_notifications SET is_read = 1 WHERE order_id = ? AND is_read = 0", orderId);
    }
    const count = await first<{ count: number }>(
      env.DB,
      "SELECT count(*) AS count FROM customer_order_notifications WHERE order_id = ? AND is_read = 0",
      orderId
    );
    return jsonResponse({ ok: true, unread_count: count?.count ?? 0 }, 200, env);
  }
  const proofMatch = path.match(/^\/api\/orders\/([\w-]+)\/proof$/);
  if (method === "POST" && proofMatch) {
    sameOriginMutation(request);
    return jsonResponse(await uploadPaymentProof(env, request, body, proofMatch[1]), 201, env);
  }
  if (method === "GET" && path === "/api/reviews") {
    const rows = await all<DbRow>(
      env.DB,
      `SELECT p.sku, r.rating, r.body, r.customer_name, r.created_at AS at
         FROM reviews r JOIN products p ON p.id = r.product_id
        WHERE r.status = 'APPROVED' AND p.is_deleted = 0 ORDER BY r.id DESC LIMIT 500`
    );
    return jsonResponse(rows.map((row) => ({ sku: row.sku, rating: row.rating, body: row.body, name: String(row.customer_name || "Customer").split(/\s+/)[0], at: row.at })), 200, env);
  }
  if (method === "POST" && path === "/api/reviews") {
    sameOriginMutation(request);
    return jsonResponse(await publicReview(env, body, request), 201, env);
  }
  if (method === "POST" && path === "/api/returns") {
    sameOriginMutation(request);
    return jsonResponse(await publicReturn(env, body, request), 201, env);
  }
  if (method === "POST" && path === "/api/messages") {
    sameOriginMutation(request);
    return jsonResponse(await publicMessage(env, body, request), 201, env);
  }
  if (path.startsWith("/api/payments/razorpay/")) {
    return jsonResponse({ error: "Online payment is not configured yet." }, 503, env);
  }
  return null;
}

async function readOwnerCustomers(env: Env, url: URL): Promise<JsonObject> {
  const q = url.searchParams.get("q")?.trim();
  const where = q ? "WHERE name LIKE ? OR phone LIKE ? OR email LIKE ?" : "";
  const params = q ? [`%${q}%`, `%${q}%`, `%${q}%`] : [];
  const orderBy = ({ name: "lower(name)", orders: "orders DESC, id", spent: "spent DESC, id" } as Record<string, string>)[url.searchParams.get("sort") ?? ""] ?? "id DESC";
  return pagedRows(
    env,
    `SELECT c.id, c.name, c.phone, c.email, c.created_at,
            (SELECT count(*) FROM orders o WHERE o.customer_id = c.id) AS orders,
            (SELECT coalesce(sum(total),0) FROM orders o WHERE o.customer_id = c.id AND o.status NOT IN ('CANCELLED','PAYMENT_REJECTED')) AS spent,
            (SELECT max(created_at) FROM orders o WHERE o.customer_id = c.id) AS last_order
       FROM customers c ${where} ORDER BY ${orderBy}`,
    `SELECT count(*) AS total FROM customers ${where}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page")
  );
}

async function createCoupon(env: Env, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const name = textValue(body.name, "Name", 1, 80);
  const code = textValue(body.code, "Code", 3, 20).toUpperCase();
  if (!/^[A-Z0-9]{3,20}$/.test(code)) throw new HttpError("Code: 3 to 20 letters or digits");
  const type = body.discount_type;
  if (!["percent", "fixed", "free_shipping"].includes(String(type))) throw new HttpError("Choose a discount type");
  const value = intValue(body.discount_value ?? 0, "Discount value", type === "free_shipping" ? 0 : 1, type === "percent" ? 100 : 50_000_000);
  const minAmount = intValue(body.minimum_order_amount ?? 0, "Minimum order amount");
  const maxDiscount = intValue(body.maximum_discount ?? 0, "Maximum discount");
  const usageLimit = intValue(body.global_usage_limit ?? 0, "Global usage limit");
  const perCustomerLimit = intValue(body.per_customer_limit ?? 0, "Per customer limit");
  const startsAt = normalizeDate(body.starts_at, false);
  const expiresAt = normalizeDate(body.expires_at, true);
  if (startsAt && expiresAt && expiresAt < startsAt) throw new HttpError("The expiry date cannot be before the start date");
  const now = isoNow();
  await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO coupons(name, code, discount_type, discount_value, minimum_order_amount, maximum_discount,
       global_usage_limit, per_customer_limit, starts_at, expires_at, is_active, created_at, updated_at)
       VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(name, code, type as string, value, minAmount, maxDiscount, usageLimit, perCustomerLimit, startsAt, expiresAt, body.is_active === false ? 0 : 1, now, now),
    await audit(env, owner.id, "coupon_create", code)
  ]);
  const coupon = await first<{ id: number }>(env.DB, "SELECT id FROM coupons WHERE code = ?", code);
  const coupons = await couponList(env);
  return coupons.find((item) => item.id === coupon?.id) ?? {};
}

function normalizeDate(value: unknown, end: boolean): string | null {
  if (value === undefined || value === null || value === "") return null;
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value) || !Number.isFinite(Date.parse(`${value}T00:00:00Z`))) {
    throw new HttpError("Dates must look like 2026-12-31");
  }
  return `${value}T${end ? "23:59:59" : "00:00:00"}Z`;
}

async function updateCoupon(env: Env, owner: OwnerSession, id: number, method: string, body: JsonObject): Promise<JsonObject> {
  const current = await first<DbRow>(env.DB, "SELECT * FROM coupons WHERE id = ?", id);
  if (!current) throw new HttpError("Coupon not found", 404);
  if (method === "DELETE") {
    await env.DB.batch([
      env.DB.prepare("UPDATE coupons SET is_archived = 1, is_active = 0, updated_at = ? WHERE id = ?").bind(isoNow(), id),
      await audit(env, owner.id, "coupon_archive", String(id))
    ]);
    return { archived: true, note: "Redemption history is kept." };
  }
  const sets: string[] = [];
  const values: (string | number | null)[] = [];
  for (const key of ["discount_value", "minimum_order_amount", "maximum_discount", "global_usage_limit", "per_customer_limit"] as const) {
    if (body[key] !== undefined) {
      const val = intValue(body[key], key, key === "discount_value" && current.discount_type !== "free_shipping" ? 1 : 0);
      if (key === "discount_value" && current.discount_type === "percent" && val > 100) throw new HttpError("Percentage must be 1 to 100");
      if (key === "discount_value" && current.discount_type === "free_shipping") throw new HttpError("A free-shipping coupon has no discount value");
      sets.push(`${key} = ?`);
      values.push(val);
    }
  }
  if (body.name !== undefined) {
    sets.push("name = ?");
    values.push(textValue(body.name, "Name", 1, 80));
  }
  if (body.is_active !== undefined) {
    if (typeof body.is_active !== "boolean") throw new HttpError("is_active must be true or false");
    sets.push("is_active = ?");
    values.push(body.is_active ? 1 : 0);
  }
  if (body.starts_at !== undefined) {
    sets.push("starts_at = ?");
    values.push(normalizeDate(body.starts_at, false));
  }
  if (body.expires_at !== undefined) {
    sets.push("expires_at = ?");
    values.push(normalizeDate(body.expires_at, true));
  }
  if (!sets.length) return { ...current };
  sets.push("updated_at = ?");
  values.push(isoNow());
  values.push(id);
  await env.DB.batch([
    env.DB.prepare(`UPDATE coupons SET ${sets.join(", ")} WHERE id = ?`).bind(...values),
    await audit(env, owner.id, "coupon_update", String(id))
  ]);
  return (await couponList(env)).find((coupon) => coupon.id === id) ?? {};
}

async function ownerReturnList(env: Env, url: URL): Promise<JsonObject> {
  const where = ["1 = 1"];
  const params: (string | number | null)[] = [];
  const status = url.searchParams.get("status");
  if (status) {
    if (!["REQUESTED", "APPROVED", "RECEIVED", "REFUNDED", "REJECTED"].includes(status)) throw new HttpError("Unknown status");
    where.push("r.status = ?");
    params.push(status);
  }
  const query = url.searchParams.get("q")?.trim();
  if (query) {
    where.push("(r.order_id LIKE ? OR c.name LIKE ? OR c.phone LIKE ?)");
    params.push(`%${query}%`, `%${query}%`, `%${query}%`);
  }
  const whereSql = where.join(" AND ");
  const result = await pagedRows(
    env,
    `SELECT r.*, c.name, c.phone, o.total AS order_total, o.payment_status
       FROM return_requests r JOIN orders o ON o.id = r.order_id JOIN customers c ON c.id = o.customer_id
      WHERE ${whereSql} ORDER BY r.id DESC`,
    `SELECT count(*) AS total FROM return_requests r JOIN orders o ON o.id = r.order_id JOIN customers c ON c.id = o.customer_id WHERE ${whereSql}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page"),
    25
  );
  result.items = (result.items as DbRow[]).map((item) => ({ ...item, items: safeJson(String(item.items ?? "[]"), []) }));
  return result;
}

async function ownerReturnCreate(env: Env, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const orderId = typeof body.order_id === "string" ? body.order_id.toUpperCase() : "";
  const order = await first<{ id: string; status: string; payment_status: string; fulfillment_status: string }>(
    env.DB,
    "SELECT id, status, payment_status, fulfillment_status FROM orders WHERE id = ?",
    orderId
  );
  if (!order) throw new HttpError("Order not found", 404);
  const kind = body.kind ?? "RETURN";
  if (kind === "RETURN" && order.fulfillment_status !== "DELIVERED") throw new HttpError("Returns can only be logged for delivered orders");
  if (kind === "CANCELLED_ORDER" && !(order.status === "CANCELLED" && order.payment_status === "VERIFIED")) {
    throw new HttpError("A cancelled-order refund needs a cancelled order whose payment was verified");
  }
  if (kind !== "RETURN" && kind !== "CANCELLED_ORDER") throw new HttpError("Unknown refund type");
  const reason = textValue(body.reason, "Reason", 5, 500, true);
  const items = kind === "RETURN" ? await validateReturnItems(env, orderId, body.items) : [];
  const allItems = kind === "CANCELLED_ORDER"
    ? await all<DbRow>(env.DB, "SELECT id AS item_id, qty, name, size, color FROM order_items WHERE order_id = ?", orderId)
    : items;
  const now = isoNow();
  const result = await env.DB.prepare(
    "INSERT INTO return_requests(order_id, kind, items, reason, status, created_at, updated_at) VALUES(?, ?, ?, ?, 'APPROVED', ?, ?)"
  ).bind(orderId, kind, JSON.stringify(allItems), reason, now, now).run();
  const id = Number(result.meta.last_row_id);
  await (await audit(env, owner.id, "return_create", `#${id} ${orderId} ${kind}`)).run();
  return await first<DbRow>(env.DB, "SELECT * FROM return_requests WHERE id = ?", id) ?? {};
}

async function updateReturn(env: Env, owner: OwnerSession, id: number, body: JsonObject): Promise<JsonObject> {
  const row = await first<{
    id: number; order_id: string; kind: string; items: string; status: string; refund_amount: number;
    refund_method: string | null; refund_ref: string | null; restocked: number; owner_note: string | null;
  }>(env.DB, "SELECT * FROM return_requests WHERE id = ?", id);
  if (!row) throw new HttpError("Return not found", 404);
  const nextByStatus: Record<string, string[]> = {
    REQUESTED: ["APPROVED", "REJECTED"],
    APPROVED: row.kind === "RETURN" ? ["RECEIVED", "REJECTED"] : ["REFUNDED", "REJECTED"],
    RECEIVED: ["REFUNDED"]
  };
  const next = body.status;
  if (next === undefined || next === row.status) {
    if (body.note === undefined) throw new HttpError("Nothing to update");
    const note = textValue(body.note, "Note", 0, 300, true);
    await env.DB.batch([
      env.DB.prepare("UPDATE return_requests SET owner_note = ?, updated_at = ? WHERE id = ?").bind(note, isoNow(), id),
      await audit(env, owner.id, "return_note", `#${id} ${row.order_id}`)
    ]);
  } else {
    if (typeof next !== "string" || !nextByStatus[row.status]?.includes(next)) {
      throw new HttpError(`Cannot change ${row.status} to ${String(next)}`);
    }
    const order = await first<{ payment_status: string; total: number }>(env.DB, "SELECT payment_status, total FROM orders WHERE id = ?", row.order_id);
    let refundAmount = row.refund_amount;
    let refundMethod = row.refund_method;
    let refundRef = row.refund_ref;
    let restocked = row.restocked;
    if (next === "RECEIVED" && body.restock === true && !restocked) {
      const returnItems = safeJson(row.items, []) as JsonObject[];
      const statements: D1PreparedStatement[] = [];
      for (const item of returnItems) {
        const orderItem = await first<{ variant_id: number }>(env.DB, "SELECT variant_id FROM order_items WHERE id = ?", Number(item.item_id));
        if (orderItem) statements.push(env.DB.prepare("UPDATE variants SET stock = stock + ? WHERE id = ?").bind(Number(item.qty), orderItem.variant_id));
      }
      if (statements.length) await env.DB.batch(statements);
      restocked = 1;
    }
    if (next === "REFUNDED") {
      if (order?.payment_status !== "VERIFIED") throw new HttpError("This order has no verified payment to refund");
      refundAmount = intValue(body.refund_amount, "Refund amount", 1);
      refundMethod = typeof body.refund_method === "string" ? body.refund_method : null;
      if (!["UPI", "Bank transfer", "Cash", "Store credit", "Other"].includes(refundMethod ?? "")) throw new HttpError("Choose how the refund was paid");
      refundRef = typeof body.refund_ref === "string" ? body.refund_ref.trim().slice(0, 60) : "";
      const previous = await first<{ total: number }>(
        env.DB,
        "SELECT coalesce(sum(refund_amount),0) AS total FROM return_requests WHERE order_id = ? AND status = 'REFUNDED' AND id != ?",
        row.order_id,
        id
      );
      if (refundAmount > (order?.total ?? 0) - (previous?.total ?? 0)) throw new HttpError("That is more than is left to refund on this order");
    }
    const note = body.note === undefined ? null : textValue(body.note, "Note", 0, 300, true);
    await env.DB.batch([
      env.DB.prepare(
        `UPDATE return_requests SET status = ?, refund_amount = ?, refund_method = ?, refund_ref = ?,
         restocked = ?, owner_note = coalesce(?, owner_note), updated_at = ? WHERE id = ?`
      ).bind(next, refundAmount, refundMethod, refundRef, restocked, note, isoNow(), id),
      await audit(env, owner.id, `return_${next.toLowerCase()}`, `#${id} ${row.order_id}`)
    ]);
  }
  const updated = await first<DbRow>(env.DB, "SELECT * FROM return_requests WHERE id = ?", id);
  return { ...(updated ?? {}), items: safeJson(String(updated?.items ?? "[]"), []) };
}

async function ownerListReviews(env: Env, url: URL): Promise<JsonObject> {
  const where = ["1 = 1"];
  const params: (string | number | null)[] = [];
  for (const key of ["status", "rating"] as const) {
    const value = url.searchParams.get(key);
    if (!value) continue;
    if (key === "status" && !["PENDING", "APPROVED", "REJECTED"].includes(value)) throw new HttpError("Unknown status");
    if (key === "rating" && !/^[1-5]$/.test(value)) throw new HttpError("Unknown rating");
    where.push(`r.${key} = ?`);
    params.push(key === "rating" ? Number(value) : value);
  }
  const query = url.searchParams.get("q")?.trim();
  if (query) {
    where.push("(r.customer_name LIKE ? OR r.body LIKE ? OR p.name LIKE ? OR p.sku LIKE ?)");
    params.push(`%${query}%`, `%${query}%`, `%${query}%`, `%${query}%`);
  }
  const whereSql = where.join(" AND ");
  return pagedRows(
    env,
    `SELECT r.id, r.order_id, r.customer_name, r.rating, r.body, r.status, r.owner_note, r.created_at,
            p.name AS product_name, p.sku
       FROM reviews r JOIN products p ON p.id = r.product_id WHERE ${whereSql} ORDER BY r.id DESC`,
    `SELECT count(*) AS total FROM reviews r JOIN products p ON p.id = r.product_id WHERE ${whereSql}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page")
  );
}

async function ownerMessages(env: Env, url: URL): Promise<JsonObject> {
  const where: string[] = [];
  const params: (string | number | null)[] = [];
  const status = url.searchParams.get("status");
  if (status) {
    if (!["NEW", "READ", "REPLIED", "CLOSED"].includes(status)) throw new HttpError("Unknown status");
    where.push("status = ?");
    params.push(status);
  }
  const query = url.searchParams.get("q")?.trim();
  if (query) {
    where.push("(name LIKE ? OR phone LIKE ? OR email LIKE ? OR subject LIKE ? OR body LIKE ?)");
    params.push(...Array(5).fill(`%${query}%`));
  }
  const whereSql = where.length ? `WHERE ${where.join(" AND ")}` : "";
  return pagedRows(
    env,
    `SELECT * FROM messages ${whereSql} ORDER BY id DESC`,
    `SELECT count(*) AS total FROM messages ${whereSql}`,
    params,
    url.searchParams.get("page"),
    url.searchParams.get("per_page")
  );
}

async function ownerNotifications(env: Env, url: URL): Promise<DbRow[]> {
  const where: string[] = [];
  const params: (string | number | null)[] = [];
  const since = url.searchParams.get("since");
  if (since) {
    where.push("id > ?");
    params.push(intValue(Number(since), "Since", 0, 1_000_000_000_000));
  }
  if (url.searchParams.get("unread") === "1") where.push("is_read = 0");
  return all<DbRow>(
    env.DB,
    `SELECT * FROM notifications ${where.length ? `WHERE ${where.join(" AND ")}` : ""} ORDER BY id DESC LIMIT 100`,
    ...params
  );
}

async function updateOwnerSettings(env: Env, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const allowed = new Set([
    "low_stock_threshold", "store_name", "phone", "whatsapp", "email", "address",
    "opening_hours", "map_url", "return_policy", "announcement", "shipping_fee", "free_shipping_threshold"
  ]);
  const entries = Object.entries(body);
  const statements: D1PreparedStatement[] = [];
  for (const [key, raw] of entries) {
    if (!allowed.has(key)) throw new HttpError(`Unknown setting ${key}`);
    const value = String(raw ?? "").trim();
    if (["shipping_fee", "free_shipping_threshold"].includes(key) && !/^\d{1,9}$/.test(value)) {
      throw new HttpError(`${key} must be a whole number of paise`);
    }
    if (key === "whatsapp" && value && !/^\d{10,15}$/.test(value)) throw new HttpError("WhatsApp: digits with country code, no spaces or +");
    if (key === "low_stock_threshold" && !/^\d{1,4}$/.test(value)) throw new HttpError("Low-stock level must be a whole number from 0 to 9999");
    if (key === "email" && value && !/^\S+@\S+\.\S+$/.test(value)) throw new HttpError("Enter a valid email address");
    if (key === "phone" && value && !/^[0-9+() -]{6,20}$/.test(value)) throw new HttpError("Phone: digits, spaces, + ( ) and - only");
    if (key === "map_url" && value && !value.startsWith("https://")) throw new HttpError("The map link must start with https://");
    if (key === "store_name" && value && value.length < 2) throw new HttpError("The store name needs at least 2 characters");
    if (value.length > 2000) throw new HttpError(`${key} is too long`);
    statements.push(env.DB.prepare(
      "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
    ).bind(key, value));
  }
  statements.push(await audit(env, owner.id, "settings_update", entries.map(([key]) => key).join(",")));
  await env.DB.batch(statements);
  return readPublicSettings(env);
}

async function createCampaign(env: Env, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const title = textValue(body.title, "Title", 1, 100);
  const description = typeof body.description === "string" ? body.description.trim().slice(0, 500) : "";
  const discountText = typeof body.discount_text === "string" ? body.discount_text.trim().slice(0, 100) : "";
  const position = body.position === undefined ? "home_top" : body.position;
  if (position !== "home_top") throw new HttpError("Unknown banner position");
  const startsAt = normalizeDate(body.starts_at, false);
  const endsAt = normalizeDate(body.ends_at, true);
  if (!startsAt || !endsAt || endsAt < startsAt) throw new HttpError("Set a start date and an end date that is not before it");
  const banner = typeof body.banner_image === "string" ? body.banner_image.trim() : "";
  if ((banner && !(banner.startsWith("/") || banner.startsWith("https://"))) || banner.length > 500) {
    throw new HttpError("Banner image must be a /path or an https:// link");
  }
  const now = isoNow();
  const result = await env.DB.prepare(
    `INSERT INTO campaigns(title, description, banner_image, discount_text, position, starts_at, ends_at, is_active, created_at)
     VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)`
  ).bind(title, description, banner || null, discountText, position, startsAt, endsAt, body.is_active === false ? 0 : 1, now).run();
  const id = Number(result.meta.last_row_id);
  await (await audit(env, owner.id, "campaign_create", title)).run();
  return await first<DbRow>(env.DB, "SELECT * FROM campaigns WHERE id = ?", id) ?? {};
}

async function ownerCampaignUpdate(env: Env, owner: OwnerSession, id: number, method: string, body: JsonObject): Promise<JsonObject> {
  const current = await first<DbRow>(env.DB, "SELECT * FROM campaigns WHERE id = ?", id);
  if (!current) throw new HttpError("Campaign not found", 404);
  if (method === "DELETE") {
    await env.DB.batch([
      env.DB.prepare("DELETE FROM campaigns WHERE id = ?").bind(id),
      await audit(env, owner.id, "campaign_delete", String(id))
    ]);
    return { deleted: true };
  }
  const fields: Record<string, string> = {
    is_active: "is_active", title: "title", description: "description", discount_text: "discount_text", banner_image: "banner_image"
  };
  const sets: string[] = [];
  const values: (string | number | null)[] = [];
  for (const [key, column] of Object.entries(fields)) {
    if (body[key] === undefined) continue;
    let value: string | number | null;
    if (key === "is_active") {
      if (typeof body[key] !== "boolean") throw new HttpError("is_active must be true or false");
      value = body[key] ? 1 : 0;
    } else if (key === "title") value = textValue(body[key], "Title", 1, 100);
    else if (key === "description") value = textValue(body[key], "Description", 0, 500, true);
    else if (key === "discount_text") value = textValue(body[key], "Discount text", 0, 100);
    else {
      const banner = textValue(body[key], "Banner image", 0, 500);
      if (banner && !(banner.startsWith("/") || banner.startsWith("https://"))) throw new HttpError("Banner image must be a /path or an https:// link");
      value = banner || null;
    }
    sets.push(`${column} = ?`);
    values.push(value);
  }
  if (body.starts_at !== undefined || body.ends_at !== undefined) {
    const starts = normalizeDate(body.starts_at ?? String(current.starts_at).slice(0, 10), false);
    const ends = normalizeDate(body.ends_at ?? String(current.ends_at).slice(0, 10), true);
    if (!starts || !ends || ends < starts) throw new HttpError("Set a start date and an end date that is not before it");
    sets.push("starts_at = ?", "ends_at = ?");
    values.push(starts, ends);
  }
  if (sets.length) {
    values.push(id);
    await env.DB.batch([
      env.DB.prepare(`UPDATE campaigns SET ${sets.join(", ")} WHERE id = ?`).bind(...values),
      await audit(env, owner.id, "campaign_update", String(id))
    ]);
  }
  return await first<DbRow>(env.DB, "SELECT * FROM campaigns WHERE id = ?", id) ?? {};
}

interface ParsedOffer {
  name: string;
  description: string;
  kind: "PRODUCT" | "COMBO";
  discount_type: "percent" | "fixed" | "bundle_price" | "cheapest_free";
  discount_value: number;
  scope: JsonObject;
  groups: JsonObject[];
  starts_at: string;
  ends_at: string;
  max_uses: number;
  allow_coupon: number;
}

function offerTimestamp(value: unknown): number {
  if (typeof value !== "string" || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)) {
    throw new HttpError("Dates must include a time zone");
  }
  const timestamp = Date.parse(value);
  if (!Number.isFinite(timestamp)) throw new HttpError("Enter a valid date and time");
  return timestamp;
}

async function offerSpec(env: Env, source: unknown): Promise<JsonObject> {
  if (!isObject(source)) throw new HttpError("Choose the eligible products or categories");
  const rawProducts = source.products ?? [];
  const rawCategories = source.categories ?? [];
  if (!Array.isArray(rawProducts) || !Array.isArray(rawCategories) || rawProducts.length > 300 || rawCategories.length > 30) {
    throw new HttpError("Invalid product or category list");
  }
  if (rawProducts.some((value) => typeof value !== "string") || rawCategories.some((value) => typeof value !== "string")) {
    throw new HttpError("Invalid product or category list");
  }
  const products = [...new Set(rawProducts as string[])].sort();
  const categories = [...new Set(rawCategories as string[])];
  if (products.length) {
    const placeholders = products.map(() => "?").join(", ");
    const found = await all<{ id: string }>(
      env.DB,
      `SELECT id FROM products WHERE is_deleted = 0 AND id IN (${placeholders})`,
      ...products
    );
    if (found.length !== products.length) throw new HttpError("One of the selected products no longer exists");
  }
  const canonicalCategories = new Map(
    (await all<{ name: string }>(env.DB, "SELECT name FROM categories WHERE parent_id IS NULL"))
      .map((row) => [row.name.toLocaleLowerCase("en-US"), row.name])
  );
  const normalizedCategories = categories.map((category) => {
    const canonical = canonicalCategories.get(category.toLocaleLowerCase("en-US"));
    if (!canonical) throw new HttpError("One of the selected categories does not exist");
    return canonical;
  }).sort();
  const result: JsonObject = { products, categories: normalizedCategories };
  if (source.all === true) result.all = true;
  if (!products.length && !normalizedCategories.length && result.all !== true) {
    throw new HttpError("Choose at least one product or category");
  }
  return result;
}

async function parseOffer(env: Env, body: JsonObject): Promise<ParsedOffer> {
  const name = textValue(body.name, "Name", 3, 80);
  const description = body.description === undefined ? "" : textValue(body.description, "Description", 0, 300, true);
  if (body.kind !== "PRODUCT" && body.kind !== "COMBO") throw new HttpError("Choose a product offer or a combo offer");
  const kind = body.kind;
  const discountType = body.discount_type;
  const allowed = kind === "PRODUCT" ? ["percent", "fixed"] : ["percent", "fixed", "bundle_price", "cheapest_free"];
  if (typeof discountType !== "string" || !allowed.includes(discountType)) {
    throw new HttpError("That discount type is not available for this offer type");
  }
  const discountValue = intValue(body.discount_value, "Discount value", 0, 50_000_000);
  if (discountType === "percent" && (discountValue < 1 || discountValue > 95)) {
    throw new HttpError("Percentage must be between 1 and 95");
  }
  if (["fixed", "bundle_price"].includes(discountType) && discountValue < 100) {
    throw new HttpError(discountType === "fixed" ? "Fixed discount must be at least Rs 1" : "Bundle price must be at least Rs 1");
  }
  const starts = offerTimestamp(body.starts_at);
  const ends = offerTimestamp(body.ends_at);
  if (ends <= starts) throw new HttpError("The end time must be after the start time");
  if (ends - starts > 366 * 24 * 60 * 60 * 1000) throw new HttpError("An offer can run for 366 days at most");
  const maxUses = intValue(body.max_uses ?? 0, "Maximum uses", 0, 1_000_000);
  if (body.allow_coupon !== undefined && typeof body.allow_coupon !== "boolean") {
    throw new HttpError("allow_coupon must be true or false");
  }

  let scope: JsonObject = {};
  const groups: JsonObject[] = [];
  if (kind === "PRODUCT") {
    scope = await offerSpec(env, body.scope);
  } else {
    if (!Array.isArray(body.groups) || body.groups.length < 1 || body.groups.length > 4) {
      throw new HttpError("A combo needs 1 to 4 groups of products");
    }
    for (const rawGroup of body.groups) {
      if (!isObject(rawGroup)) throw new HttpError("Invalid combo group");
      const quantity = intValue(rawGroup.qty, "Group quantity", 1, 10);
      const spec = await offerSpec(env, rawGroup);
      const label = rawGroup.label === undefined ? "" : textValue(rawGroup.label, "Group name", 0, 30);
      if (label && !/^[\p{L}\p{N}_ &/,.()+-]{1,60}$/u.test(label)) {
        throw new HttpError("Group names may use letters, digits, spaces and & / , . ( ) + - only");
      }
      groups.push({ ...spec, qty: quantity, label });
    }
    const total = groups.reduce((sum, group) => sum + Number(group.qty), 0);
    if (total < 2 || total > 12) throw new HttpError("A combo needs 2 to 12 items in total");
    if (discountType === "cheapest_free" && (discountValue < 1 || discountValue >= total)) {
      throw new HttpError("Free items must be fewer than the items required");
    }
  }
  return {
    name,
    description,
    kind,
    discount_type: discountType as ParsedOffer["discount_type"],
    discount_value: discountValue,
    scope,
    groups,
    starts_at: new Date(starts).toISOString().replace(/\.\d{3}Z$/, "Z"),
    ends_at: new Date(ends).toISOString().replace(/\.\d{3}Z$/, "Z"),
    max_uses: maxUses,
    allow_coupon: body.allow_coupon === false ? 0 : 1
  };
}

function offerStatus(row: DbRow, now: number): string {
  if (Number(row.is_archived)) return "ARCHIVED";
  if (row.ended_at || Date.parse(String(row.ends_at)) <= now ||
      (Number(row.max_uses) > 0 && Number(row.used_count) >= Number(row.max_uses))) return "EXPIRED";
  if (Number(row.is_paused)) return "PAUSED";
  if (Date.parse(String(row.starts_at)) > now) return "SCHEDULED";
  return "ACTIVE";
}

function offerAdminRow(row: DbRow, now = Date.now()): JsonObject {
  const { rules: _rules, ...publicRow } = row;
  return {
    ...publicRow,
    scope: safeJson(typeof row.scope === "string" ? row.scope : null, {}),
    groups: safeJson(typeof row.rules === "string" ? row.rules : null, []),
    status: offerStatus(row, now)
  };
}

async function ownerOfferRows(env: Env, where = "", ...values: (string | number | null)[]): Promise<DbRow[]> {
  return all<DbRow>(
    env.DB,
    `SELECT o.*, count(oo.id) AS orders, coalesce(sum(oo.discount), 0) AS discount_given
       FROM offers o LEFT JOIN order_offers oo ON oo.offer_id = o.id
      WHERE o.is_archived = 0 ${where}
      GROUP BY o.id ORDER BY o.id DESC`,
    ...values
  );
}

async function createOwnerOffer(env: Env, owner: OwnerSession, body: JsonObject): Promise<JsonObject> {
  const offer = await parseOffer(env, body);
  const now = isoNow();
  const results = await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO offers(name, description, kind, discount_type, discount_value, scope, rules, starts_at, ends_at,
       max_uses, allow_coupon, created_at, updated_at)
       VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).bind(
      offer.name, offer.description, offer.kind, offer.discount_type, offer.discount_value,
      JSON.stringify(offer.scope), JSON.stringify(offer.groups), offer.starts_at, offer.ends_at,
      offer.max_uses, offer.allow_coupon, now, now
    ),
    await audit(env, owner.id, "offer_create", offer.name)
  ]);
  const id = Number(results[0].meta.last_row_id);
  const row = (await ownerOfferRows(env, "AND o.id = ?", id))[0];
  if (!row) throw new Error("Created offer was not available after insert");
  return offerAdminRow(row);
}

async function updateOwnerOffer(env: Env, owner: OwnerSession, id: number, body: JsonObject): Promise<JsonObject> {
  const current = await first<DbRow>(env.DB, "SELECT * FROM offers WHERE id = ? AND is_archived = 0", id);
  if (!current) throw new HttpError("Offer not found", 404);
  if (current.ended_at) throw new HttpError("This offer was ended by you. Create a new offer instead.");
  const merged: JsonObject = {
    name: current.name,
    description: current.description ?? "",
    kind: current.kind,
    discount_type: current.discount_type,
    discount_value: current.discount_value,
    starts_at: current.starts_at,
    ends_at: current.ends_at,
    max_uses: current.max_uses,
    allow_coupon: Boolean(current.allow_coupon),
    scope: safeJson(typeof current.scope === "string" ? current.scope : null, {}),
    groups: safeJson(typeof current.rules === "string" ? current.rules : null, [])
  };
  Object.assign(merged, body);
  const offer = await parseOffer(env, merged);
  const now = isoNow();
  await env.DB.batch([
    env.DB.prepare(
      `UPDATE offers SET name = ?, description = ?, kind = ?, discount_type = ?, discount_value = ?,
       scope = ?, rules = ?, starts_at = ?, ends_at = ?, max_uses = ?, allow_coupon = ?, updated_at = ?
       WHERE id = ?`
    ).bind(
      offer.name, offer.description, offer.kind, offer.discount_type, offer.discount_value,
      JSON.stringify(offer.scope), JSON.stringify(offer.groups), offer.starts_at, offer.ends_at,
      offer.max_uses, offer.allow_coupon, now, id
    ),
    await audit(env, owner.id, "offer_update", `${offer.name} #${id}`)
  ]);
  const row = (await ownerOfferRows(env, "AND o.id = ?", id))[0];
  if (!row) throw new Error("Updated offer was not available after update");
  return offerAdminRow(row);
}

async function ownerRoute(
  env: Env,
  request: Request,
  url: URL,
  body: JsonObject
): Promise<Response | null> {
  const method = request.method;
  const path = url.pathname;
  if (method === "POST" && path === "/api/owner/login") return ownerLogin(env, request, body);
  if (method === "POST" && path === "/api/owner/logout") return logout(env, request);
  if (path === "/api/owner/me" && method === "GET") return jsonResponse(await ownerMe(env, request), 200, env);
  if (path === "/api/owner/change-password" && method === "POST") return ownerChangePassword(env, request, body);
  const owner = await requireOwner(request, env);

  if (method === "GET" && path === "/api/owner/dashboard") return jsonResponse(await dashboard(env), 200, env);
  if (method === "GET" && path === "/api/owner/summary") {
    const data = await dashboard(env);
    return jsonResponse({
      unread_alerts: data.unread_alerts,
      awaiting_payment: data.awaiting_payment,
      new_messages: data.new_messages,
      pending_reviews: data.pending_reviews,
      open_returns: data.open_returns,
      low_stock: data.low_stock
    }, 200, env);
  }
  if (method === "GET" && path === "/api/owner/low-stock") return jsonResponse(await lowStock(env), 200, env);
  if (method === "POST" && path === "/api/owner/uploads") {
    sameOriginMutation(request);
    return jsonResponse(await uploadProductImage(env, request, body), 201, env);
  }
  if (path === "/api/owner/orders" && method === "GET") return jsonResponse(await orderList(env, url), 200, env);
  const orderProof = path.match(/^\/api\/owner\/orders\/([\w-]+)\/proof$/);
  if (orderProof && method === "GET") return jsonResponse(await getOwnerProofs(env, orderProof[1]), 200, env);
  const orderStatus = path.match(/^\/api\/owner\/orders\/([\w-]+)\/status$/);
  if (orderStatus && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await updateOrderStatus(env, orderStatus[1], body.status, owner, body.note), 200, env);
  }
  const fulfillment = path.match(/^\/api\/owner\/orders\/([\w-]+)\/fulfillment$/);
  if (fulfillment && method === "POST") {
    sameOriginMutation(request);
    await takeRateLimit(env.DB, requestKey(request, "order_fulfillment"), 60, 60);
    return jsonResponse(await updateFulfillment(env, fulfillment[1], owner, body), 200, env);
  }
  const orderDetailMatch = path.match(/^\/api\/owner\/orders\/([\w-]+)$/);
  if (orderDetailMatch && method === "GET") return jsonResponse(await orderDetail(env, orderDetailMatch[1]), 200, env);

  if (path === "/api/owner/products" && method === "GET") return jsonResponse(await ownerProducts(env, url), 200, env);
  if (path === "/api/owner/products" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await saveProduct(env, owner, body, null), 201, env);
  }
  const productMatch = path.match(/^\/api\/owner\/products\/([\w-]+)$/);
  if (productMatch && method === "GET") return jsonResponse(await productFull(env, productMatch[1]), 200, env);
  if (productMatch && method === "PATCH") {
    sameOriginMutation(request);
    return jsonResponse(await saveProduct(env, owner, body, productMatch[1]), 200, env);
  }
  if (productMatch && method === "DELETE") {
    sameOriginMutation(request);
    return jsonResponse(await deleteProduct(env, owner, productMatch[1]), 200, env);
  }
  const variantMatch = path.match(/^\/api\/owner\/variants\/(\d+)$/);
  if (variantMatch && method === "PATCH") {
    sameOriginMutation(request);
    const stock = intValue(body.stock, "Stock", 0, 100_000);
    const variant = await first<{ id: number; sku: string; color: string; size: string }>(
      env.DB,
      `SELECT v.id, p.sku, v.color, v.size FROM variants v JOIN products p ON p.id = v.product_id
        WHERE v.id = ? AND v.is_removed = 0 AND p.is_deleted = 0`,
      Number(variantMatch[1])
    );
    if (!variant) throw new HttpError("Variant not found", 404);
    await env.DB.batch([
      env.DB.prepare("UPDATE variants SET stock = ? WHERE id = ?").bind(stock, variant.id),
      await audit(env, owner.id, "stock_update", `${variant.sku} ${variant.color}/${variant.size} = ${stock}`)
    ]);
    return jsonResponse({ id: variant.id, stock }, 200, env);
  }

  if (path === "/api/owner/categories" && method === "GET") return jsonResponse(await categoriesTree(env), 200, env);
  if (path === "/api/owner/categories" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await createCategory(env, owner, body), 201, env);
  }
  const categoryMatch = path.match(/^\/api\/owner\/categories\/(\d+)$/);
  if (categoryMatch && ["PATCH", "DELETE"].includes(method)) {
    sameOriginMutation(request);
    return jsonResponse(await updateCategory(env, owner, Number(categoryMatch[1]), method, body), 200, env);
  }

  if (path === "/api/owner/coupons" && method === "GET") return jsonResponse(await couponList(env), 200, env);
  if (path === "/api/owner/coupons" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await createCoupon(env, owner, body), 201, env);
  }
  const couponMatch = path.match(/^\/api\/owner\/coupons\/(\d+)$/);
  if (couponMatch && ["PATCH", "DELETE"].includes(method)) {
    sameOriginMutation(request);
    return jsonResponse(await updateCoupon(env, owner, Number(couponMatch[1]), method, body), 200, env);
  }
  if (path === "/api/owner/redemptions" && method === "GET") {
    const where: string[] = [];
    const params: (string | number | null)[] = [];
    const query = url.searchParams.get("q")?.trim();
    const couponCode = url.searchParams.get("coupon")?.trim().toUpperCase();
    const status = url.searchParams.get("status")?.trim().toUpperCase();
    if (query) {
      where.push("(customer_name_snapshot LIKE ? OR customer_phone_snapshot LIKE ? OR coupon_code_snapshot LIKE ? OR order_id LIKE ?)");
      params.push(...Array(4).fill(`%${query}%`));
    }
    if (couponCode) {
      where.push("coupon_code_snapshot = ?");
      params.push(couponCode);
    }
    if (status) {
      where.push("redemption_status = ?");
      params.push(status);
    }
    return jsonResponse(await all<DbRow>(
      env.DB,
      `SELECT * FROM coupon_redemptions ${where.length ? `WHERE ${where.join(" AND ")}` : ""} ORDER BY id DESC LIMIT 500`,
      ...params
    ), 200, env);
  }

  if (path === "/api/owner/customers" && method === "GET") return jsonResponse(await readOwnerCustomers(env, url), 200, env);
  const customerMatch = path.match(/^\/api\/owner\/customers\/(\d{10})$/);
  if (customerMatch && method === "GET") {
    const customer = await first<DbRow>(env.DB, "SELECT * FROM customers WHERE phone = ?", customerMatch[1]);
    if (!customer) throw new HttpError("Customer not found", 404);
    const orders = await all<DbRow>(
      env.DB,
      "SELECT id, status, total, coupon_code, created_at FROM orders WHERE customer_id = ? ORDER BY created_at DESC",
      Number(customer.id)
    );
    const redemptions = await all<DbRow>(
      env.DB,
      "SELECT coupon_code_snapshot, order_id, discount_amount, redemption_status FROM coupon_redemptions WHERE customer_id = ?",
      Number(customer.id)
    );
    return jsonResponse({
      customer,
      orders,
      total_order_value: orders.filter((order) => !["CANCELLED", "PAYMENT_REJECTED"].includes(String(order.status))).reduce((sum, order) => sum + Number(order.total), 0),
      coupons_used: redemptions,
      total_discounts: redemptions.filter((row) => row.redemption_status === "ACTIVE").reduce((sum, row) => sum + Number(row.discount_amount), 0)
    }, 200, env);
  }

  if (path === "/api/owner/settings" && method === "PATCH") {
    sameOriginMutation(request);
    return jsonResponse(await updateOwnerSettings(env, owner, body), 200, env);
  }
  if (path === "/api/owner/notifications" && method === "GET") return jsonResponse(await ownerNotifications(env, url), 200, env);
  if (path === "/api/owner/notifications/read" && method === "POST") {
    sameOriginMutation(request);
    if (Number.isSafeInteger(body.id)) {
      await run(env.DB, "UPDATE notifications SET is_read = 1 WHERE id = ?", Number(body.id));
    } else {
      await run(env.DB, "UPDATE notifications SET is_read = 1 WHERE is_read = 0");
    }
    return jsonResponse({ ok: true }, 200, env);
  }
  if (path === "/api/owner/audit" && method === "GET") {
    return jsonResponse(await pagedRows(
      env,
      "SELECT l.id, l.action, l.detail, l.at, a.username FROM audit_logs l LEFT JOIN admin_users a ON a.id = l.admin_id ORDER BY l.id DESC",
      "SELECT count(*) AS total FROM audit_logs",
      [],
      url.searchParams.get("page"),
      url.searchParams.get("per_page")
    ), 200, env);
  }

  if (path === "/api/owner/reviews" && method === "GET") return jsonResponse(await ownerListReviews(env, url), 200, env);
  const reviewMatch = path.match(/^\/api\/owner\/reviews\/(\d+)$/);
  if (reviewMatch && method === "PATCH") {
    sameOriginMutation(request);
    if (!["PENDING", "APPROVED", "REJECTED"].includes(String(body.status))) throw new HttpError("Choose Approved, Rejected or Pending");
    const id = Number(reviewMatch[1]);
    const existing = await first<{ id: number }>(env.DB, "SELECT id FROM reviews WHERE id = ?", id);
    if (!existing) throw new HttpError("Review not found", 404);
    const note = body.owner_note === undefined ? null : textValue(body.owner_note, "Owner note", 0, 300);
    await env.DB.batch([
      env.DB.prepare("UPDATE reviews SET status = ?, owner_note = coalesce(?, owner_note) WHERE id = ?").bind(body.status as string, note, id),
      await audit(env, owner.id, `review_${String(body.status).toLowerCase()}`, String(id))
    ]);
    return jsonResponse({ id, status: body.status }, 200, env);
  }
  if (reviewMatch && method === "DELETE") {
    sameOriginMutation(request);
    const id = Number(reviewMatch[1]);
    const existing = await first<{ id: number }>(env.DB, "SELECT id FROM reviews WHERE id = ?", id);
    if (!existing) throw new HttpError("Review not found", 404);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM reviews WHERE id = ?").bind(id),
      await audit(env, owner.id, "review_delete", String(id))
    ]);
    return jsonResponse({ deleted: true }, 200, env);
  }

  if (path === "/api/owner/returns" && method === "GET") return jsonResponse(await ownerReturnList(env, url), 200, env);
  if (path === "/api/owner/returns" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await ownerReturnCreate(env, owner, body), 201, env);
  }
  const returnMatch = path.match(/^\/api\/owner\/returns\/(\d+)\/status$/);
  if (returnMatch && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await updateReturn(env, owner, Number(returnMatch[1]), body), 200, env);
  }

  if (path === "/api/owner/messages" && method === "GET") return jsonResponse(await ownerMessages(env, url), 200, env);
  const messageMatch = path.match(/^\/api\/owner\/messages\/(\d+)$/);
  if (messageMatch && method === "PATCH") {
    sameOriginMutation(request);
    const id = Number(messageMatch[1]);
    const existing = await first<DbRow>(env.DB, "SELECT * FROM messages WHERE id = ?", id);
    if (!existing) throw new HttpError("Message not found", 404);
    const statements: D1PreparedStatement[] = [];
    if (body.status !== undefined) {
      if (!["NEW", "READ", "REPLIED", "CLOSED"].includes(String(body.status))) throw new HttpError("Unknown status");
      statements.push(env.DB.prepare("UPDATE messages SET status = ?, updated_at = ? WHERE id = ?").bind(body.status as string, isoNow(), id));
    }
    if (body.owner_reply !== undefined) {
      statements.push(env.DB.prepare("UPDATE messages SET owner_reply = ?, updated_at = ? WHERE id = ?").bind(textValue(body.owner_reply, "Reply", 0, 2000, true), isoNow(), id));
    }
    statements.push(await audit(env, owner.id, "message_update", String(id)));
    await env.DB.batch(statements);
    return jsonResponse(await first<DbRow>(env.DB, "SELECT * FROM messages WHERE id = ?", id), 200, env);
  }
  if (messageMatch && method === "DELETE") {
    sameOriginMutation(request);
    const id = Number(messageMatch[1]);
    const existing = await first<{ id: number }>(env.DB, "SELECT id FROM messages WHERE id = ?", id);
    if (!existing) throw new HttpError("Message not found", 404);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM messages WHERE id = ?").bind(id),
      await audit(env, owner.id, "message_delete", String(id))
    ]);
    return jsonResponse({ deleted: true }, 200, env);
  }

  if (path === "/api/owner/campaigns" && method === "GET") {
    return jsonResponse(await all<DbRow>(env.DB, "SELECT * FROM campaigns ORDER BY id DESC"), 200, env);
  }
  if (path === "/api/owner/campaigns" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await createCampaign(env, owner, body), 201, env);
  }
  const campaignMatch = path.match(/^\/api\/owner\/campaigns\/(\d+)$/);
  if (campaignMatch && ["PATCH", "DELETE"].includes(method)) {
    sameOriginMutation(request);
    return jsonResponse(await ownerCampaignUpdate(env, owner, Number(campaignMatch[1]), method, body), 200, env);
  }

  if (path === "/api/owner/offers" && method === "GET") {
    const rows = await ownerOfferRows(env);
    const status = url.searchParams.get("status");
    return jsonResponse(rows.map((row) => offerAdminRow(row)).filter((row) => !status || row.status === status), 200, env);
  }
  if (path === "/api/owner/offers" && method === "POST") {
    sameOriginMutation(request);
    return jsonResponse(await createOwnerOffer(env, owner, body), 201, env);
  }
  const offerMatch = path.match(/^\/api\/owner\/offers\/(\d+)(?:\/(pause|resume|end|usage))?$/);
  if (offerMatch && method === "GET" && offerMatch[2] === "usage") {
    return jsonResponse(await all<DbRow>(
      env.DB,
      `SELECT oo.order_id, oo.times, oo.discount, o.created_at, c.name
         FROM order_offers oo JOIN orders o ON o.id = oo.order_id JOIN customers c ON c.id = o.customer_id
        WHERE oo.offer_id = ? ORDER BY oo.id DESC LIMIT 200`,
      Number(offerMatch[1])
    ), 200, env);
  }
  if (offerMatch && method === "POST" && offerMatch[2] && ["pause", "resume", "end"].includes(offerMatch[2])) {
    sameOriginMutation(request);
    const id = Number(offerMatch[1]);
    const current = await first<DbRow>(env.DB, "SELECT * FROM offers WHERE id = ? AND is_archived = 0", id);
    if (!current) throw new HttpError("Offer not found", 404);
    const act = offerMatch[2];
    const status = offerStatus(current, Date.now());
    if (act === "pause" && !["ACTIVE", "SCHEDULED"].includes(status)) throw new HttpError("Only a running or scheduled offer can be paused");
    if (act === "resume" && (!Boolean(current.is_paused) || current.ended_at)) throw new HttpError("This offer is not paused");
    if (act === "end" && status === "EXPIRED") throw new HttpError("This offer has already ended");
    await env.DB.batch([
      act === "pause"
        ? env.DB.prepare("UPDATE offers SET is_paused = 1, updated_at = ? WHERE id = ?").bind(isoNow(), id)
        : act === "resume"
          ? env.DB.prepare("UPDATE offers SET is_paused = 0, updated_at = ? WHERE id = ?").bind(isoNow(), id)
          : env.DB.prepare("UPDATE offers SET ended_at = ?, updated_at = ? WHERE id = ?").bind(isoNow(), isoNow(), id),
      await audit(env, owner.id, `offer_${act}`, `${String(current.name)} #${id}`)
    ]);
    return jsonResponse(await first<DbRow>(env.DB, "SELECT * FROM offers WHERE id = ?", id), 200, env);
  }
  if (offerMatch && method === "DELETE" && !offerMatch[2]) {
    sameOriginMutation(request);
    const id = Number(offerMatch[1]);
    const current = await first<DbRow>(env.DB, "SELECT * FROM offers WHERE id = ? AND is_archived = 0", id);
    if (!current) throw new HttpError("Offer not found", 404);
    const used = await first<{ present: number }>(env.DB, "SELECT 1 AS present FROM order_offers WHERE offer_id = ? LIMIT 1", id);
    await env.DB.batch([
      used
        ? env.DB.prepare("UPDATE offers SET is_archived = 1, updated_at = ? WHERE id = ?").bind(isoNow(), id)
        : env.DB.prepare("DELETE FROM offers WHERE id = ?").bind(id),
      await audit(env, owner.id, "offer_delete", `${String(current.name)} #${id}`)
    ]);
    return jsonResponse({ deleted: true, archived: Boolean(used) }, 200, env);
  }
  if (offerMatch && method === "GET" && !offerMatch[2]) {
    const row = (await ownerOfferRows(env, "AND o.id = ?", Number(offerMatch[1])))[0];
    if (!row) throw new HttpError("Offer not found", 404);
    return jsonResponse(offerAdminRow(row), 200, env);
  }
  if (offerMatch && method === "PATCH" && !offerMatch[2]) {
    sameOriginMutation(request);
    return jsonResponse(await updateOwnerOffer(env, owner, Number(offerMatch[1]), body), 200, env);
  }

  return null;
}

async function paymentRoute(env: Env, request: Request, url: URL, body: JsonObject, raw: ArrayBuffer): Promise<Response | null> {
  const path = url.pathname;
  if (!path.startsWith("/api/payments/razorpay/")) return null;
  if (path === "/api/payments/razorpay/order" && request.method === "POST") {
    sameOriginMutation(request);
    if (!env.RAZORPAY_KEY_ID || !env.RAZORPAY_KEY_SECRET) {
      throw new HttpError("Online payment is not configured yet. Pay with the UPI QR instead.", 503);
    }
    const order = await first<{ id: string; total: number; status: string }>(
      env.DB,
      `SELECT o.id, o.total, o.status FROM orders o JOIN customers c ON c.id=o.customer_id
        WHERE o.id = ? AND c.phone = ?`,
      String(body.order_id ?? ""),
      String(body.phone ?? "")
    );
    if (!order || order.status !== "PAYMENT_PENDING") throw new HttpError("Order not found or not awaiting payment", 404);
    const response = await fetch("https://api.razorpay.com/v1/orders", {
      method: "POST",
      headers: {
        Authorization: `Basic ${btoa(`${env.RAZORPAY_KEY_ID}:${env.RAZORPAY_KEY_SECRET}`)}`,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ amount: order.total, currency: "INR", receipt: order.id })
    });
    if (!response.ok) throw new HttpError("Payment provider is unavailable. Try again shortly.", 502);
    const data = await response.json() as { id: string };
    await run(env.DB, "INSERT INTO payments(order_id, provider, provider_order_id, amount, status, created_at) VALUES(?, 'razorpay', ?, ?, 'CREATED', ?)", order.id, data.id, order.total, isoNow());
    return jsonResponse({ key_id: env.RAZORPAY_KEY_ID, razorpay_order_id: data.id, amount: order.total }, 200, env);
  }
  if (path === "/api/payments/razorpay/verify" && request.method === "POST") {
    sameOriginMutation(request);
    if (!env.RAZORPAY_KEY_SECRET) throw new HttpError("Online payment is not configured yet.", 503);
    const orderId = String(body.order_id ?? "");
    const providerOrder = String(body.razorpay_order_id ?? "");
    const providerPayment = String(body.razorpay_payment_id ?? "");
    const payment = await first<{ id: number; order_id: string; amount: number }>(
      env.DB,
      "SELECT id, order_id, amount FROM payments WHERE order_id = ? AND provider_order_id = ?",
      orderId,
      providerOrder
    );
    const expected = await hmacSha256(
      env.RAZORPAY_KEY_SECRET!,
      new TextEncoder().encode(`${providerOrder}|${providerPayment}`).buffer
    );
    if (!payment || expected !== String(body.razorpay_signature ?? "").toLowerCase()) {
      throw new HttpError("Payment could not be verified");
    }
    const result = await updateOrderStatus(env, orderId, "PAID", null, `Paid via Razorpay ${providerPayment}`);
    await run(env.DB, "UPDATE payments SET status = 'CAPTURED', provider_payment_id = ? WHERE id = ?", providerPayment, payment.id);
    return jsonResponse(result, 200, env);
  }
  if (path === "/api/payments/razorpay/webhook" && request.method === "POST") {
    if (!env.RAZORPAY_WEBHOOK_SECRET) throw new HttpError("Webhook is not configured", 503);
    const signature = request.headers.get("X-Razorpay-Signature") ?? "";
    const expected = await hmacSha256(env.RAZORPAY_WEBHOOK_SECRET!, raw);
    if (signature.toLowerCase() !== expected) throw new HttpError("Bad signature");
    const eventId = request.headers.get("X-Razorpay-Event-Id") ?? "";
    if (!eventId) throw new HttpError("Missing event id");
    const seen = await first<{ event_id: string }>(env.DB, "SELECT event_id FROM payment_events WHERE event_id = ?", eventId);
    if (seen) return jsonResponse({ duplicate: true }, 200, env);
    const paymentEntity = isObject(body.payload) && isObject(body.payload.payment) && isObject(body.payload.payment.entity)
      ? body.payload.payment.entity : {};
    const providerOrderId = typeof paymentEntity.order_id === "string" ? paymentEntity.order_id : "";
    const payment = await first<{ id: number; order_id: string; amount: number }>(
      env.DB,
      "SELECT id, order_id, amount FROM payments WHERE provider_order_id = ?",
      providerOrderId
    );
    let result = "ignored";
    const statements: D1PreparedStatement[] = [];
    if (payment && ["payment.captured", "order.paid"].includes(String(body.event))) {
      if (Number(paymentEntity.amount) === payment.amount) {
        const order = await getOrder(env, payment.order_id);
        if (order?.status === "PAYMENT_PENDING") await updateOrderStatus(env, payment.order_id, "PAID", null, "Paid through Razorpay webhook");
        statements.push(env.DB.prepare("UPDATE payments SET status = 'CAPTURED', provider_payment_id = ? WHERE id = ?")
          .bind(String(paymentEntity.id ?? ""), payment.id));
        result = "paid";
      } else {
        statements.push(await audit(env, null, "webhook_amount_mismatch", payment.order_id));
        result = "amount mismatch";
      }
    } else if (payment && body.event === "payment.failed") {
      statements.push(env.DB.prepare("UPDATE payments SET status = 'FAILED' WHERE id = ?").bind(payment.id));
      result = "failed recorded";
    }
    statements.push(env.DB.prepare("INSERT INTO payment_events(event_id, event_type, received_at) VALUES(?, ?, ?)")
      .bind(eventId, String(body.event ?? "unknown"), isoNow()));
    await env.DB.batch(statements);
    return jsonResponse({ result }, 200, env);
  }
  return jsonResponse({ error: "Online payment is not configured yet." }, 503, env);
}

async function routeRequest(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const method = request.method.toUpperCase();
  if (method === "GET" || method === "HEAD") {
    if (url.pathname === "/healthz") return jsonResponse({ ok: true }, 200, env);
    if (!url.pathname.startsWith("/api/")) {
      if (url.pathname.startsWith("/uploads/products/")) return getProductImage(env, request, url.pathname);
      return serveAsset(request, env, url.pathname);
    }
  }
  if (!url.pathname.startsWith("/api/")) return jsonResponse({ error: "Not found" }, 404, env);
  if (!["GET", "POST", "PATCH", "DELETE"].includes(method)) {
    return jsonResponse({ error: "Method not allowed" }, 405, env, { Allow: "GET, POST, PATCH, DELETE" });
  }
  const maxBytes = url.pathname.endsWith("/proof") ? 4_500_000 : 6_000_000;
  let body: JsonObject = {};
  let raw = new ArrayBuffer(0);
  if (!["GET", "HEAD"].includes(method)) {
    const length = Number(request.headers.get("Content-Length") || 0);
    if (!Number.isFinite(length) || length < 0 || length > maxBytes) throw new HttpError("Request too large", 413);
    raw = await request.arrayBuffer();
    if (raw.byteLength > maxBytes) throw new HttpError("Request too large", 413);
    if (raw.byteLength) {
      try {
        const parsed: unknown = JSON.parse(new TextDecoder().decode(raw));
        if (!isObject(parsed)) throw new Error("not-object");
        body = parsed;
      } catch {
        throw new HttpError("Invalid JSON");
      }
    }
  }
  const payment = await paymentRoute(env, request, url, body, raw);
  if (payment) return payment;
  if (url.pathname.startsWith("/api/owner/")) {
    const response = await ownerRoute(env, request, url, body);
    if (response) return response;
    throw new HttpError("Not found", 404);
  }
  const response = await publicRoute(env, request, url, body);
  if (response) return response;
  throw new HttpError("Not found", 404);
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      return await routeRequest(request, env);
    } catch (error) {
      return errorResponse(error, env);
    }
  }
} satisfies ExportedHandler<Env>;
