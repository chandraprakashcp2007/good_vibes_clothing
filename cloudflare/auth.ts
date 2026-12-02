import {
  first,
  hex,
  hexBytes,
  HttpError,
  randomToken,
  randomHex,
  run,
  sha256,
  sameOriginMutation,
  type Env
} from "./http.ts";

const SESSION_SECONDS = 8 * 60 * 60;
const PBKDF2_ROUNDS = 200_000;

interface AdminRow {
  id: number;
  username: string;
  username_norm: string;
  salt: string;
  pw_hash: string;
  must_change: number;
}

export interface OwnerSession {
  id: number;
  username: string;
  must_change: number;
}

export function normalizeUsername(value: string): string {
  return value.normalize("NFKC").trim().toLocaleLowerCase("en-US");
}

export async function passwordHash(password: string, saltHex: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  return hex(await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: new Uint8Array(hexBytes(saltHex)).buffer, iterations: PBKDF2_ROUNDS },
    key,
    256
  ));
}

function constantTimeEqual(left: string, right: string): boolean {
  if (left.length !== right.length) return false;
  let diff = 0;
  for (let i = 0; i < left.length; i++) diff |= left.charCodeAt(i) ^ right.charCodeAt(i);
  return diff === 0;
}

export async function verifyPassword(password: string, salt: string, storedHash: string): Promise<boolean> {
  try {
    return constantTimeEqual(await passwordHash(password, salt), storedHash.toLowerCase());
  } catch {
    return false;
  }
}

export function sessionCookie(token: string, age: number, env: Pick<Env, "APP_ENV">): string {
  const secure = env.APP_ENV !== "development" && env.APP_ENV !== "test";
  return `good-vibes_sess=${token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=${age}${secure ? "; Secure" : ""}`;
}

export function sessionToken(request: Request): string | null {
  const cookie = request.headers.get("Cookie") ?? "";
  const match = cookie.match(/(?:^|;\s*)good-vibes_sess=([A-Za-z0-9_-]{43})(?:;|$)/);
  return match?.[1] ?? null;
}

export async function currentOwner(request: Request, env: Env): Promise<OwnerSession | null> {
  const token = sessionToken(request);
  if (!token) return null;
  return first<OwnerSession>(
    env.DB,
    `SELECT a.id, a.username, a.must_change
       FROM sessions s JOIN admin_users a ON a.id = s.admin_id
      WHERE s.token_hash = ? AND s.expires_at > ?`,
    await sha256(token),
    Math.floor(Date.now() / 1000)
  );
}

export async function requireOwner(
  request: Request,
  env: Env,
  allowPasswordChange = false
): Promise<OwnerSession> {
  const token = sessionToken(request);
  if (!token) throw new HttpError("Sign in required", 401);
  const owner = await currentOwner(request, env);
  if (!owner) throw new HttpError("Session expired. Sign in again.", 401);
  if (request.method !== "GET") sameOriginMutation(request);
  if (owner.must_change && !allowPasswordChange) {
    throw new HttpError("Change your temporary password first.", 403, { must_change: true });
  }
  return owner;
}

export async function createSession(
  env: Env,
  ownerId: number
): Promise<{ token: string; expiresAt: number }> {
  const token = randomToken();
  const expiresAt = Math.floor(Date.now() / 1000) + SESSION_SECONDS;
  const hash = await sha256(token);
  await env.DB.batch([
    env.DB.prepare("DELETE FROM sessions WHERE expires_at <= ?").bind(Math.floor(Date.now() / 1000)),
    env.DB.prepare("INSERT INTO sessions(token_hash, admin_id, expires_at) VALUES(?, ?, ?)").bind(hash, ownerId, expiresAt)
  ]);
  return { token, expiresAt };
}

export async function recordLoginFailure(env: Env, key: string): Promise<number> {
  const now = Math.floor(Date.now() / 1000);
  const cutoff = now - 900;
  await run(
    env.DB,
    `INSERT INTO login_rate_limits(key, window_start, failures) VALUES(?, ?, 1)
     ON CONFLICT(key) DO UPDATE SET
       failures = CASE WHEN login_rate_limits.window_start <= ? THEN 1 ELSE login_rate_limits.failures + 1 END,
       window_start = CASE WHEN login_rate_limits.window_start <= ? THEN excluded.window_start ELSE login_rate_limits.window_start END`,
    key,
    now,
    cutoff,
    cutoff
  );
  const row = await first<{ failures: number }>(env.DB, "SELECT failures FROM login_rate_limits WHERE key = ?", key);
  return row?.failures ?? 0;
}

export async function loginFailures(env: Env, key: string): Promise<number> {
  const cutoff = Math.floor(Date.now() / 1000) - 900;
  const row = await first<{ failures: number }>(
    env.DB,
    "SELECT failures FROM login_rate_limits WHERE key = ? AND window_start > ?",
    key,
    cutoff
  );
  return row?.failures ?? 0;
}

export async function clearLoginFailures(env: Env, ...keys: string[]): Promise<void> {
  const statements = keys.map((key) => env.DB.prepare("DELETE FROM login_rate_limits WHERE key = ?").bind(key));
  if (statements.length) await env.DB.batch(statements);
}

export async function findOwner(env: Env, username: string): Promise<AdminRow | null> {
  return first<AdminRow>(
    env.DB,
    "SELECT id, username, username_norm, salt, pw_hash, must_change FROM admin_users WHERE username_norm = ?",
    normalizeUsername(username)
  );
}

export function validateNewPassword(password: string, username: string, current: string): void {
  const length = [...password].length;
  if (length < 12) throw new HttpError("The new password must be at least 12 characters");
  if (length > 128) throw new HttpError("The new password is too long (128 characters at most)");
  if (password === current) throw new HttpError("Choose a password that is different from the current one");
  const flat = password.toLocaleLowerCase("en-US").replace(/[\W_]+/g, "");
  const compactUsername = normalizeUsername(username).replace(/[\W_]+/g, "");
  if ([compactUsername, "avanmenswear", "avan", "good-vibes"].some((part) => part && flat.includes(part))) {
    throw new HttpError("Do not include your login ID or the brand name in the password");
  }
  const classes = [/[a-z]/.test(password), /[A-Z]/.test(password), /\d/.test(password), /[^A-Za-z0-9]/.test(password)];
  if (classes.filter(Boolean).length < 2) {
    throw new HttpError("Mix at least two kinds of characters: lowercase, capitals, digits or symbols");
  }
}

export async function changeOwnerPassword(
  env: Env,
  owner: OwnerSession,
  current: string,
  next: string,
  clientIp: string
): Promise<string> {
  const row = await first<AdminRow>(
    env.DB,
    "SELECT id, username, username_norm, salt, pw_hash, must_change FROM admin_users WHERE id = ?",
    owner.id
  );
  if (!row || !(await verifyPassword(current, row.salt, row.pw_hash))) {
    await recordLoginFailure(env, `ip:${clientIp}`);
    throw new HttpError("Your current password is not correct");
  }
  validateNewPassword(next, row.username, current);
  const salt = randomHex(16);
  const digest = await passwordHash(next, salt);
  const token = randomToken();
  const expiresAt = Math.floor(Date.now() / 1000) + SESSION_SECONDS;
  const tokenHash = await sha256(token);
  const now = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");

  await env.DB.batch([
    env.DB.prepare(
      "UPDATE admin_users SET salt = ?, pw_hash = ?, must_change = 0, pw_changed_at = ? WHERE id = ?"
    ).bind(salt, digest, now, owner.id),
    env.DB.prepare("DELETE FROM sessions WHERE admin_id = ?").bind(owner.id),
    env.DB.prepare("INSERT INTO sessions(token_hash, admin_id, expires_at) VALUES(?, ?, ?)").bind(tokenHash, owner.id, expiresAt),
    env.DB.prepare("INSERT INTO audit_logs(admin_id, action, detail, at) VALUES(?, 'password_change', ?, ?)")
      .bind(owner.id, clientIp, now)
  ]);
  return token;
}
