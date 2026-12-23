import "jsr:@supabase/functions-js/edge-runtime.d.ts";

type JsonObject = Record<string, unknown>;

const GMGN_BASE = "https://openapi.gmgn.ai";
const PROJECT_URL = Deno.env.get("SUPABASE_URL") ?? "";
const DATASETS = [
  { name: "smartmoney", path: "/v1/user/smartmoney" },
  { name: "kol", path: "/v1/user/kol" },
  { name: "market_rank", path: "/v1/market/rank" },
] as const;
const CHAIN = "sol";
const MAX_RECORDS = 12;
const MAX_HOLDER_CANDIDATES = 2;
const TAGGED_HOLDER_LIMIT = 3;
const WALLET_TAGS = ["smart_degen", "renowned", "sniper", "rat_trader", "bundler"] as const;
const MIN_REQUEST_GAP_MS = 1_250;
const SOURCE_RETENTION_DAYS = 14;
const RUN_RETENTION_DAYS = 90;
const MAX_RECORD_BYTES = 4_096;

function asObject(value: unknown): JsonObject | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}

function getServiceKey(): string | null {
  const secretSet = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (secretSet) {
    try {
      const parsed = JSON.parse(secretSet) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy fallback below */ }
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? null;
}

function constantTimeEqual(left: string, right: string): boolean {
  const a = new TextEncoder().encode(left);
  const b = new TextEncoder().encode(right);
  let difference = a.length ^ b.length;
  const size = Math.max(a.length, b.length);
  for (let index = 0; index < size; index += 1) {
    difference |= (a[index] ?? 0) ^ (b[index] ?? 0);
  }
  return difference === 0;
}

function serviceHeaders(): Record<string, string> {
  const serviceKey = getServiceKey();
  if (!serviceKey) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const headers: Record<string, string> = {
    apikey: serviceKey,
    "Content-Type": "application/json",
  };
  // Modern sb_secret keys are opaque and must be sent on apikey only.
  // Legacy service_role JWTs additionally support the Bearer header.
  if (serviceKey.startsWith("eyJ")) headers.Authorization = "Bearer " + serviceKey;
  return headers;
}

async function callServiceRpc(
  name: "izi_get_gmgn_ingest_cron_token" | "izi_get_project_izi_owner_id" | "izi_get_gmgn_api_key",
  body: JsonObject = {},
): Promise<unknown> {
  if (!PROJECT_URL || !getServiceKey()) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const response = await fetch(PROJECT_URL + "/rest/v1/rpc/" + name, {
    method: "POST",
    headers: serviceHeaders(),
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("INTERNAL_VAULT_RPC_FAILED_" + response.status);
  if (response.status === 204) return null;
  return await response.json();
}

async function restWrite(
  table: "gmgn_ingestion_runs" | "gmgn_source_snapshots",
  rows: JsonObject[],
  onConflict = "owner_id,event_key",
): Promise<void> {
  if (rows.length === 0) return;
  const serviceKey = getServiceKey();
  if (!PROJECT_URL || !serviceKey) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const response = await fetch(
    PROJECT_URL + "/rest/v1/" + table + "?on_conflict=" + encodeURIComponent(onConflict),
    {
      method: "POST",
      headers: { ...serviceHeaders(), Prefer: "resolution=ignore-duplicates,return=minimal" },
      body: JSON.stringify(rows),
    },
  );
  if (!response.ok) throw new Error("DATABASE_WRITE_FAILED_" + table + "_" + response.status);
}

async function restDelete(
  table: "gmgn_ingestion_runs" | "gmgn_source_snapshots",
  ownerId: string,
  cutoff: string,
  cutoffColumn: "received_at" | "started_at",
): Promise<void> {
  const serviceKey = getServiceKey();
  if (!PROJECT_URL || !serviceKey) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const query = new URLSearchParams({
    owner_id: "eq." + ownerId,
    [cutoffColumn]: "lt." + cutoff,
  });
  const response = await fetch(PROJECT_URL + "/rest/v1/" + table + "?" + query.toString(), {
    method: "DELETE",
    headers: { ...serviceHeaders(), Prefer: "return=minimal" },
  });
  if (!response.ok) throw new Error("DATABASE_RETENTION_DELETE_FAILED_" + table + "_" + response.status);
}

async function cleanupExpiredData(ownerId: string): Promise<void> {
  const sourceCutoff = new Date(Date.now() - SOURCE_RETENTION_DAYS * 24 * 60 * 60 * 1000).toISOString();
  const runCutoff = new Date(Date.now() - RUN_RETENTION_DAYS * 24 * 60 * 60 * 1000).toISOString();
  await restDelete("gmgn_source_snapshots", ownerId, sourceCutoff, "received_at");
  await restDelete("gmgn_ingestion_runs", ownerId, runCutoff, "started_at");
}

async function updateRun(
  ownerId: string,
  runId: string,
  patch: JsonObject,
): Promise<void> {
  const serviceKey = getServiceKey();
  if (!PROJECT_URL || !serviceKey) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const query = new URLSearchParams({
    owner_id: "eq." + ownerId,
    run_id: "eq." + runId,
  });
  const response = await fetch(PROJECT_URL + "/rest/v1/gmgn_ingestion_runs?" + query, {
    method: "PATCH",
    headers: { ...serviceHeaders(), Prefer: "return=minimal" },
    body: JSON.stringify(patch),
  });
  if (!response.ok) throw new Error("DATABASE_RUN_UPDATE_FAILED_" + response.status);
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest)).map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function rowsFromData(data: unknown): JsonObject[] {
  if (Array.isArray(data)) return data.map(asObject).filter((row): row is JsonObject => !!row).slice(0, MAX_RECORDS);
  const object = asObject(data);
  if (!object) return [];
  for (const key of ["list", "rank", "data", "tokens", "wallets"]) {
    if (Array.isArray(object[key])) {
      return (object[key] as unknown[]).map(asObject).filter((row): row is JsonObject => !!row).slice(0, MAX_RECORDS);
    }
  }
  const nestedData = asObject(object.data);
  if (nestedData) {
    for (const key of ["list", "rank", "tokens", "wallets"]) {
      if (Array.isArray(nestedData[key])) {
        return (nestedData[key] as unknown[]).map(asObject).filter((row): row is JsonObject => !!row).slice(0, MAX_RECORDS);
      }
    }
  }
  return [object];
}

async function gmgnGet(path: string, apiKey: string, extra: JsonObject = {}): Promise<unknown> {
  const timestamp = Math.floor(Date.now() / 1000);
  const query = new URLSearchParams();
  query.set("chain", CHAIN);
  query.set("limit", String(extra.limit ?? MAX_RECORDS));
  for (const [key, value] of Object.entries(extra)) {
    if (value !== undefined && value !== null) query.set(key, String(value));
  }
  if (path === "/v1/market/rank") {
    query.set("interval", "1h");
    query.set("order_by", "volume");
    query.set("direction", "desc");
    query.append("filters", "not_wash_trading");
  }
  query.set("timestamp", String(timestamp));
  query.set("client_id", crypto.randomUUID());

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8_000);
  try {
    const response = await fetch(GMGN_BASE + path + "?" + query.toString(), {
      method: "GET",
      headers: {
        "X-APIKEY": apiKey,
        "Content-Type": "application/json",
        "User-Agent": "PROJECT-IZI-Supabase-Ingest/1.0",
      },
      signal: controller.signal,
    });
    const raw = await response.text();
    if (raw.length > 2_000_000) throw new Error("GMGN_RESPONSE_TOO_LARGE");
    let envelope: JsonObject | null = null;
    try { envelope = asObject(JSON.parse(raw)); } catch { envelope = null; }
    const upstreamCode = String(envelope?.code ?? envelope?.error ?? "unknown");
    const reset = envelope?.reset_at ?? response.headers.get("X-RateLimit-Reset") ?? "unknown";
    const upstreamIpBlocked = upstreamCode.includes("AUTH_IP") ||
      upstreamCode.includes("IP_BLOCKED") || upstreamCode.includes("WHITELIST");
    const upstreamKeyInvalid = upstreamCode === "AUTH_KEY_INVALID";
    if (!response.ok || ["401", "403", "429"].includes(upstreamCode) ||
        upstreamCode.includes("RATE_LIMIT_") || upstreamIpBlocked || upstreamKeyInvalid) {
      const status = !response.ok ? response.status :
        upstreamIpBlocked ? "403" :
        upstreamKeyInvalid ? "401" :
        (["401", "403", "429"].includes(upstreamCode) ? upstreamCode : "429");
      throw new Error("GMGN_HTTP_" + status + "_CODE_" + upstreamCode + "_RESET_" + String(reset));
    }
    if (!envelope || !(envelope.code === 0 || envelope.code === "0")) {
      throw new Error("GMGN_RESPONSE_NOT_SUCCESS_CODE_" + upstreamCode);
    }
    return envelope.data ?? {};
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw new Error("GMGN_UPSTREAM_TIMEOUT");
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

async function storeDataset(
  ownerId: string,
  runId: string,
  dataset: typeof DATASETS[number]["name"],
  data: unknown,
  observedAt: number,
): Promise<number> {
  const records = rowsFromData(data);
  const snapshots: JsonObject[] = [];

  for (let index = 0; index < records.length; index += 1) {
    const record = records[index];
    const serialized = JSON.stringify(record);
    if (new TextEncoder().encode(serialized).length > MAX_RECORD_BYTES) {
      throw new Error("GMGN_RECORD_TOO_LARGE_" + dataset);
    }
    const key = await sha256Hex([ownerId, runId, dataset, String(index), serialized].join("|"));
    snapshots.push({
      owner_id: ownerId,
      run_id: runId,
      event_key: key,
      chain: CHAIN,
      dataset,
      record_index: index,
      observed_at_epoch_s: observedAt,
      record_json: { source: "gmgn", dataset, record },
    });

  }

  await restWrite("gmgn_source_snapshots", snapshots);
  return snapshots.length;
}

async function storeTaggedHolders(
  ownerId: string,
  runId: string,
  token: string,
  tag: typeof WALLET_TAGS[number],
  data: unknown,
  observedAt: number,
  firstRecordIndex: number,
): Promise<number> {
  const records = rowsFromData(data)
    .filter((record) => Object.keys(record).length > 0)
    .slice(0, TAGGED_HOLDER_LIMIT);
  const rows: JsonObject[] = [];
  for (let index = 0; index < records.length; index += 1) {
    const record = records[index];
    const serialized = JSON.stringify(record);
    if (new TextEncoder().encode(serialized).length > MAX_RECORD_BYTES) {
      throw new Error("GMGN_HOLDER_RECORD_TOO_LARGE_" + tag);
    }
    const eventKey = await sha256Hex([
      ownerId, runId, token, tag, String(index), serialized,
    ].join("|"));
    rows.push({
      owner_id: ownerId,
      run_id: runId,
      event_key: eventKey,
      chain: CHAIN,
      dataset: "tagged_holders",
      record_index: firstRecordIndex + index,
      observed_at_epoch_s: observedAt,
      record_json: {
        source: "gmgn",
        dataset: "tagged_holders",
        token_address: token,
        wallet_tag: tag,
        record,
      },
    });
  }
  await restWrite("gmgn_source_snapshots", rows);
  return rows.length;
}

function json(body: JsonObject, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
  });
}

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return json({ ok: false, code: "POST_REQUIRED" }, 405);
  const contentLength = Number(req.headers.get("content-length") ?? "0");
  if (Number.isFinite(contentLength) && contentLength > 2048) return json({ ok: false, code: "REQUEST_TOO_LARGE" }, 413);

  const suppliedToken = req.headers.get("x-izi-cron-token") ?? "";
  if (suppliedToken.length < 32) return json({ ok: false, code: "UNAUTHORIZED_CRON_CALL" }, 401);

  let expectedToken: string;
  try {
    expectedToken = String(await callServiceRpc("izi_get_gmgn_ingest_cron_token") ?? "");
  } catch {
    return json({ ok: false, code: "CRON_SECRET_LOOKUP_FAILED" }, 503);
  }
  if (!expectedToken || !constantTimeEqual(suppliedToken, expectedToken)) {
    return json({ ok: false, code: "UNAUTHORIZED_CRON_CALL" }, 401);
  }

  let ownerId: string;
  try {
    ownerId = String(await callServiceRpc("izi_get_project_izi_owner_id") ?? "");
  } catch {
    return json({ ok: false, code: "PROJECT_OWNER_LOOKUP_FAILED" }, 503);
  }
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(ownerId)) {
    return json({ ok: false, code: "PROJECT_OWNER_NOT_UNIQUE" }, 503);
  }

  // Retention runs even while the GMGN key is absent or temporarily rejected.
  try {
    await cleanupExpiredData(ownerId);
  } catch {
    return json({ ok: false, code: "RETENTION_CLEANUP_FAILED" }, 503);
  }

  let apiKey: string;
  try {
    apiKey = String(await callServiceRpc("izi_get_gmgn_api_key", { p_owner_id: ownerId }) ?? "");
  } catch {
    return json({ ok: false, code: "GMGN_VAULT_READ_FAILED" }, 503);
  }
  if (apiKey.length < 16 || apiKey.length > 512) {
    return json({ ok: false, code: "GMGN_API_KEY_NOT_CONFIGURED" }, 503);
  }

  const runId = crypto.randomUUID();
  const startedAt = new Date().toISOString();
  const observedAt = Math.floor(Date.now() / 1000);
  const runKey = await sha256Hex([ownerId, runId, startedAt].join("|"));
  try {
    await restWrite("gmgn_ingestion_runs", [{
      owner_id: ownerId,
      run_id: runId,
      started_at: startedAt,
      status: "running",
      result_json: { source: "supabase_cron", chain: CHAIN, scheduled_interval: "30m" },
    }], "owner_id,run_id");
  } catch {
    return json({ ok: false, code: "INGESTION_RUN_CREATE_FAILED" }, 502);
  }

  const results: JsonObject[] = [];
  let lastRequestAt = 0;
  let upstreamBlocked = false;
  const marketRows: JsonObject[] = [];
  const queryGmgn = async (path: string, params: JsonObject = {}): Promise<unknown> => {
    const waitMs = Math.max(0, MIN_REQUEST_GAP_MS - (Date.now() - lastRequestAt));
    if (waitMs > 0) await new Promise((resolve) => setTimeout(resolve, waitMs));
    lastRequestAt = Date.now();
    try {
      return await gmgnGet(path, apiKey, params);
    } finally {
      lastRequestAt = Date.now();
    }
  };

  for (const dataset of DATASETS) {
    try {
      const data = await queryGmgn(dataset.path, dataset.name === "market_rank" ? { limit: MAX_RECORDS } : { limit: MAX_RECORDS });
      const rowCount = await storeDataset(ownerId, runId, dataset.name, data, observedAt);
      results.push({ dataset: dataset.name, ok: true, rows: rowCount });
      if (dataset.name === "market_rank") {
        marketRows.push(...rowsFromData(data));
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "UNKNOWN_INGESTION_ERROR";
      results.push({ dataset: dataset.name, ok: false, error_code: message.slice(0, 100) });
      if (message.includes("GMGN_HTTP_401") || message.includes("GMGN_HTTP_403") || message.includes("GMGN_HTTP_429")) {
        upstreamBlocked = true;
        break;
      }
    }
  }

  const candidates = new Set<string>();
  if (!upstreamBlocked && marketRows.length > 0) {
    for (const row of marketRows) {
      const nestedToken = asObject(row.token) ?? asObject(row.base_token) ?? {};
      const token = String(row.address ?? row.token_address ?? row.base_address ?? nestedToken.address ?? "");
      if (token) candidates.add(token);
      if (candidates.size >= MAX_HOLDER_CANDIDATES) break;
    }
  }

  if (!upstreamBlocked && candidates.size > 0) {
    let holderRecordIndex = 0;
    let stopTaggedQueries = false;
    for (const token of candidates) {
      for (const tag of WALLET_TAGS) {
        try {
          const data = await queryGmgn("/v1/market/token_top_holders", {
            address: token,
            tag,
            limit: TAGGED_HOLDER_LIMIT,
            order_by: "amount_percentage",
            direction: "desc",
          });
          const saved = await storeTaggedHolders(
            ownerId, runId, token, tag, data, observedAt, holderRecordIndex,
          );
          holderRecordIndex += saved;
          results.push({ dataset: "tagged_holders", token_address: token, tag, ok: true, rows: saved });
        } catch (error) {
          const message = error instanceof Error ? error.message : "UNKNOWN_HOLDER_QUERY_ERROR";
          results.push({ dataset: "tagged_holders", token_address: token, tag, ok: false, error_code: message.slice(0, 100) });
          if (message.includes("GMGN_HTTP_401") || message.includes("GMGN_HTTP_403") || message.includes("GMGN_HTTP_429")) {
            upstreamBlocked = true;
            stopTaggedQueries = true;
            break;
          }
        }
      }
      if (stopTaggedQueries) break;
    }
  }

  const successCount = results.filter((item) => item.ok === true).length;
  const expectedDatasets = DATASETS.length + (candidates.size * WALLET_TAGS.length);
  const successfulDatasets = results.filter((item) => item.ok === true).length;
  const status = successfulDatasets === expectedDatasets ? "succeeded" : successfulDatasets > 0 ? "partial" : "failed";
  try {
    await updateRun(ownerId, runId, {
      finished_at: new Date().toISOString(),
      status,
      result_json: {
        source: "gmgn",
        chain: CHAIN,
        run_key: runKey,
        observed_at_epoch_s: observedAt,
        datasets: results,
        success_count: successCount,
        failed_count: Math.max(0, expectedDatasets - successfulDatasets),
      },
    });
  } catch {
    return json({ ok: false, code: "INGESTION_RUN_FINALIZE_FAILED", run_id: runId, datasets: results }, 502);
  }

  return json({
    ok: status === "succeeded",
    status,
    run_id: runId,
    datasets: results,
    message: status === "succeeded" ? "GMGN read-only snapshots ingested." : "GMGN ingestion completed with dataset errors.",
  }, status === "succeeded" ? 200 : 502);
});
