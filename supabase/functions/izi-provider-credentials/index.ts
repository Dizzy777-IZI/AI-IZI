import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { fetchBoundedText, readBoundedText } from "../_shared/bounded-response.ts";
import { resolveProjectRuntimeConfig } from "../_shared/project-runtime-config.ts";
import { heliusCredentialErrorCode } from "../_shared/provider-errors.ts";
import { verifyHeliusApiKey } from "../_shared/helius-http.ts";
import { isProjectIziOwnerUser } from "../_shared/owner-session.ts";

type JsonObject = Record<string, unknown>;
const PROJECT_RUNTIME_CONFIG = resolveProjectRuntimeConfig({
  IZI_ENVIRONMENT: Deno.env.get("IZI_ENVIRONMENT") ?? undefined,
  IZI_EXPECTED_PROJECT_REF: Deno.env.get("IZI_EXPECTED_PROJECT_REF") ?? undefined,
  IZI_ALLOWED_ORIGINS: Deno.env.get("IZI_ALLOWED_ORIGINS") ?? undefined,
  SUPABASE_URL: Deno.env.get("SUPABASE_URL") ?? undefined,
  SUPABASE_PUBLISHABLE_KEYS: Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") ?? undefined,
  SUPABASE_PUBLISHABLE_KEY: Deno.env.get("SUPABASE_PUBLISHABLE_KEY") ?? undefined,
  SUPABASE_ANON_KEY: Deno.env.get("SUPABASE_ANON_KEY") ?? undefined,
});
const PROJECT_URL = PROJECT_RUNTIME_CONFIG?.projectUrl ?? "";
const PUBLISHABLE_KEY = PROJECT_RUNTIME_CONFIG?.publishableKey ?? "";
const ALLOWED_ORIGINS = new Set(PROJECT_RUNTIME_CONFIG?.allowedOrigins ?? []);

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
  const headers: Record<string, string> = {
    "Vary": "Origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  };
  if (origin && ALLOWED_ORIGINS.has(origin)) {
    headers["Access-Control-Allow-Origin"] = origin;
    headers["Access-Control-Allow-Headers"] = "authorization, apikey, content-type";
    headers["Access-Control-Allow-Methods"] = "POST, OPTIONS";
  }
  return headers;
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
  const { response, text } = await fetchBoundedText(PROJECT_URL + "/auth/v1/user", {
    method:"GET",
    headers:{apikey:PUBLISHABLE_KEY,Authorization:"Bearer "+match[1]},
  }, 32_768, "OWNER_SESSION_RESPONSE_TOO_LARGE");
  if (!response.ok) throw new Error("OWNER_SESSION_INVALID");
  let user: JsonObject;
  try {
    const parsed = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("OWNER_SESSION_RESPONSE_INVALID");
    user = parsed as JsonObject;
  } catch (error) {
    if (error instanceof Error && ["OWNER_SESSION_RESPONSE_TOO_LARGE","OWNER_SESSION_RESPONSE_INVALID"].includes(error.message)) throw error;
    throw new Error("OWNER_SESSION_RESPONSE_INVALID");
  }
  if (!isProjectIziOwnerUser(user)) throw new Error("PROJECT_IZI_OWNER_REQUIRED");
  return user.id;
}

async function rpc(
  name: "izi_get_project_izi_owner_id" | "izi_get_helius_api_key" | "izi_set_helius_api_key" | "izi_delete_helius_api_key",
  body: JsonObject = {},
): Promise<unknown> {
  if (!PROJECT_URL) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const { response, text } = await fetchBoundedText(PROJECT_URL + "/rest/v1/rpc/" + name, {
    method:"POST",headers:serviceHeaders(),body:JSON.stringify(body),
  }, 65_536, "VAULT_RESPONSE_TOO_LARGE");
  if (!response.ok) throw new Error("VAULT_OPERATION_FAILED_" + response.status);
  if (response.status === 204) return null;
  try { return JSON.parse(text); } catch { throw new Error("VAULT_RESPONSE_INVALID"); }
}

export async function handleIziProviderCredentialsRequest(req: Request): Promise<Response> {
  const origin = req.headers.get("origin");
  if (!PROJECT_RUNTIME_CONFIG) return json({ ok: false, code: "SERVER_CONFIGURATION_UNAVAILABLE" }, 503, origin);
  if (origin && !ALLOWED_ORIGINS.has(origin)) return json({ ok: false, code: "ORIGIN_NOT_ALLOWED" }, 403, origin);
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
  if (req.method !== "POST") return json({ ok: false, code: "POST_REQUIRED" }, 405, origin);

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
}

if (import.meta.main) Deno.serve(handleIziProviderCredentialsRequest);
