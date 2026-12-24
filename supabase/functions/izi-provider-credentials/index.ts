import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { readBoundedText } from "../_shared/bounded-response.ts";
import { heliusCredentialErrorCode } from "../_shared/provider-errors.ts";
import { verifyHeliusApiKey } from "../_shared/helius-http.ts";

type JsonObject = Record<string, unknown>;
const PROJECT_URL = Deno.env.get("SUPABASE_URL") ?? "";
const PUBLISHABLE_KEY = "sb_publishable_1nlkyQua7GDsDRTiCGlkjg_4f6gQpgP";
const ALLOWED_ORIGINS = new Set(["null", "https://uwbcujjekbxtieockjyd.supabase.co"]);

async function fetchWithTimeout(input: RequestInfo | URL, init: RequestInit = {}, timeoutMs = 8_000): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try { return await fetch(input, { ...init, signal: controller.signal }); }
  finally { clearTimeout(timer); }
}

function getServiceKey(): string | null {
  const secretSet = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (secretSet) {
    try {
      const parsed = JSON.parse(secretSet) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy service-role fallback */ }
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? null;
}

function serviceHeaders(): Record<string, string> {
  const key = getServiceKey();
  if (!key) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const headers: Record<string, string> = { apikey: key, "Content-Type": "application/json" };
  if (key.startsWith("eyJ")) headers.Authorization = "Bearer " + key;
  return headers;
}

function corsHeaders(origin: string | null): Record<string, string> {
  const actual = origin ?? "";
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGINS.has(actual) ? actual : "null",
    "Access-Control-Allow-Headers": "authorization, apikey, content-type",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Vary": "Origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  };
}

function json(body: JsonObject, status: number, origin: string | null): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders(origin), "Content-Type": "application/json; charset=utf-8" },
  });
}

function ownerSessionErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  const safe = new Set(["OWNER_SESSION_REQUIRED","OWNER_SESSION_INVALID","PROJECT_IZI_OWNER_REQUIRED","OWNER_SESSION_RESPONSE_TOO_LARGE","OWNER_SESSION_RESPONSE_INVALID"]);
  return safe.has(message) ? message : "OWNER_SESSION_VERIFICATION_FAILED";
}
async function resolveOwner(req: Request): Promise<string> {
  const authorization = req.headers.get("authorization") ?? "";
  const match = authorization.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i);
  if (!match || !PROJECT_URL) throw new Error("OWNER_SESSION_REQUIRED");
  const response = await fetchWithTimeout(PROJECT_URL + "/auth/v1/user", {
    method:"GET",
    headers:{apikey:PUBLISHABLE_KEY,Authorization:"Bearer "+match[1]},
  });
  if (!response.ok) throw new Error("OWNER_SESSION_INVALID");
  let user: JsonObject;
  try {
    const raw = await readBoundedText(response,32_768,"OWNER_SESSION_RESPONSE_TOO_LARGE");
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("OWNER_SESSION_RESPONSE_INVALID");
    user = parsed as JsonObject;
  } catch (error) {
    if (error instanceof Error && ["OWNER_SESSION_RESPONSE_TOO_LARGE","OWNER_SESSION_RESPONSE_INVALID"].includes(error.message)) throw error;
    throw new Error("OWNER_SESSION_RESPONSE_INVALID");
  }
  const app = user.app_metadata && typeof user.app_metadata === "object" ? user.app_metadata as JsonObject : {};
  const meta = user.user_metadata && typeof user.user_metadata === "object" ? user.user_metadata as JsonObject : {};
  if (app.project_role !== "izi_owner_console" || meta.workspace !== "PROJECT-IZI" || typeof user.id !== "string") {
    throw new Error("PROJECT_IZI_OWNER_REQUIRED");
  }
  return user.id;
}

async function rpc(
  name: "izi_get_project_izi_owner_id" | "izi_get_helius_api_key" | "izi_set_helius_api_key" | "izi_delete_helius_api_key",
  body: JsonObject = {},
): Promise<unknown> {
  if (!PROJECT_URL) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const response = await fetchWithTimeout(PROJECT_URL + "/rest/v1/rpc/" + name, {
    method:"POST",headers:serviceHeaders(),body:JSON.stringify(body),
  });
  if (!response.ok) throw new Error("VAULT_OPERATION_FAILED_" + response.status);
  if (response.status === 204) return null;
  const raw = await readBoundedText(response,65_536,"VAULT_RESPONSE_TOO_LARGE");
  try { return JSON.parse(raw); } catch { throw new Error("VAULT_RESPONSE_INVALID"); }
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin");
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
  if (req.method !== "POST") return json({ ok: false, code: "POST_REQUIRED" }, 405, origin);
  if (origin && !ALLOWED_ORIGINS.has(origin)) return json({ ok: false, code: "ORIGIN_NOT_ALLOWED" }, 403, origin);

  let sessionOwner: string;
  try { sessionOwner = await resolveOwner(req); }
  catch (error) {
    const code = ownerSessionErrorCode(error);
    return json({ ok:false, code }, code === "PROJECT_IZI_OWNER_REQUIRED" ? 403 : 401, origin);
  }

  let ownerId: string;
  try { ownerId = String(await rpc("izi_get_project_izi_owner_id") ?? ""); }
  catch { return json({ ok: false, code: "PROJECT_OWNER_LOOKUP_FAILED" }, 503, origin); }
  if (!ownerId || ownerId !== sessionOwner) return json({ ok: false, code: "PROJECT_IZI_OWNER_REQUIRED" }, 403, origin);

  const contentLength = Number(req.headers.get("content-length") ?? "0");
  if (Number.isFinite(contentLength) && contentLength > 4096) {
    return json({ ok:false, code:"REQUEST_TOO_LARGE" }, 413, origin);
  }
  let body: JsonObject;
  try {
    const raw = await readBoundedText(new Response(req.body), 4096, "REQUEST_TOO_LARGE");
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return json({ ok:false, code:"INVALID_JSON" }, 400, origin);
    body = parsed as JsonObject;
  } catch (error) {
    if (error instanceof Error && error.message === "REQUEST_TOO_LARGE") return json({ ok:false, code:"REQUEST_TOO_LARGE" }, 413, origin);
    return json({ ok:false, code:"INVALID_JSON" }, 400, origin);
  }

  const action = String(body.action ?? "");
  const params = body.params && typeof body.params === "object" ? body.params as JsonObject : {};

  if (action === "helius_key_status") {
    try {
      const key = await rpc("izi_get_helius_api_key", { p_owner_id: ownerId });
      return json({ ok: true, configured: typeof key === "string" && key.length > 0 }, 200, origin);
    } catch { return json({ ok: false, code: "HELIUS_VAULT_STATUS_FAILED" }, 503, origin); }
  }

  if (action === "configure_helius_key") {
    const apiKey = String(params.api_key ?? "").trim();
    if (apiKey.length < 16 || apiKey.length > 256 || !/^[A-Za-z0-9_-]+$/.test(apiKey)) {
      return json({ ok: false, code: "HELIUS_API_KEY_FORMAT_INVALID" }, 400, origin);
    }
    try { await verifyHeliusApiKey(apiKey); }
    catch (error) {
      return json({ ok:false, code:heliusCredentialErrorCode(error) }, 400, origin);
    }
    try {
      await rpc("izi_set_helius_api_key", { p_owner_id: ownerId, p_api_key: apiKey });
      return json({ ok: true, configured: true, stored: "supabase_vault" }, 200, origin);
    } catch { return json({ ok: false, code: "HELIUS_VAULT_WRITE_FAILED" }, 503, origin); }
  }

  if (action === "disconnect_helius_key") {
    try {
      await rpc("izi_delete_helius_api_key", { p_owner_id: ownerId });
      return json({ ok: true, configured: false }, 200, origin);
    } catch { return json({ ok: false, code: "HELIUS_VAULT_DELETE_FAILED" }, 503, origin); }
  }

  return json({ ok: false, code: "ACTION_NOT_ALLOWED" }, 400, origin);
});
