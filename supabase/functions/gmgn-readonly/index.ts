import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { fetchBoundedText, readBoundedText } from "../_shared/bounded-response.ts";
import { resolveSupabaseUserFromBearer } from "../_shared/owner-session.ts";

const GMGN_BASE = "https://openapi.gmgn.ai";
const MAX_REQUEST_BYTES = 32_768;
const MAX_GMGN_RESPONSE_BYTES = 2_000_000;
const MAX_GMGN_KEY_TEST_RESPONSE_BYTES = 256_000;
const MAX_SUPABASE_RPC_RESPONSE_BYTES = 65_536;
const MAX_SUPABASE_INSERT_RESPONSE_BYTES = 4_096;
const ALLOWED_CHAINS = new Set(["sol", "bsc", "base", "eth"]);
const INTERVALS = new Set(["1m", "5m", "1h", "6h", "24h"]);
const RESOLUTIONS = new Set(["30s", "1m", "5m", "15m", "1h", "4h", "1d"]);
const ORDER_FIELDS = new Set([
  "default", "swaps", "marketcap", "history_highest_market_cap", "liquidity",
  "volume", "holder_count", "smart_degen_count", "renowned_count", "gas_fee",
  "price", "change1m", "change5m", "change1h", "creation_timestamp",
]);

type JsonObject = Record<string, unknown>;

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Cache-Control": "no-store",
};

function jsonResponse(body: JsonObject, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json; charset=utf-8" },
  });
}

function asObject(value: unknown): JsonObject | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}

function safeGmgnCode(value: unknown): string | number | null {
  if (typeof value === "number" && Number.isSafeInteger(value)) return value;
  if (typeof value === "string" && /^[A-Za-z0-9_.-]{1,64}$/.test(value)) return value;
  return null;
}

function safePersistenceErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (/^(SUPABASE_INSERT_FAILED|GMGN_VAULT_OPERATION_FAILED)_[0-9]{3}$/.test(message)) return message;
  if (message === "UPSTREAM_TIMEOUT") return message;
  if (message === "SUPABASE_INSERT_RESPONSE_TOO_LARGE" ||
      message === "GMGN_VAULT_RESPONSE_TOO_LARGE" ||
      message === "GMGN_VAULT_RESPONSE_INVALID") return message;
  return "GMGN_PERSISTENCE_FAILED";
}

function asArray(value: unknown): JsonObject[] {
  if (Array.isArray(value)) return value.map(asObject).filter((v): v is JsonObject => !!v);
  const obj = asObject(value);
  if (!obj) return [];
  if (Array.isArray(obj.list)) return obj.list.map(asObject).filter((v): v is JsonObject => !!v);
  if (Array.isArray(obj.rank)) return obj.rank.map(asObject).filter((v): v is JsonObject => !!v);
  if (Array.isArray(obj.data)) return obj.data.map(asObject).filter((v): v is JsonObject => !!v);
  const nestedData = asObject(obj.data);
  if (nestedData && Array.isArray(nestedData.rank)) return nestedData.rank.map(asObject).filter((v): v is JsonObject => !!v);
  return [];
}

function boundedInt(value: unknown, fallback: number, min: number, max: number): number {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(min, Math.min(max, Math.floor(n)));
}

function numberOrNull(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function clamp01(value: number): number {
  return Math.max(0, Math.min(1, value));
}

function readBoolean(record: JsonObject, key: string): boolean | null {
  const value = record[key];
  if (value === true || value === 1 || value === "1" || value === "true") return true;
  if (value === false || value === 0 || value === "0" || value === "false") return false;
  return null;
}

function screenTrendingData(data: unknown, params: JsonObject): {
  summary: JsonObject;
  results: JsonObject[];
  persisted_data: JsonObject;
} {
  const chain = String(params.chain ?? "sol").toLowerCase();
  const inputRows = asArray(data);
  const scored: JsonObject[] = [];

  for (const row of inputRows) {
    const address = String(row.address ?? row.token_address ?? "");
    const symbol = String(row.symbol ?? row.name ?? "UNKNOWN");
    const reasons: string[] = [];
    const missing: string[] = [];
    const warnings: string[] = [];

    const requiredNumeric = [
      "buy_tax", "sell_tax", "rug_ratio", "bundler_rate",
      "dev_team_hold_rate", "top_10_holder_rate", "smart_degen_count",
      "renowned_count", "buys", "sells", "market_cap", "volume",
      "price_change_percent1h", "price_change_percent5m",
    ];

    const values: Record<string, number> = {};
    for (const key of requiredNumeric) {
      const n = numberOrNull(row[key]);
      if (n === null) missing.push(key);
      else values[key] = n;
    }

    if (!address) missing.push("address");
    let mintRenounced: boolean | null = null;
    let freezeRenounced: boolean | null = null;
    let openSource: boolean | null = null;
    let ownershipRenounced: boolean | null = null;
    let honeypot: boolean | null = null;

    if (chain === "sol") {
      mintRenounced = readBoolean(row, "renounced_mint");
      freezeRenounced = readBoolean(row, "renounced_freeze_account");
      if (mintRenounced === null) missing.push("renounced_mint");
      if (freezeRenounced === null) missing.push("renounced_freeze_account");
      else if (!freezeRenounced) warnings.push("Freeze authority has not been renounced.");
      if (mintRenounced === false) reasons.push("Mint authority is not renounced.");
    } else {
      honeypot = readBoolean(row, "is_honeypot");
      openSource = readBoolean(row, "is_open_source");
      ownershipRenounced = readBoolean(row, "is_renounced");
      if (honeypot === null) missing.push("is_honeypot");
      if (openSource === null) missing.push("is_open_source");
      if (ownershipRenounced === null) missing.push("is_renounced");
      if (honeypot === true) reasons.push("Honeypot flag is set.");
      if (openSource === false) reasons.push("Contract source is not verified/open source.");
      if (ownershipRenounced === false) reasons.push("Contract ownership is not renounced.");
    }

    if (values.buy_tax !== undefined && values.buy_tax > 0.10) reasons.push("Buy tax exceeds 10%.");
    if (values.sell_tax !== undefined && values.sell_tax > 0.10) reasons.push("Sell tax exceeds 10%.");
    if (values.rug_ratio !== undefined && values.rug_ratio > 0.60) reasons.push("GMGN rug-risk ratio exceeds 60%.");
    if (values.bundler_rate !== undefined && values.bundler_rate > 0.30) reasons.push("Bundler rate exceeds 30%.");
    if (values.dev_team_hold_rate !== undefined && values.dev_team_hold_rate > 0.10) reasons.push("Developer/team holdings exceed 10%.");
    if (values.top_10_holder_rate !== undefined && values.top_10_holder_rate > 0.40) reasons.push("Top-10 holder concentration exceeds 40%.");

    const confluence = (values.smart_degen_count ?? 0) + (values.renowned_count ?? 0);
    if (values.smart_degen_count !== undefined && values.renowned_count !== undefined && confluence < 1) {
      reasons.push("No GMGN smart-money or KOL confluence.");
    }

    const complete = missing.length === 0;
    const rejected = reasons.length > 0;
    const buyCount = values.buys ?? 0;
    const sellCount = values.sells ?? 0;
    const buyRatio = buyCount + sellCount > 0 ? buyCount / (buyCount + sellCount) : 0.5;
    const turnover = values.market_cap > 0 ? values.volume / values.market_cap : 0;
    const chg5m = (values.price_change_percent5m ?? 0) / 100;
    const chg1h = (values.price_change_percent1h ?? 0) / 100;

    const sMom5 = clamp01((chg5m + 0.05) / 0.30);
    const sMom1h = clamp01((chg1h + 0.10) / 0.60);
    const sBuy = clamp01((buyRatio - 0.40) / 0.30);
    const sTurnover = clamp01(turnover / 3.0);
    const sConsensus = clamp01(Math.log10(1 + confluence) / 2.5);
    const authorityScore = chain === "sol"
      ? ((mintRenounced === true && freezeRenounced === true) ? 0.5 : 0)
      : ((openSource === true && ownershipRenounced === true) ? 0.5 : 0);
    const sSafety = authorityScore +
      (values.top_10_holder_rate === undefined ? 0 : 0.5 * clamp01((0.40 - values.top_10_holder_rate) / 0.40));
    const score = Math.round(
      30 * sMom5 + 12 * sMom1h + 18 * sBuy + 12 * sTurnover +
      12 * sConsensus + 10 * sSafety
    );

    if (buyRatio < 0.42) warnings.push("Sell pressure is dominant in the sampled interval.");
    if (chg1h <= -0.12 && chg5m <= -0.06) warnings.push("Short-term and one-hour momentum are both negative.");
    if (values.liquidity === undefined && numberOrNull(row.liquidity) === null) warnings.push("Liquidity data is unavailable.");

    const status = rejected ? "REJECTED" : (complete ? "QUALIFIED" : "INCOMPLETE");
    const screen = {
      status,
      score,
      score_max: 94,
      score_method: "deterministic momentum/risk heuristic; excludes developer-history and LLM scoring",
      hard_gate_reasons: reasons,
      missing_fields: [...new Set(missing)],
      warnings,
      confluence_count: confluence,
      buy_ratio: Number(buyRatio.toFixed(4)),
      turnover_ratio: Number(turnover.toFixed(4)),
      price_change_5m_pct: values.price_change_percent5m ?? null,
      price_change_1h_pct: values.price_change_percent1h ?? null,
    };

    scored.push({
      address,
      symbol,
      name: row.name ?? null,
      market_cap_usd: values.market_cap ?? null,
      liquidity_usd: numberOrNull(row.liquidity),
      volume_usd_interval: values.volume ?? null,
      smart_money_count: values.smart_degen_count ?? null,
      kol_count: values.renowned_count ?? null,
      ...screen,
      source_record: row,
    });
  }

  const order = (status: unknown) => status === "QUALIFIED" ? 0 : status === "INCOMPLETE" ? 1 : 2;
  scored.sort((a, b) => order(a.status) - order(b.status) ||
    Number(b.score ?? 0) - Number(a.score ?? 0));

  const qualified = scored.filter((r) => r.status === "QUALIFIED").length;
  const incomplete = scored.filter((r) => r.status === "INCOMPLETE").length;
  const rejected = scored.filter((r) => r.status === "REJECTED").length;

  const persistedRows = scored.map((r) => ({
    ...(asObject(r.source_record) ?? {}),
    izi_screen: {
      status: r.status,
      score: r.score,
      score_max: r.score_max,
      score_method: r.score_method,
      hard_gate_reasons: r.hard_gate_reasons,
      missing_fields: r.missing_fields,
      warnings: r.warnings,
      confluence_count: r.confluence_count,
      buy_ratio: r.buy_ratio,
      turnover_ratio: r.turnover_ratio,
    },
  }));

  return {
    summary: {
      chain,
      interval: String(params.interval ?? "1h"),
      scanned: scored.length,
      qualified,
      incomplete,
      rejected,
      score_max: 94,
      llm_used: false,
      note: "Only complete records passing deterministic hard gates are QUALIFIED. Missing safety data never counts as a pass.",
    },
    results: scored,
    persisted_data: { rank: persistedRows },
  };
}


function addQuery(params: URLSearchParams, key: string, value: unknown) {
  if (value === undefined || value === null || value === "") return;
  if (Array.isArray(value)) {
    for (const item of value) {
      if (item !== undefined && item !== null && item !== "") params.append(key, String(item));
    }
  } else if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    params.set(key, String(value));
  }
}

function validateChain(value: unknown): string {
  const chain = String(value ?? "sol").toLowerCase();
  if (!ALLOWED_CHAINS.has(chain)) throw new Error("Unsupported chain for current PROJECT IZI journal: sol, bsc, base, eth.");
  return chain;
}

function requireString(value: unknown, field: string, max = 160): string {
  if (typeof value !== "string" || value.trim().length === 0 || value.length > max) {
    throw new Error("Invalid or missing " + field + ".");
  }
  return value.trim();
}

function validateWalletAddresses(value: unknown): string[] {
  const input = Array.isArray(value) ? value : [value];
  if (input.length < 1 || input.length > 20) throw new Error("Provide 1 to 20 wallet addresses.");
  return input.map((v) => requireString(v, "wallet address", 128));
}

function buildRequest(action: string, input: JsonObject): {
  method: "GET" | "POST";
  path: string;
  query: Record<string, unknown>;
  body?: JsonObject;
} {
  const p = asObject(input.params) ?? {};
  const chain = validateChain(p.chain);

  switch (action) {
    case "connection_test":
      return { method: "GET", path: "/v1/user/info", query: {} };

    case "market_trending": {
      const interval = String(p.interval ?? "1h");
      if (!INTERVALS.has(interval)) throw new Error("Unsupported interval.");
      const query: Record<string, unknown> = {
        chain,
        interval,
        limit: boundedInt(p.limit, 50, 1, 100),
      };
      if (p.order_by !== undefined) {
        const orderBy = String(p.order_by);
        if (!ORDER_FIELDS.has(orderBy)) throw new Error("Unsupported order_by field.");
        query.order_by = orderBy;
      }
      if (p.direction !== undefined) {
        const direction = String(p.direction).toLowerCase();
        if (!["asc", "desc"].includes(direction)) throw new Error("direction must be asc or desc.");
        query.direction = direction;
      }
      const filters = p.filters === undefined ? [] : (Array.isArray(p.filters) ? p.filters : [p.filters]);
      if (filters.length > 12 || filters.some((f) => typeof f !== "string" || f.length > 48)) {
        throw new Error("Invalid market filter list.");
      }
      if (filters.length) query.filters = filters;
      const platforms = p.platforms === undefined ? [] : (Array.isArray(p.platforms) ? p.platforms : [p.platforms]);
      if (platforms.length > 12 || platforms.some((v) => typeof v !== "string" || v.length > 48)) {
        throw new Error("Invalid platform list.");
      }
      if (platforms.length) query.platforms = platforms;
      const numericMetrics = [
        "min_volume", "max_volume", "min_liquidity", "max_liquidity",
        "min_marketcap", "max_marketcap", "min_swaps", "max_swaps",
        "min_holder_count", "max_holder_count", "min_smart_degen_count",
        "max_smart_degen_count", "min_renowned_count", "max_renowned_count",
        "min_insider_rate", "max_insider_rate", "min_bundler_rate",
        "max_bundler_rate", "min_top10_holder_rate", "max_top10_holder_rate",
        "min_price_change_percent", "max_price_change_percent",
      ];
      for (const metric of numericMetrics) {
        if (p[metric] !== undefined) {
          const n = numberOrNull(p[metric]);
          if (n === null || Math.abs(n) > 1e15) throw new Error("Invalid numeric filter: " + metric);
          query[metric] = n;
        }
      }
      return { method: "GET", path: "/v1/market/rank", query };
    }

    case "smartmoney":
    case "kol":
      return {
        method: "GET",
        path: action === "smartmoney" ? "/v1/user/smartmoney" : "/v1/user/kol",
        query: { chain, limit: boundedInt(p.limit, 100, 1, 100) },
      };

    case "token_search":
      return {
        method: "GET",
        path: "/v1/market/search",
        query: {
          q: requireString(p.query, "search query", 160),
          ...(p.chain ? { chain } : {}),
        },
      };

    case "token_info":
      return { method: "GET", path: "/v1/token/info", query: { chain, address: requireString(p.address, "token address") } };
    case "token_security":
      return { method: "GET", path: "/v1/token/security", query: { chain, address: requireString(p.address, "token address") } };
    case "token_pool_info":
      return { method: "GET", path: "/v1/token/pool_info", query: { chain, address: requireString(p.address, "token address") } };
    case "token_top_holders":
      return {
        method: "GET",
        path: "/v1/market/token_top_holders",
        query: { chain, address: requireString(p.address, "token address"), limit: boundedInt(p.limit, 20, 1, 100) },
      };
    case "token_top_traders":
      return {
        method: "GET",
        path: "/v1/market/token_top_traders",
        query: { chain, address: requireString(p.address, "token address"), limit: boundedInt(p.limit, 20, 1, 100) },
      };
    case "token_kline": {
      const resolution = String(p.resolution ?? "1m");
      if (!RESOLUTIONS.has(resolution)) throw new Error("Unsupported K-line resolution.");
      const query: Record<string, unknown> = {
        chain,
        address: requireString(p.address, "token address"),
        resolution,
      };
      if (p.from !== undefined) query.from = boundedInt(p.from, 0, 0, 4102444800);
      if (p.to !== undefined) query.to = boundedInt(p.to, 0, 0, 4102444800);
      return { method: "GET", path: "/v1/market/token_kline", query };
    }
    case "wallet_activity":
      return {
        method: "GET",
        path: "/v1/user/wallet_activity",
        query: {
          chain,
          wallet_address: requireString(p.wallet_address, "wallet address", 128),
          limit: boundedInt(p.limit, 50, 1, 100),
          ...(typeof p.cursor === "string" ? { cursor: p.cursor.slice(0, 512) } : {}),
        },
      };
    case "wallet_stats": {
      const addresses = validateWalletAddresses(p.wallet_address);
      if (addresses.length !== 1) throw new Error("wallet_stats accepts one wallet address per request.");
      const period = String(p.period ?? "7d");
      if (!["7d", "30d"].includes(period)) throw new Error("Unsupported wallet stats period.");
      return {
        method: "GET",
        path: "/v1/user/wallet_stats",
        query: { chain, wallet_address: addresses[0], period },
      };
    }
    case "hot_searches": {
      if (!Array.isArray(p.params) || p.params.length < 1 || p.params.length > 10 ||
          p.params.some((v) => !asObject(v))) {
        throw new Error("hot_searches requires 1 to 10 parameter objects.");
      }
      return { method: "POST", path: "/v1/market/hot_searches", query: {}, body: { params: p.params as JsonObject[] } };
    }
    case "market_signal": {
      if (!Array.isArray(p.groups) || p.groups.length < 1 || p.groups.length > 10 ||
          p.groups.some((v) => !asObject(v))) {
        throw new Error("market_signal requires 1 to 10 group objects.");
      }
      return { method: "POST", path: "/v1/market/token_signal", query: {}, body: { chain, groups: p.groups as JsonObject[] } };
    }
    default:
      throw new Error("Action not allowed. This gateway is read-only.");
  }
}

function getPublishableKey(): string | null {
  const keySet = Deno.env.get("SUPABASE_PUBLISHABLE_KEYS");
  if (keySet) {
    try {
      const parsed = JSON.parse(keySet) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* try legacy fallback */ }
  }
  return Deno.env.get("SUPABASE_ANON_KEY") ?? null;
}

async function resolveAuthenticatedUserId(authorization: string): Promise<string | null> {
  const user = await resolveSupabaseUserFromBearer(
    authorization,
    Deno.env.get("SUPABASE_URL") ?? "",
    getPublishableKey() ?? "",
  );
  const id = user?.id;
  return typeof id === "string" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id)
    ? id
    : null;
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function insertRows(
  table: string,
  rows: JsonObject[],
  userJwt: string,
): Promise<number> {
  if (rows.length === 0) return 0;
  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const publishableKey = getPublishableKey();
  if (!supabaseUrl || !publishableKey) throw new Error("Supabase client environment is unavailable for persistence.");
  const { response } = await fetchBoundedText(
    supabaseUrl + "/rest/v1/" + table + "?on_conflict=owner_id,event_key",
    {
      method: "POST",
      headers: {
        apikey: publishableKey,
        Authorization: "Bearer " + userJwt,
        "Content-Type": "application/json",
        Prefer: "resolution=ignore-duplicates,return=minimal",
      },
      body: JSON.stringify(rows),
    },
    MAX_SUPABASE_INSERT_RESPONSE_BYTES,
    "SUPABASE_INSERT_RESPONSE_TOO_LARGE",
    10_000,
  );
  if (!response.ok) throw new Error("SUPABASE_INSERT_FAILED_" + response.status);
  return rows.length;
}


function getServiceRoleKey(): string | null {
  const legacy = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (legacy) return legacy;
  const secretKeys = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (secretKeys) {
    try {
      const parsed = JSON.parse(secretKeys) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy fallback handled above */ }
  }
  return null;
}

async function callUserRpc(
  name: "izi_set_gmgn_api_key" | "izi_get_gmgn_api_key" | "izi_delete_gmgn_api_key",
  body: JsonObject,
): Promise<unknown> {
  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceRoleKey = getServiceRoleKey();
  if (!supabaseUrl || !serviceRoleKey) {
    throw new Error("Supabase server-side secret key is unavailable for GMGN Vault operations.");
  }
  const { response, text } = await fetchBoundedText(
    supabaseUrl + "/rest/v1/rpc/" + name,
    {
      method: "POST",
      headers: {
        apikey: serviceRoleKey,
        Authorization: "Bearer " + serviceRoleKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    },
    MAX_SUPABASE_RPC_RESPONSE_BYTES,
    "GMGN_VAULT_RESPONSE_TOO_LARGE",
    10_000,
  );
  if (!response.ok) throw new Error("GMGN_VAULT_OPERATION_FAILED_" + response.status);
  if (response.status === 204) return null;
  try { return JSON.parse(text); } catch { throw new Error("GMGN_VAULT_RESPONSE_INVALID"); }
}

async function getUserGmgnApiKey(ownerId: string): Promise<string | null> {
  const value = await callUserRpc("izi_get_gmgn_api_key", { p_owner_id: ownerId });
  return typeof value === "string" && value.length >= 16 ? value : null;
}

type GmgnKeyFailureReason =
  | "invalid_key" | "ip_blocked" | "auth_request_rejected" | "rejected"
  | "timeout" | "response_too_large" | "unavailable";

async function testGmgnApiKey(apiKey: string): Promise<{
  ok: boolean;
  status: number;
  code: string | number | null;
  failureReason: GmgnKeyFailureReason;
}> {
  const timestamp = Math.floor(Date.now() / 1000);
  const clientId = crypto.randomUUID();
  const query = new URLSearchParams({ timestamp: String(timestamp), client_id: clientId });
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  let status = 0;
  try {
    const response = await fetch(GMGN_BASE + "/v1/user/info?" + query.toString(), {
      method: "GET",
      headers: {
        "X-APIKEY": apiKey,
        "Content-Type": "application/json",
        "User-Agent": "PROJECT-IZI-Supabase/0.3",
      },
      signal: controller.signal,
    });
    status = response.status;
    const raw = await readBoundedText(
      response,
      MAX_GMGN_KEY_TEST_RESPONSE_BYTES,
      "GMGN_KEY_TEST_RESPONSE_TOO_LARGE",
    );
    let payload: JsonObject | null = null;
    try { payload = asObject(JSON.parse(raw)); } catch { payload = null; }
    const success = response.ok && (payload?.code === 0 || payload?.code === "0");
    const providerMessage = String(payload?.message ?? payload?.error ?? "").toLowerCase();
    let failureReason: GmgnKeyFailureReason = "rejected";
    if (status === 401 && (
      providerMessage.includes("api key invalid") ||
      providerMessage.includes("auth_key_invalid") ||
      providerMessage.includes("key does not exist") ||
      providerMessage.includes("key has been deleted")
    )) failureReason = "invalid_key";
    else if (status === 403 && (
      providerMessage.includes("ip") ||
      providerMessage.includes("whitelist") ||
      providerMessage.includes("auth_ip_blocked")
    )) failureReason = "ip_blocked";
    else if (status === 401 && (
      providerMessage.includes("timestamp") ||
      providerMessage.includes("client_id") ||
      providerMessage.includes("replay")
    )) failureReason = "auth_request_rejected";
    return {
      ok: success,
      status,
      code: safeGmgnCode(payload?.code),
      failureReason: success ? "rejected" : failureReason,
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    const failureReason: GmgnKeyFailureReason = error instanceof Error && error.name === "AbortError"
      ? "timeout"
      : message === "GMGN_KEY_TEST_RESPONSE_TOO_LARGE"
      ? "response_too_large"
      : "unavailable";
    return { ok: false, status, code: null, failureReason };
  } finally {
    clearTimeout(timeout);
  }
}

async function persistTokenRecords(
  action: string,
  data: unknown,
  params: JsonObject,
  ownerId: string,
  userJwt: string,
): Promise<number> {
  const records = asArray(data);
  const now = Math.floor(Date.now() / 1000);
  const chain = String(params.chain ?? "sol");
  const addressFallback = typeof params.address === "string" ? params.address : null;
  const targets = records.length ? records : [asObject(data) ?? {}];
  const rows: JsonObject[] = [];
  for (const record of targets) {
    const nestedToken = asObject(record.base_token) ?? asObject(record.token) ?? {};
    const address = String(
      record.address ?? record.token_address ?? record.base_address ??
      nestedToken.address ?? addressFallback ?? ""
    );
    if (!address) continue;
    const payload = action === "token_kline" ? { ...record, candles: data } : record;
    rows.push({
      owner_id: ownerId,
      event_key: await sha256Hex([ownerId, chain, address, action, String(now), JSON.stringify(payload)].join("|")),
      chain,
      token_address: address,
      observed_at_epoch_s: now,
      record_json: { source: "gmgn", action, observed_at_utc: new Date().toISOString(), record: payload },
    });
  }
  return insertRows("gmgn_token_intelligence_snapshots", rows, userJwt);
}

async function persistTradeFeed(
  action: "smartmoney" | "kol",
  data: unknown,
  params: JsonObject,
  ownerId: string,
  userJwt: string,
): Promise<number> {
  const chain = String(params.chain ?? "sol");
  const period = String(params.period ?? "7d");
  const flowWindow = String(params.flow_window ?? "1h");
  const records = asArray(data);
  const now = Math.floor(Date.now() / 1000);
  const sourceRunId = Date.now() * 2048 + (crypto.getRandomValues(new Uint16Array(1))[0] % 2048);
  const category = action === "smartmoney" ? "smartdegen" : "kol";
  const runKey = await sha256Hex([ownerId, sourceRunId, chain, category].join("|"));
  const runRows: JsonObject[] = [{
    owner_id: ownerId,
    event_key: runKey,
    source_run_id: sourceRunId,
    chain,
    category,
    period: ["7d", "30d"].includes(period) ? period : "7d",
    flow_window: ["1m", "5m", "1h", "6h", "24h"].includes(flowWindow) ? flowWindow : "1h",
    observed_at_epoch_s: now,
    trade_records_returned: records.length,
    wallet_profiles_enriched: 0,
    coverage_json: { source: "gmgn", action, returned_records: records.length, raw_response_has_more: asObject(data)?.next_page_token !== undefined },
  }];
  await insertRows("gmgn_refresh_runs", runRows, userJwt);

  const tradeRows: JsonObject[] = [];
  const flowGroups = new Map<string, { buy: number; sell: number; buyers: Set<string>; sellers: Set<string>; buyCount: number; sellCount: number; symbol: string | null; records: number }>();
  for (const record of records) {
    const wallet = String(record.maker ?? record.wallet_address ?? record.address ?? "");
    const token = String(record.base_address ?? record.token_address ?? "");
    const side = String(record.side ?? "").toLowerCase();
    const timestamp = boundedInt(record.timestamp, now, 0, 4102444800);
    if (!wallet || !token || !["buy", "sell"].includes(side)) continue;
    const tokenObj = asObject(record.base_token) ?? {};
    const symbol = typeof tokenObj.symbol === "string" ? tokenObj.symbol : (typeof record.symbol === "string" ? record.symbol : null);
    const amountUsd = numberOrNull(record.amount_usd ?? record.cost_usd);
    const priceUsd = numberOrNull(record.price_usd);
    const identity = [
      chain, category, record.transaction_hash ?? record.tx_hash ?? record.id ?? "",
      wallet, token, side, timestamp, amountUsd ?? "",
    ].join("|");
    const key = await sha256Hex(identity);
    const isOpenClose = numberOrNull(record.is_open_or_close);
    tradeRows.push({
      owner_id: ownerId,
      event_key: key,
      observation_key: key,
      chain,
      category,
      wallet_address: wallet,
      token_address: token,
      symbol,
      side,
      position_action: isOpenClose === null ? null : (isOpenClose === 0 ? "OPEN_OR_ADD" : "CLOSE_OR_REDUCE"),
      amount_usd: amountUsd,
      price_usd: priceUsd,
      upstream_timestamp_epoch_s: timestamp,
      first_seen_at_epoch_s: now,
      last_seen_at_epoch_s: now,
      record_json: record,
    });

    const group = flowGroups.get(token) ?? {
      buy: 0, sell: 0, buyers: new Set<string>(), sellers: new Set<string>(),
      buyCount: 0, sellCount: 0, symbol, records: 0,
    };
    group.records += 1;
    if (side === "buy") {
      group.buy += amountUsd ?? 0;
      group.buyers.add(wallet);
      group.buyCount += 1;
    } else {
      group.sell += amountUsd ?? 0;
      group.sellers.add(wallet);
      group.sellCount += 1;
    }
    flowGroups.set(token, group);
  }

  const tradeCount = await insertRows("gmgn_trade_observations", tradeRows, userJwt);
  const flowRows: JsonObject[] = [];
  for (const [token, group] of flowGroups) {
    const total = group.buy + group.sell;
    flowRows.push({
      owner_id: ownerId,
      event_key: await sha256Hex([ownerId, sourceRunId, token, category, flowWindow].join("|")),
      source_run_id: sourceRunId,
      chain,
      category,
      flow_window: ["1m", "5m", "1h", "6h", "24h"].includes(flowWindow) ? flowWindow : "1h",
      token_address: token,
      symbol: group.symbol,
      observed_at_epoch_s: now,
      buy_usd: group.buy,
      sell_usd: group.sell,
      net_flow_usd: group.buy - group.sell,
      buyer_count: group.buyers.size,
      seller_count: group.sellers.size,
      buy_pressure_pct: total > 0 ? (group.buy / total) * 100 : null,
      buy_count: group.buyCount,
      sell_count: group.sellCount,
      flow_candidate: group.buy > group.sell && group.buyers.size >= 2,
      record_json: { source: "gmgn", records_in_sample: group.records, sample_only: true },
    });
  }
  const flowCount = await insertRows("gmgn_token_flow_snapshots", flowRows, userJwt);
  return 1 + tradeCount + flowCount;
}

async function persistWalletActivity(
  data: unknown,
  params: JsonObject,
  ownerId: string,
  userJwt: string,
): Promise<number> {
  const chain = String(params.chain ?? "sol");
  const records = asArray(data);
  const now = Math.floor(Date.now() / 1000);
  const rows: JsonObject[] = [];
  for (const record of records) {
    const wallet = String(record.maker ?? record.wallet_address ?? params.wallet_address ?? "");
    const token = String(record.base_address ?? record.token_address ?? "");
    const txHash = record.transaction_hash ?? record.tx_hash ?? null;
    const timestamp = boundedInt(record.timestamp ?? record.block_time, now, 0, 4102444800);
    const eventType = String(record.side ?? record.event_type ?? record.type ?? "unknown");
    if (!wallet || !token) continue;
    const key = await sha256Hex([ownerId, chain, wallet, txHash ?? "", token, timestamp, eventType].join("|"));
    const tokenObj = asObject(record.base_token) ?? {};
    rows.push({
      owner_id: ownerId,
      event_key: key,
      chain,
      wallet_address: wallet,
      token_address: token,
      symbol: typeof tokenObj.symbol === "string" ? tokenObj.symbol : (typeof record.symbol === "string" ? record.symbol : null),
      event_type: eventType,
      token_amount: numberOrNull(record.token_amount ?? record.base_amount),
      cost_usd: numberOrNull(record.amount_usd ?? record.cost_usd),
      buy_cost_usd: numberOrNull(record.buy_cost_usd),
      gas_usd: numberOrNull(record.gas_usd),
      price_usd: numberOrNull(record.price_usd),
      upstream_timestamp_epoch_s: timestamp,
      tx_hash: txHash === null ? null : String(txHash),
      first_seen_at_epoch_s: now,
      last_seen_at_epoch_s: now,
      record_json: record,
    });
  }
  return insertRows("gmgn_activity_events", rows, userJwt);
}

export async function handleGmgnReadonlyRequest(req: Request): Promise<Response> {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return jsonResponse({ ok: false, error: "POST required." }, 405);

  const authorizationHeader = req.headers.get("Authorization") ?? "";
  if (!Deno.env.get("SUPABASE_URL") || !getPublishableKey()) {
    return jsonResponse({ ok: false, code: "AUTH_CONFIGURATION_UNAVAILABLE" }, 503);
  }
  const ownerId = await resolveAuthenticatedUserId(authorizationHeader);
  if (!ownerId) {
    return jsonResponse({ ok: false, code: "AUTHENTICATED_USER_REQUIRED", message: "A valid Supabase user session is required." }, 401);
  }

  // Keep the verified user token for RLS-scoped writes; the service-role key
  // remains server-side and is used only for the Vault RPC.
  const userJwtMatch = authorizationHeader.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i);
  if (!userJwtMatch) {
    return jsonResponse({ ok: false, code: "INVALID_USER_AUTHORIZATION", message: "A valid Supabase user session is required." }, 401);
  }
  const userJwt = userJwtMatch[1];

  const declaredLength = req.headers.get("content-length");
  if (declaredLength !== null) {
    if (!/^[0-9]+$/.test(declaredLength)) {
      return jsonResponse({ ok: false, code: "INVALID_CONTENT_LENGTH" }, 400);
    }
    if (Number(declaredLength) > MAX_REQUEST_BYTES) {
      return jsonResponse({ ok: false, code: "GMGN_REQUEST_TOO_LARGE" }, 413);
    }
  }

  let input: JsonObject;
  try {
    const raw = await readBoundedText(new Response(req.body), MAX_REQUEST_BYTES, "GMGN_REQUEST_TOO_LARGE");
    const parsed = asObject(JSON.parse(raw));
    if (!parsed) return jsonResponse({ ok: false, error: "JSON object required." }, 400);
    input = parsed;
  } catch (error) {
    if (error instanceof Error && error.message === "GMGN_REQUEST_TOO_LARGE") {
      return jsonResponse({ ok: false, code: "GMGN_REQUEST_TOO_LARGE" }, 413);
    }
    return jsonResponse({ ok: false, error: "Invalid JSON body." }, 400);
  }

  const action = String(input.action ?? "");
  const params = asObject(input.params) ?? {};

  if (action === "configure_key") {
    const submittedKey = typeof params.api_key === "string" ? params.api_key.trim() : "";
    if (submittedKey.length < 16 || submittedKey.length > 512 || /\s/.test(submittedKey)) {
      return jsonResponse({ ok: false, code: "INVALID_GMGN_API_KEY_FORMAT", message: "GMGN API Key format is invalid." }, 400);
    }
    const tested = await testGmgnApiKey(submittedKey);
    if (!tested.ok) {
      let failureCode = "GMGN_API_KEY_VERIFICATION_FAILED";
      let failureMessage = "GMGN rejected the read-only API Key or returned an unusable response. No raw provider details are exposed.";
      if (tested.failureReason === "invalid_key") {
        failureCode = "GMGN_API_KEY_INVALID";
        failureMessage = "GMGN menyatakan API Key tidak valid, tidak ditemukan, atau sudah dihapus. Key tidak disimpan.";
      } else if (tested.failureReason === "ip_blocked") {
        failureCode = "GMGN_IP_NOT_ALLOWED";
        failureMessage = "GMGN menolak alamat IP asal permintaan (HTTP 403). Tidak ada VPS atau proxy yang dibuat.";
      } else if (tested.failureReason === "auth_request_rejected") {
        failureCode = "GMGN_AUTH_REQUEST_REJECTED";
        failureMessage = "GMGN menolak parameter waktu atau client_id autentikasi. Coba ulang sekali setelah beberapa detik.";
      } else if (tested.failureReason === "timeout") {
        failureCode = "GMGN_API_KEY_TEST_TIMEOUT";
        failureMessage = "GMGN API Key verification timed out.";
      } else if (tested.failureReason === "response_too_large") {
        failureCode = "GMGN_API_KEY_RESPONSE_TOO_LARGE";
        failureMessage = "GMGN API Key verification response exceeded the configured byte limit.";
      } else if (tested.failureReason === "unavailable") {
        failureCode = "GMGN_API_KEY_TEST_UNAVAILABLE";
        failureMessage = "GMGN API Key verification could not complete. No raw network or provider details are exposed.";
      }
      return jsonResponse({
        ok: false,
        code: failureCode,
        upstream_status: tested.status,
        upstream_code: tested.code,
        message: failureMessage,
        key_saved: false,
      }, tested.status === 401 ? 401 : tested.status === 403 ? 403 : 502);
    }
    try {
      await callUserRpc("izi_set_gmgn_api_key", { p_owner_id: ownerId, p_api_key: submittedKey });
      return jsonResponse({
        ok: true,
        source: "gmgn",
        action,
        key_saved: true,
        storage: "supabase_vault",
        verification: "passed",
        message: "GMGN read-only API Key verified and stored encrypted for this Supabase user.",
      });
    } catch (error) {
      return jsonResponse({
        ok: false,
        code: "GMGN_API_KEY_STORAGE_FAILED",
        persistence_error: safePersistenceErrorCode(error),
        key_saved: false,
        message: "Unable to store GMGN API Key. Raw database details are not exposed.",
      }, 502);
    }
  }

  if (action === "key_status") {
    try {
      const storedKey = await getUserGmgnApiKey(ownerId);
      return jsonResponse({
        ok: true,
        action,
        configured: Boolean(storedKey),
        storage: storedKey ? "supabase_vault" : "not_configured",
      });
    } catch (error) {
      return jsonResponse({
        ok: false,
        code: "GMGN_KEY_STATUS_FAILED",
        persistence_error: safePersistenceErrorCode(error),
        message: "Unable to read GMGN key status. Raw database details are not exposed.",
      }, 502);
    }
  }

  if (action === "disconnect_key") {
    try {
      await callUserRpc("izi_delete_gmgn_api_key", { p_owner_id: ownerId });
      return jsonResponse({ ok: true, action, deleted: true });
    } catch (error) {
      return jsonResponse({
        ok: false,
        code: "GMGN_KEY_DELETE_FAILED",
        persistence_error: safePersistenceErrorCode(error),
        message: "Unable to remove GMGN API Key. Raw database details are not exposed.",
      }, 502);
    }
  }

  let apiKey: string | null = null;
  try {
    apiKey = await getUserGmgnApiKey(ownerId);
  } catch (error) {
    return jsonResponse({
      ok: false,
      code: "GMGN_VAULT_READ_FAILED",
      persistence_error: safePersistenceErrorCode(error),
      message: "Unable to read the user's encrypted GMGN key. Raw database details are not exposed.",
    }, 502);
  }
  if (!apiKey) {
    return jsonResponse({
      ok: false,
      code: "GMGN_API_KEY_NOT_CONFIGURED",
      message: "Connect a GMGN read-only API Key first. It will be stored encrypted in Supabase Vault and never returned to the browser.",
    }, 503);
  }

  const requestInput: JsonObject = action === "screen"
    ? { ...input, params: {
        ...params,
        interval: params.interval ?? "1h",
        limit: boundedInt(params.limit, 100, 1, 100),
        order_by: params.order_by ?? "volume",
        direction: params.direction ?? "desc",
        ...(params.filters === undefined && String(params.chain ?? "sol").toLowerCase() === "sol"
          ? { filters: ["not_wash_trading"] }
          : {}),
      } }
    : input;
  const requestAction = action === "screen" ? "market_trending" : action;
  let prepared: ReturnType<typeof buildRequest>;
  try {
    prepared = buildRequest(requestAction, requestInput);
  } catch (error) {
    return jsonResponse({ ok: false, error: error instanceof Error ? error.message : "Invalid request." }, 400);
  }

  const timestamp = Math.floor(Date.now() / 1000);
  const clientId = crypto.randomUUID();
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(prepared.query)) addQuery(query, key, value);
  query.set("timestamp", String(timestamp));
  query.set("client_id", clientId);

  const url = GMGN_BASE + prepared.path + "?" + query.toString();
  const headers = new Headers({
    "X-APIKEY": apiKey,
    "Content-Type": "application/json",
    "User-Agent": "PROJECT-IZI-Supabase/0.2",
  });

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12_000);

  try {
    const upstream = await fetch(url, {
      method: prepared.method,
      headers,
      body: prepared.body ? JSON.stringify(prepared.body) : undefined,
      signal: controller.signal,
    });

    if (!upstream.ok) {
      const resetHeader = upstream.headers.get("X-RateLimit-Reset");
      try { await upstream.body?.cancel(); } catch { /* best-effort cancellation */ }
      return jsonResponse({
        ok: false,
        source: "gmgn",
        action,
        status: upstream.status,
        code: "GMGN_HTTP_" + upstream.status,
        rate_limit_reset: resetHeader && /^[0-9]{1,12}$/.test(resetHeader) ? resetHeader : null,
        message: "GMGN upstream request failed. Provider response details are not exposed.",
      }, upstream.status);
    }

    const raw = await readBoundedText(upstream, MAX_GMGN_RESPONSE_BYTES, "GMGN_RESPONSE_TOO_LARGE");
    let envelope: JsonObject | null = null;
    try { envelope = asObject(JSON.parse(raw)); } catch { envelope = null; }
    if (!envelope || !(envelope.code === 0 || envelope.code === "0")) {
      return jsonResponse({
        ok: false,
        source: "gmgn",
        action,
        status: upstream.status,
        code: safeGmgnCode(envelope?.code) ?? "GMGN_RESPONSE_INVALID",
        message: "GMGN returned an invalid or non-success API envelope. Raw provider details are not exposed.",
      }, 502);
    }

    const rawData = envelope.data ?? null;
    const screening = action === "screen"
      ? screenTrendingData(rawData, params)
      : null;
    const data = rawData;
    const persistedData = screening ? screening.persisted_data : data;
    let persistedRows = 0;
    const shouldPersist = input.persist !== false;
    if (shouldPersist) {
      try {
        if (action === "smartmoney" || action === "kol") {
          persistedRows = await persistTradeFeed(action, data, asObject(input.params) ?? {}, ownerId, userJwt);
        } else if (action === "wallet_activity") {
          persistedRows = await persistWalletActivity(data, asObject(input.params) ?? {}, ownerId, userJwt);
        } else if (action === "screen") {
          persistedRows = await persistTokenRecords("screen", persistedData, params, ownerId, userJwt);
        } else if ([
          "market_trending", "token_info", "token_security", "token_pool_info",
          "token_top_holders", "token_top_traders", "token_kline",
        ].includes(action)) {
          persistedRows = await persistTokenRecords(action, data, params, ownerId, userJwt);
        }
      } catch (error) {
        return jsonResponse({
          ok: false,
          source: "gmgn",
          action,
          persistence: "failed",
          persistence_error: safePersistenceErrorCode(error),
          message: "GMGN query succeeded, but saving the result to Supabase failed. Raw database details are not exposed.",
        }, 502);
      }
    }

    return jsonResponse({
      ok: true,
      source: "gmgn",
      action,
      observed_at_utc: new Date().toISOString(),
      status: upstream.status,
      persisted_rows: persistedRows,
      persistence: shouldPersist ? "completed_or_not_applicable" : "skipped_by_request",
      screening: screening ? {
        ...screening.summary,
        results: screening.results.map(({ source_record: _source, ...result }) => result),
      } : undefined,
      data,
    });
  } catch (error) {
    const code = error instanceof Error && error.name === "AbortError"
      ? "GMGN_UPSTREAM_TIMEOUT"
      : error instanceof Error && error.message === "GMGN_RESPONSE_TOO_LARGE"
      ? "GMGN_RESPONSE_TOO_LARGE"
      : "GMGN_UPSTREAM_REQUEST_FAILED";
    const message = code === "GMGN_UPSTREAM_TIMEOUT"
      ? "GMGN upstream request timed out."
      : code === "GMGN_RESPONSE_TOO_LARGE"
      ? "GMGN upstream response exceeded the configured byte limit."
      : "Unable to reach GMGN upstream. Raw transport and provider details are not exposed.";
    return jsonResponse({ ok: false, source: "gmgn", action, code, error: message }, 502);
  } finally {
    clearTimeout(timeout);
  }
}

if (import.meta.main) {
  Deno.serve(handleGmgnReadonlyRequest);
}
