export interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
  APP_ENV: string;
  PRODUCT_IMAGES?: R2Bucket;
  PAYMENT_PROOFS?: R2Bucket;
  RAZORPAY_KEY_ID?: string;
  RAZORPAY_KEY_SECRET?: string;
  RAZORPAY_WEBHOOK_SECRET?: string;
}

export type JsonObject = Record<string, unknown>;
export type DbRow = Record<string, string | number | null>;

export class HttpError extends Error {
  constructor(
    message: string,
    readonly status = 400,
    readonly extra: JsonObject = {}
  ) {
    super(message);
  }
}

export async function first<T>(
  db: D1Database,
  sql: string,
  ...values: (string | number | null)[]
): Promise<T | null> {
  return db.prepare(sql).bind(...values).first<T>();
}

export async function all<T>(
  db: D1Database,
  sql: string,
  ...values: (string | number | null)[]
): Promise<T[]> {
  const result = await db.prepare(sql).bind(...values).all<T>();
  return result.results;
}

export async function run(
  db: D1Database,
  sql: string,
  ...values: (string | number | null | ArrayBuffer)[]
): Promise<D1Result> {
  return db.prepare(sql).bind(...values).run();
}

export function isObject(value: unknown): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export async function readJson(request: Request, maxBytes = 6_000_000): Promise<JsonObject> {
  const length = Number(request.headers.get("Content-Length") || 0);
  if (!Number.isFinite(length) || length < 0 || length > maxBytes) {
    throw new HttpError("Request too large", 413);
  }

  const raw = await request.arrayBuffer();
  if (raw.byteLength > maxBytes) throw new HttpError("Request too large", 413);
  if (raw.byteLength === 0) return {};

  let value: unknown;
  try {
    value = JSON.parse(new TextDecoder().decode(raw));
  } catch {
    throw new HttpError("Invalid JSON");
  }
  if (!isObject(value)) throw new HttpError("Invalid JSON");
  return value;
}

export function jsonResponse(
  value: unknown,
  status = 200,
  env?: Pick<Env, "APP_ENV">,
  extraHeaders?: HeadersInit
): Response {
  const headers = new Headers({
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin"
  });
  if (env?.APP_ENV === "staging") {
    headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  }
  new Headers(extraHeaders).forEach((value, key) => headers.set(key, value));
  return Response.json(value, { status, headers });
}

export function errorResponse(error: unknown, env?: Pick<Env, "APP_ENV">): Response {
  if (error instanceof HttpError) {
    return jsonResponse({ error: error.message, ...error.extra }, error.status, env);
  }
  if (error instanceof Error && /coupon_(unavailable|customer_limit)/.test(error.message)) {
    return jsonResponse(
      { error: error.message.includes("customer_limit") ? "You have already used this coupon" : "This coupon has just been fully redeemed" },
      409,
      env
    );
  }
  if (error instanceof Error && /CHECK constraint failed: (?:variants\.stock|variants_stock_nonnegative|stock >= 0)/.test(error.message)) {
    return jsonResponse({ error: "Stock changed while placing your order. Please review your bag." }, 409, env);
  }
  if (error instanceof Error && /offer_unavailable/.test(error.message)) {
    return jsonResponse({ error: "This offer has just reached its usage limit. Please review your bag." }, 409, env);
  }
  if (error instanceof Error && /CHECK constraint failed: transaction_assertions_passed/.test(error.message)) {
    return jsonResponse({ error: "This record changed while you were updating it. Refresh and try again." }, 409, env);
  }
  if (error instanceof Error && /UNIQUE constraint failed: orders\.idem_key/.test(error.message)) {
    return jsonResponse({ error: "Order request is already being processed. Try again shortly." }, 409, env);
  }
  console.error(JSON.stringify({
    event: "good-vibes_worker_request_failed",
    error_type: error instanceof Error ? error.name : "unknown"
  }));
  return jsonResponse({ error: "Server error" }, 500, env);
}

export function isoNow(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function intValue(value: unknown, label: string, min = 0, max = Number.MAX_SAFE_INTEGER): number {
  if (!Number.isSafeInteger(value) || (value as number) < min || (value as number) > max) {
    throw new HttpError(`${label} must be a whole number from ${min} to ${max}`);
  }
  return value as number;
}

export function textValue(
  value: unknown,
  label: string,
  minLength = 0,
  maxLength = 1000,
  multiline = false
): string {
  if (typeof value !== "string") throw new HttpError(`${label} must be text`);
  const text = value.trim();
  if (text.length < minLength || text.length > maxLength || (!multiline && /[\r\n]/.test(text))) {
    throw new HttpError(`${label} must be ${minLength} to ${maxLength} characters`);
  }
  return text;
}

export function safeJson(value: string | null | undefined, fallback: unknown = {}): unknown {
  if (!value) return fallback;
  try {
    return JSON.parse(value);
  } catch {
    return fallback;
  }
}

export function hex(bytes: ArrayBuffer): string {
  return [...new Uint8Array(bytes)].map((value) => value.toString(16).padStart(2, "0")).join("");
}

export function hexBytes(value: string): Uint8Array {
  if (!/^(?:[0-9a-f]{2})+$/i.test(value)) throw new HttpError("Invalid stored credential format", 500);
  return Uint8Array.from(value.match(/.{2}/g) ?? [], (part) => Number.parseInt(part, 16));
}

export function randomHex(size: number): string {
  const bytes = crypto.getRandomValues(new Uint8Array(size));
  return [...bytes].map((value) => value.toString(16).padStart(2, "0")).join("");
}

export function randomToken(size = 32): string {
  const bytes = crypto.getRandomValues(new Uint8Array(size));
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function sha256(value: string): Promise<string> {
  return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)));
}

export async function hmacSha256(secret: string, bytes: ArrayBuffer): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  return hex(await crypto.subtle.sign("HMAC", key, bytes));
}

export function sameOriginMutation(request: Request): void {
  if (request.headers.get("X-Requested-With") !== "good-vibes") {
    throw new HttpError("Blocked request", 403);
  }
  const origin = request.headers.get("Origin");
  if (origin && origin !== new URL(request.url).origin) {
    throw new HttpError("Blocked request", 403);
  }
}

export function requestKey(request: Request, scope: string): string {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  return `${scope}:${ip}`;
}

export async function takeRateLimit(
  db: D1Database,
  key: string,
  limit: number,
  windowSeconds: number
): Promise<void> {
  const now = Math.floor(Date.now() / 1000);
  const cutoff = now - windowSeconds;
  await run(
    db,
    `INSERT INTO request_rate_limits(key, window_start, hits) VALUES(?, ?, 1)
     ON CONFLICT(key) DO UPDATE SET
       hits = CASE WHEN request_rate_limits.window_start <= ? THEN 1 ELSE request_rate_limits.hits + 1 END,
       window_start = CASE WHEN request_rate_limits.window_start <= ? THEN excluded.window_start ELSE request_rate_limits.window_start END`,
    key,
    now,
    cutoff,
    cutoff
  );
  const row = await first<{ hits: number }>(db, "SELECT hits FROM request_rate_limits WHERE key = ?", key);
  if ((row?.hits ?? 0) > limit) throw new HttpError("Too many requests. Try again later.", 429);
}

export function sqliteConflict(error: unknown): boolean {
  return error instanceof Error && /UNIQUE constraint failed|FOREIGN KEY constraint failed/.test(error.message);
}
