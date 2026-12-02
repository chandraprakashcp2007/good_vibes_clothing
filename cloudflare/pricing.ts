import {
  all,
  first,
  HttpError,
  intValue,
  safeJson,
  type DbRow,
  type Env,
  type JsonObject
} from "./http.ts";

const MIN_UNIT = 100;

export interface CartItemInput {
  product_id: string;
  color: string;
  size: string;
  qty: number;
}

export interface CartLine extends CartItemInput {
  variant_id: number;
  sku: string;
  name: string;
  category: string;
  price: number;
  mrp: number;
  stock: number;
  details: string;
}

interface OfferRow extends DbRow {
  id: number;
  name: string;
  description: string | null;
  kind: "PRODUCT" | "COMBO";
  discount_type: "percent" | "fixed" | "bundle_price" | "cheapest_free";
  discount_value: number;
  scope: string;
  rules: string;
  starts_at: string;
  ends_at: string;
  is_paused: number;
  ended_at: string | null;
  is_archived: number;
  max_uses: number;
  used_count: number;
  allow_coupon: number;
}

interface Offer {
  id: number;
  name: string;
  description: string | null;
  kind: "PRODUCT" | "COMBO";
  discount_type: OfferRow["discount_type"];
  discount_value: number;
  scope: JsonObject;
  groups: JsonObject[];
  starts_at: string;
  ends_at: string;
  is_paused: boolean;
  ended_at: string | null;
  is_archived: boolean;
  max_uses: number;
  used_count: number;
  allow_coupon: boolean;
  status: "ACTIVE" | "PAUSED" | "SCHEDULED" | "EXPIRED" | "ARCHIVED";
}

function offerStatus(row: OfferRow, now: number): Offer["status"] {
  if (row.is_archived) return "ARCHIVED";
  if (row.ended_at || Date.parse(row.ends_at) <= now || (row.max_uses && row.used_count >= row.max_uses)) return "EXPIRED";
  if (row.is_paused) return "PAUSED";
  if (Date.parse(row.starts_at) > now) return "SCHEDULED";
  return "ACTIVE";
}

export async function activeOffers(env: Env, now = Date.now()): Promise<Offer[]> {
  const rows = await all<OfferRow>(env.DB, "SELECT * FROM offers WHERE is_archived = 0");
  return rows.map((row) => ({
    id: row.id,
    name: row.name,
    description: row.description,
    kind: row.kind,
    discount_type: row.discount_type,
    discount_value: row.discount_value,
    scope: safeJson(row.scope, {}) as JsonObject,
    groups: safeJson(row.rules, []) as JsonObject[],
    starts_at: row.starts_at,
    ends_at: row.ends_at,
    is_paused: Boolean(row.is_paused),
    ended_at: row.ended_at,
    is_archived: Boolean(row.is_archived),
    max_uses: row.max_uses,
    used_count: row.used_count,
    allow_coupon: Boolean(row.allow_coupon),
    status: offerStatus(row, now)
  })).filter((offer) => offer.status === "ACTIVE");
}

function matches(spec: JsonObject, productId: string, category: string): boolean {
  const products = Array.isArray(spec.products) ? spec.products : [];
  const categories = Array.isArray(spec.categories) ? spec.categories : [];
  return spec.all === true ||
    products.includes(productId) ||
    categories.some((value) => typeof value === "string" && value.toLocaleLowerCase() === category.toLocaleLowerCase());
}

function unitDiscount(offer: Offer, price: number): number {
  if (price <= MIN_UNIT) return 0;
  const discount = offer.discount_type === "percent"
    ? Math.floor((price * offer.discount_value + 50) / 100)
    : offer.discount_value;
  return Math.max(0, Math.min(discount, price - MIN_UNIT));
}

function productOffer(offers: Offer[], productId: string, category: string, price: number): JsonObject | null {
  let best: { offer: Offer; discount: number } | null = null;
  for (const offer of offers) {
    if (offer.kind !== "PRODUCT" || !matches(offer.scope, productId, category)) continue;
    const discount = unitDiscount(offer, price);
    if (discount > 0 && (!best || discount > best.discount || (discount === best.discount && offer.id < best.offer.id))) {
      best = { offer, discount };
    }
  }
  if (!best) return null;
  const { offer, discount } = best;
  return {
    id: offer.id,
    name: offer.name,
    price: price - discount,
    amount: discount,
    pct: Math.round(discount * 100 / price),
    type: offer.discount_type,
    value: offer.discount_value,
    ends_at: offer.ends_at,
    allow_coupon: offer.allow_coupon
  };
}

interface Unit {
  line: number;
  productId: string;
  category: string;
  price: number;
  used: boolean;
}

function tryCombo(offer: Offer, units: Unit[]): { discount: number; chosen: number[] } | null {
  const chosen: number[] = [];
  for (const group of offer.groups) {
    const qty = typeof group.qty === "number" ? group.qty : 0;
    const candidates = units
      .map((unit, index) => ({ unit, index }))
      .filter(({ unit, index }) => !unit.used && !chosen.includes(index) && matches(group, unit.productId, unit.category))
      .sort((a, b) => a.unit.price - b.unit.price || a.index - b.index);
    if (candidates.length < qty) return null;
    chosen.push(...candidates.slice(0, qty).map((candidate) => candidate.index));
  }
  const total = chosen.reduce((sum, index) => sum + units[index].price, 0);
  let discount = 0;
  switch (offer.discount_type) {
    case "percent":
      discount = Math.floor((total * offer.discount_value + 50) / 100);
      break;
    case "fixed":
      discount = offer.discount_value;
      break;
    case "bundle_price":
      discount = total - offer.discount_value;
      break;
    case "cheapest_free":
      discount = chosen.map((index) => units[index].price).sort((a, b) => a - b).slice(0, offer.discount_value).reduce((a, b) => a + b, 0);
      break;
  }
  return { discount: Math.max(0, Math.min(discount, total - chosen.length * MIN_UNIT)), chosen };
}

function priceOffers(offers: Offer[], lines: CartLine[]): {
  discount: number;
  applied: { id: number; name: string; kind: string; times: number; discount: number; allow_coupon: boolean }[];
  line_discounts: number[];
  hints: JsonObject[];
  blocks_coupon: string | null;
} {
  const units: Unit[] = [];
  lines.forEach((line, lineIndex) => {
    for (let i = 0; i < line.qty; i++) {
      units.push({ line: lineIndex, productId: line.product_id, category: line.category, price: line.price, used: false });
    }
  });
  const totals = new Map<number, { offer: Offer; times: number; discount: number; lines: Map<number, number> }>();
  const left = new Map(offers.map((offer) => [
    offer.id,
    offer.max_uses ? offer.max_uses - offer.used_count : Number.MAX_SAFE_INTEGER
  ]));
  const productApplied = new Set<number>();
  const combos = offers.filter((offer) => offer.kind === "COMBO" && offer.groups.length > 0);

  const credit = (offer: Offer, times: number, discount: number, byLine: Map<number, number>): void => {
    let total = totals.get(offer.id);
    if (!total) {
      total = { offer, times: 0, discount: 0, lines: new Map() };
      totals.set(offer.id, total);
    }
    total.times += times;
    total.discount += discount;
    for (const [line, amount] of byLine) total.lines.set(line, (total.lines.get(line) ?? 0) + amount);
  };

  for (let loop = 0; loop < 200; loop++) {
    let best: { offer: Offer; discount: number; chosen: number[] } | null = null;
    for (const offer of combos) {
      if ((left.get(offer.id) ?? 0) <= 0) continue;
      const combo = tryCombo(offer, units);
      if (!combo || combo.discount <= 0) continue;
      if (!best || combo.discount > best.discount || (combo.discount === best.discount && offer.id < best.offer.id)) {
        best = { offer, ...combo };
      }
    }
    if (!best) break;
    const lineShares = new Map<number, number>();
    const total = best.chosen.reduce((sum, index) => sum + units[index].price, 0);
    let shared = 0;
    for (const index of best.chosen) {
      const unit = units[index];
      unit.used = true;
      const share = Math.floor(best.discount * unit.price / total);
      lineShares.set(unit.line, (lineShares.get(unit.line) ?? 0) + share);
      shared += share;
    }
    const firstLine = units[best.chosen[0]].line;
    lineShares.set(firstLine, (lineShares.get(firstLine) ?? 0) + best.discount - shared);
    credit(best.offer, 1, best.discount, lineShares);
    left.set(best.offer.id, (left.get(best.offer.id) ?? 0) - 1);
  }

  for (const unit of units) {
    if (unit.used) continue;
    const selected = productOffer(offers, unit.productId, unit.category, unit.price);
    if (!selected) continue;
    const offer = offers.find((candidate) => candidate.id === selected.id);
    if (!offer) continue;
    const discount = selected.amount as number;
    credit(offer, productApplied.has(offer.id) ? 0 : 1, discount, new Map([[unit.line, discount]]));
    productApplied.add(offer.id);
  }

  const lineDiscounts = lines.map((_, index) =>
    [...totals.values()].reduce((sum, item) => sum + (item.lines.get(index) ?? 0), 0)
  );
  const applied = [...totals.values()].map(({ offer, times, discount }) => ({
    id: offer.id,
    name: offer.name,
    kind: offer.kind,
    times,
    discount,
    allow_coupon: offer.allow_coupon
  }));
  return {
    discount: applied.reduce((sum, item) => sum + item.discount, 0),
    applied,
    line_discounts: lineDiscounts,
    hints: [],
    blocks_coupon: applied.find((item) => !item.allow_coupon)?.name ?? null
  };
}

function publicOffer(offer: Offer, products: { id: string; category: string }[]): JsonObject {
  const eligible = (spec: JsonObject) => products.filter((product) => matches(spec, product.id, product.category));
  const badge = offer.discount_type === "percent"
    ? { n: offer.discount_value, fmt: "pct", label: "" }
    : offer.discount_type === "fixed"
      ? { n: offer.discount_value, fmt: "inr", label: "OFF" }
      : offer.discount_type === "bundle_price"
        ? { n: offer.discount_value, fmt: "inr", label: "COMBO PRICE" }
        : { n: null, fmt: "text", label: "Combo offer" };
  const result: JsonObject = {
    id: offer.id,
    name: offer.name,
    description: offer.description,
    kind: offer.kind,
    discount_type: offer.discount_type,
    discount_value: offer.discount_value,
    starts_at: offer.starts_at,
    ends_at: offer.ends_at,
    allow_coupon: offer.allow_coupon,
    badge
  };
  if (offer.kind === "PRODUCT") {
    const matching = eligible(offer.scope);
    result.eligible = matching.slice(0, 12).map((product) => product.id);
    result.eligible_total = matching.length;
    result.categories = offer.scope.categories ?? [];
    result.storewide = offer.scope.all === true;
    result.explain = `Applies automatically to ${result.storewide ? "every product" : "the selected products"}.`;
  } else {
    result.groups = offer.groups.map((group) => {
      const matching = eligible(group);
      return {
        label: group.label || "Items",
        qty: group.qty,
        categories: group.categories ?? [],
        eligible: matching.slice(0, 8).map((product) => product.id),
        eligible_total: matching.length
      };
    });
    result.explain = "Add the eligible items to your bag. The combo discount applies automatically.";
  }
  return result;
}

export async function publicOffers(env: Env): Promise<JsonObject> {
  const offers = await activeOffers(env);
  const products = await all<{ id: string; category: string }>(
    env.DB,
    "SELECT id, category FROM products WHERE is_active = 1 AND is_deleted = 0 ORDER BY id"
  );
  return { now: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"), offers: offers.map((offer) => publicOffer(offer, products)) };
}

export async function productsWithVariants(env: Env): Promise<JsonObject[]> {
  const products = await all<{
    id: string;
    sku: string;
    name: string;
    category: string;
    price: number;
    mrp: number;
    is_sample: number;
    details: string;
  }>(
    env.DB,
    "SELECT id, sku, name, category, price, mrp, is_sample, details FROM products WHERE is_active = 1 AND is_deleted = 0 ORDER BY id"
  );
  const variants = await all<{ product_id: string; color: string; size: string; stock: number }>(
    env.DB,
    "SELECT product_id, color, size, stock FROM variants WHERE is_removed = 0 ORDER BY id"
  );
  const offers = await activeOffers(env);
  const byProduct = new Map<string, { color: string; size: string; stock: number }[]>();
  for (const variant of variants) {
    const group = byProduct.get(variant.product_id) ?? [];
    group.push({ color: variant.color, size: variant.size, stock: variant.stock });
    byProduct.set(variant.product_id, group);
  }
  return products.map((product) => {
    const details = safeJson(product.details, {}) as JsonObject;
    const productVariants = byProduct.get(product.id) ?? [];
    return {
      id: product.id,
      sku: product.sku,
      name: product.name,
      category: product.category,
      price: product.price,
      mrp: product.mrp,
      is_sample: Boolean(product.is_sample),
      details,
      variants: productVariants,
      offer: productOffer(offers, product.id, product.category, product.price),
      combos: offers
        .filter((offer) => offer.kind === "COMBO" && offer.groups.some((group) => matches(group, product.id, product.category)))
        .slice(0, 3)
        .map((offer) => ({ id: offer.id, name: offer.name }))
    };
  });
}

export async function loadCart(env: Env, rawItems: unknown): Promise<{ items: CartLine[]; subtotal: number }> {
  if (!Array.isArray(rawItems) || rawItems.length < 1 || rawItems.length > 50) {
    throw new HttpError("Add 1 to 50 items");
  }
  const items: CartLine[] = [];
  let subtotal = 0;
  for (const raw of rawItems) {
    if (typeof raw !== "object" || raw === null || Array.isArray(raw)) throw new HttpError("Invalid cart item");
    const item = raw as Record<string, unknown>;
    const qty = intValue(item.qty, "Quantity", 1, 20);
    const productId = typeof item.product_id === "string" ? item.product_id : "";
    const color = typeof item.color === "string" ? item.color : "";
    const size = typeof item.size === "string" ? item.size : "";
    const row = await first<{
      variant_id: number;
      color: string;
      size: string;
      stock: number;
      id: string;
      sku: string;
      name: string;
      category: string;
      price: number;
      mrp: number;
      details: string;
    }>(
      env.DB,
      `SELECT v.id AS variant_id, v.color, v.size, v.stock, p.id, p.sku, p.name, p.category, p.price, p.mrp, p.details
         FROM variants v JOIN products p ON p.id = v.product_id
        WHERE p.id = ? AND v.color = ? AND v.size = ? AND p.is_active = 1 AND p.is_deleted = 0 AND v.is_removed = 0`,
      productId,
      color,
      size
    );
    if (!row) throw new HttpError("That product, colour or size is not available");
    if (row.stock < qty) throw new HttpError(`Not enough stock for ${row.name} (${color}, ${size})`, 409);
    subtotal += row.price * qty;
    if (!Number.isSafeInteger(subtotal)) throw new HttpError("Cart total is too large");
    items.push({
      product_id: row.id,
      color: row.color,
      size: row.size,
      qty,
      variant_id: row.variant_id,
      sku: row.sku,
      name: row.name,
      category: row.category,
      price: row.price,
      mrp: row.mrp,
      stock: row.stock,
      details: row.details
    });
  }
  return { items, subtotal };
}

interface CouponRow extends DbRow {
  id: number;
  name: string;
  code: string;
  discount_type: "percent" | "fixed" | "free_shipping";
  discount_value: number;
  minimum_order_amount: number;
  maximum_discount: number;
  global_usage_limit: number;
  usage_count: number;
  per_customer_limit: number;
  starts_at: string | null;
  expires_at: string | null;
}

async function evaluateCoupon(
  env: Env,
  code: string,
  subtotal: number,
  phone: string | null
): Promise<{ coupon: CouponRow; discount: number; freeShipping: boolean }> {
  const coupon = await first<CouponRow>(
    env.DB,
    "SELECT * FROM coupons WHERE code = ? AND is_active = 1 AND is_archived = 0",
    code.toUpperCase()
  );
  if (!coupon) throw new HttpError("This coupon is not valid");
  const now = Date.now();
  if (coupon.starts_at && Date.parse(coupon.starts_at) > now) throw new HttpError("This coupon is not active yet");
  if (coupon.expires_at && Date.parse(coupon.expires_at) < now) throw new HttpError("This coupon has expired");
  if (subtotal < coupon.minimum_order_amount) {
    throw new HttpError(`Minimum order is ₹${Math.floor(coupon.minimum_order_amount / 100)}`);
  }
  if (coupon.global_usage_limit && coupon.usage_count >= coupon.global_usage_limit) {
    throw new HttpError("This coupon has been fully redeemed");
  }
  if (phone && coupon.per_customer_limit) {
    const used = await first<{ count: number }>(
      env.DB,
      `SELECT count(*) AS count
         FROM coupon_redemptions r JOIN customers c ON c.id = r.customer_id
        WHERE r.coupon_id = ? AND c.phone = ? AND r.redemption_status = 'ACTIVE'`,
      coupon.id,
      phone
    );
    if ((used?.count ?? 0) >= coupon.per_customer_limit) throw new HttpError("You have already used this coupon");
  }
  let discount = coupon.discount_type === "percent"
    ? Math.floor(subtotal * coupon.discount_value / 100)
    : coupon.discount_type === "fixed"
      ? Math.min(coupon.discount_value, subtotal)
      : 0;
  if (coupon.discount_type === "percent" && coupon.maximum_discount) {
    discount = Math.min(discount, coupon.maximum_discount);
  }
  return { coupon, discount: Math.min(discount, subtotal), freeShipping: coupon.discount_type === "free_shipping" };
}

async function numericSetting(env: Env, key: string, fallback: number): Promise<number> {
  const row = await first<{ value: string }>(env.DB, "SELECT value FROM settings WHERE key = ?", key);
  const value = Number(row?.value);
  return Number.isSafeInteger(value) && value >= 0 ? value : fallback;
}

export async function quoteCart(
  env: Env,
  rawItems: unknown,
  couponCode: unknown,
  phoneValue: unknown,
  strict: boolean
): Promise<{ items: CartLine[]; quote: JsonObject; coupon: CouponRow | null; couponDiscount: number; offerPricing: ReturnType<typeof priceOffers> }> {
  const { items, subtotal } = await loadCart(env, rawItems);
  const offerPricing = priceOffers(await activeOffers(env), items);
  const afterOffers = Math.max(0, subtotal - offerPricing.discount);
  const phone = typeof phoneValue === "string" ? phoneValue.trim() : "";
  const code = typeof couponCode === "string" ? couponCode.trim() : "";
  let coupon: CouponRow | null = null;
  let couponDiscount = 0;
  let freeShipping = false;
  let couponError: string | null = null;

  if (code) {
    try {
      if (offerPricing.blocks_coupon) {
        throw new HttpError(`This coupon cannot be combined with the "${offerPricing.blocks_coupon}" offer in your bag.`);
      }
      const evaluated = await evaluateCoupon(env, code, afterOffers, phone || null);
      coupon = evaluated.coupon;
      couponDiscount = evaluated.discount;
      freeShipping = evaluated.freeShipping;
    } catch (error) {
      if (strict) throw error;
      couponError = error instanceof HttpError ? error.message : "The coupon could not be validated";
    }
  }

  const freeThreshold = await numericSetting(env, "free_shipping_threshold", 149_900);
  const shippingFee = await numericSetting(env, "shipping_fee", 9_900);
  const shipping = freeShipping || afterOffers >= freeThreshold ? 0 : shippingFee;
  return {
    items,
    coupon,
    couponDiscount,
    offerPricing,
    quote: {
      subtotal,
      offers: offerPricing.applied,
      offer_discount: offerPricing.discount,
      hints: offerPricing.hints,
      coupon: coupon?.code ?? null,
      coupon_error: couponError,
      discount: couponDiscount,
      shipping,
      total: afterOffers - couponDiscount + shipping,
      line_discounts: offerPricing.line_discounts
    }
  };
}

export async function validateCouponRequest(
  env: Env,
  body: JsonObject
): Promise<JsonObject> {
  const result = await quoteCart(env, body.items, body.code, body.phone, true);
  if (!result.coupon) throw new HttpError("Enter a coupon code");
  return {
    code: result.coupon.code,
    discount: result.couponDiscount,
    offer_discount: result.offerPricing.discount,
    shipping: result.quote.shipping,
    total: result.quote.total
  };
}

export async function couponList(env: Env): Promise<JsonObject[]> {
  const rows = await all<{
    id: number; name: string; code: string; discount_type: string; discount_value: number;
    minimum_order_amount: number; maximum_discount: number; global_usage_limit: number;
    usage_count: number; per_customer_limit: number; starts_at: string | null; expires_at: string | null;
    is_active: number; is_archived: number; created_at: string; updated_at: string;
  }>(env.DB, "SELECT * FROM coupons WHERE is_archived = 0 ORDER BY id DESC");
  return rows.map((row) => ({
    ...row,
    remaining_uses: row.global_usage_limit ? row.global_usage_limit - row.usage_count : null
  }));
}
