import "jsr:@supabase/functions-js/edge-runtime.d.ts";

import { readBoundedText } from "../_shared/bounded-response.ts";
import {
  hasWellFormedBearerAuthorization,
  isMarketProxyOriginAllowed,
  marketProxyCorsHeaders,
  readBoundedRequestText,
} from "../_shared/market-proxy-security.ts";

type JsonObject = Record<string, unknown>;

const BASE = "https://api.dexscreener.com";
const MAX_REQUEST_BYTES = 4_096;
const MAX_RESPONSE_BYTES = 1_500_000;
const REQUEST_TIMEOUT_MS = 8_000;
const CHAINS = new Set([
  "solana", "ethereum", "bsc", "base", "arbitrum", "optimism",
  "polygon", "avalanche", "sui", "ton", "aptos", "osmosis",
  "fantom", "linea", "scroll", "zksync",
]);

function json(body: JsonObject, status: number, origin: string | null): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...marketProxyCorsHeaders(origin),
      "Content-Type": "application/json; charset=utf-8",
    },
  });
}

function str(value: unknown, name: string, max = 160): string {
  if (typeof value !== "string" || !value.trim() || value.length > max) {
    throw new Error("INVALID_" + name.toUpperCase().replace(/[^A-Z0-9]+/g, "_"));
  }
  return value.trim();
}

function chain(value: unknown): string {
  const selected = str(value, "chain", 32).toLowerCase();
  if (!CHAINS.has(selected)) throw new Error("UNSUPPORTED_CHAIN");
  return selected;
}

function addressList(value: unknown): string {
  const values = Array.isArray(value) ? value : [value];
  if (values.length < 1 || values.length > 30) throw new Error("TOKEN_ADDRESS_COUNT_INVALID");
  return values.map((item) => str(item, "token address", 128)).join(",");
}

function resolvePath(action: string, params: JsonObject): string | null {
  switch (action) {
    case "search":
      return "/latest/dex/search?q=" + encodeURIComponent(str(params.query, "query", 120));
    case "token_pairs":
      return "/token-pairs/v1/" + encodeURIComponent(chain(params.chain)) + "/" +
        encodeURIComponent(str(params.address, "token address", 128));
    case "token_batch":
      return "/tokens/v1/" + encodeURIComponent(chain(params.chain)) + "/" +
        encodeURIComponent(addressList(params.addresses));
    case "pair":
      return "/latest/dex/pairs/" + encodeURIComponent(chain(params.chain)) + "/" +
        encodeURIComponent(str(params.pair_address, "pair address", 128));
    case "latest_profiles":
      return "/token-profiles/latest/v1";
    case "latest_boosts":
      return "/token-boosts/latest/v1";
    default:
      return null;
  }
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin");
  if (!isMarketProxyOriginAllowed(origin)) {
    return json({ ok: false, code: "ORIGIN_NOT_ALLOWED" }, 403, null);
  }
  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: marketProxyCorsHeaders(origin) });
  }
  if (req.method !== "POST") {
    return json({ ok: false, code: "POST_REQUIRED" }, 405, origin);
  }

  // Supabase gateway verify_jwt is enabled; this also requires a well-formed bearer header.
  const authorization = req.headers.get("authorization") ?? "";
  if (!hasWellFormedBearerAuthorization(authorization)) {
    return json({ ok: false, code: "AUTHENTICATION_REQUIRED" }, 401, origin);
  }

  let body: JsonObject;
  try {
    const raw = await readBoundedRequestText(req, MAX_REQUEST_BYTES);
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return json({ ok: false, code: "INVALID_JSON_OBJECT" }, 400, origin);
    }
    body = parsed as JsonObject;
  } catch (error) {
    const code = error instanceof Error && error.message === "REQUEST_BODY_TOO_LARGE"
      ? "REQUEST_BODY_TOO_LARGE"
      : error instanceof Error && error.message === "REQUEST_BODY_INVALID_UTF8"
      ? "REQUEST_BODY_INVALID_UTF8"
      : "INVALID_JSON_BODY";
    return json({ ok: false, code }, code === "REQUEST_BODY_TOO_LARGE" ? 413 : 400, origin);
  }

  const params = body.params && typeof body.params === "object" && !Array.isArray(body.params)
    ? body.params as JsonObject
    : {};
  let path: string | null;
  try {
    path = resolvePath(str(body.action, "action", 32), params);
  } catch (error) {
    const code = error instanceof Error && /^[A-Z0-9_]{1,64}$/.test(error.message)
      ? error.message
      : "INVALID_REQUEST";
    return json({ ok: false, code }, 400, origin);
  }
  if (!path) return json({ ok: false, code: "ACTION_NOT_ALLOWED" }, 400, origin);

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const upstream = await fetch(BASE + path, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    const raw = await readBoundedText(upstream, MAX_RESPONSE_BYTES);
    if (!upstream.ok) {
      return json({
        ok: false,
        provider: "dexscreener",
        code: "UPSTREAM_HTTP_" + upstream.status,
        upstream_status: upstream.status,
      }, 502, origin);
    }
    let data: unknown;
    try { data = JSON.parse(raw); }
    catch { return json({ ok: false, provider: "dexscreener", code: "UPSTREAM_INVALID_JSON" }, 502, origin); }
    return json({
      ok: true,
      provider: "DexScreener",
      source_type: "public_market_data",
      api_key_required: false,
      fetched_at: new Date().toISOString(),
      data,
    }, 200, origin);
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      return json({ ok: false, provider: "dexscreener", code: "UPSTREAM_TIMEOUT" }, 504, origin);
    }
    if (error instanceof Error && error.message === "UPSTREAM_RESPONSE_TOO_LARGE") {
      return json({ ok: false, provider: "dexscreener", code: "UPSTREAM_RESPONSE_TOO_LARGE" }, 502, origin);
    }
    return json({ ok: false, provider: "dexscreener", code: "UPSTREAM_REQUEST_FAILED" }, 502, origin);
  } finally {
    clearTimeout(timeout);
  }
});
