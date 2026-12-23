import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { canUseDexPaprikaPriceForCrossCheck, compareDexPaprikaPrice, normalizeDexPaprikaToken } from "../_shared/dexpaprika.ts";
import { normalizeDexScreenerPair, scoreDexScreenerPair } from "../_shared/dexscreener.ts";
import { readBoundedText } from "../_shared/bounded-response.ts";
import { aggregateLargestOwners, rawAmount, transactionTokenDelta } from "../_shared/helius.ts";
import { assertHeliusHttpOk } from "../_shared/helius-http.ts";
import { compareGeckoTerminalPrice } from "../_shared/geckoterminal.ts";
import { normalizeGeckoFallback } from "../_shared/geckoterminal-fallback.ts";
import { normalizeGeckoNewPoolCandidates } from "../_shared/geckoterminal-discovery.ts";
import { heliusErrorCode, isHeliusAccessBlocked, providerErrorCode } from "../_shared/provider-errors.ts";
import { deriveIngestionRunStatus } from "../_shared/ingestion-status.ts";
import { mergeDiscoveryCandidates } from "../_shared/discovery-candidates.ts";

type JsonObject = Record<string, unknown>;
const PROJECT_URL = Deno.env.get("SUPABASE_URL") ?? "";
const PUBLISHABLE_KEY = "sb_publishable_1nlkyQua7GDsDRTiCGlkjg_4f6gQpgP";
const DEX_BASE = "https://api.dexscreener.com";
const PAPRIKA_BASE = "https://api.dexpaprika.com";
const GECKO_BASE = "https://api.geckoterminal.com/api/v2";
const MAX_CROSSCHECK_CANDIDATES = 2;
const HELIUS_BASE = "https://mainnet.helius-rpc.com/";
const MAX_CANDIDATES = 12;
const MAX_HOLDER_WALLETS_PER_TOKEN = 3;
const MAX_WALLET_TRANSACTIONS = 50;
const MAX_RECORD_BYTES = 4_096;
const MAX_RESPONSE_BYTES = 1_500_000;
const SOURCE_RETENTION_DAYS = 14;
const RUN_RETENTION_DAYS = 90;
const PROVIDER_GAP_MS = 550;

function asObject(value: unknown): JsonObject | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}
function toNumber(value: unknown): number {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
function numberOrNull(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}
function getServiceKey(): string | null {
  const secretSet = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (secretSet) {
    try {
      const parsed = JSON.parse(secretSet) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy role-JWT fallback */ }
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? null;
}
function serviceHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const key = getServiceKey();
  if (!key) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const headers: Record<string, string> = { apikey: key, "Content-Type": "application/json", ...extra };
  if (key.startsWith("eyJ")) headers.Authorization = "Bearer " + key;
  return headers;
}
function constantTimeEqual(left: string, right: string): boolean {
  const a = new TextEncoder().encode(left);
  const b = new TextEncoder().encode(right);
  let difference = a.length ^ b.length;
  const size = Math.max(a.length, b.length);
  for (let index = 0; index < size; index += 1) difference |= (a[index] ?? 0) ^ (b[index] ?? 0);
  return difference === 0;
}
async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest)).map((byte) => byte.toString(16).padStart(2, "0")).join("");
}
async function rpcService(
  name: "izi_get_helius_ingest_cron_token" | "izi_get_project_izi_owner_id" | "izi_get_helius_api_key",
  body: JsonObject = {},
): Promise<unknown> {
  if (!PROJECT_URL) throw new Error("SERVER_CONFIGURATION_UNAVAILABLE");
  const response = await fetch(PROJECT_URL + "/rest/v1/rpc/" + name, {
    method: "POST",
    headers: serviceHeaders(),
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("INTERNAL_RPC_FAILED_" + response.status);
  if (response.status === 204) return null;
  return await response.json();
}
async function resolveSessionOwner(req: Request): Promise<string | null> {
  const authorization = req.headers.get("authorization") ?? "";
  const match = authorization.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i);
  if (!match || !PROJECT_URL) return null;
  const response = await fetch(PROJECT_URL + "/auth/v1/user", {
    method: "GET",
    headers: { apikey: PUBLISHABLE_KEY, Authorization: "Bearer " + match[1] },
  });
  if (!response.ok) return null;
  const user = await response.json() as JsonObject;
  const app = asObject(user.app_metadata) ?? {};
  const meta = asObject(user.user_metadata) ?? {};
  if (app.project_role !== "izi_owner_console" || meta.workspace !== "PROJECT-IZI") return null;
  return typeof user.id === "string" ? user.id : null;
}
async function insertRows(
  table: "izi_ingestion_runs" | "izi_onchain_snapshots",
  rows: JsonObject[],
  onConflict: string,
): Promise<void> {
  if (rows.length === 0) return;
  const response = await fetch(
    PROJECT_URL + "/rest/v1/" + table + "?on_conflict=" + encodeURIComponent(onConflict),
    {
      method: "POST",
      headers: serviceHeaders({ Prefer: "resolution=ignore-duplicates,return=minimal" }),
      body: JSON.stringify(rows),
    },
  );
  if (!response.ok) throw new Error("DATABASE_INSERT_FAILED_" + table + "_" + response.status);
}
async function deleteExpired(
  table: "izi_ingestion_runs" | "izi_onchain_snapshots",
  ownerId: string,
  cutoff: string,
  column: "started_at" | "captured_at",
): Promise<void> {
  const query = new URLSearchParams({ owner_id: "eq." + ownerId, [column]: "lt." + cutoff });
  const response = await fetch(PROJECT_URL + "/rest/v1/" + table + "?" + query, {
    method: "DELETE",
    headers: serviceHeaders({ Prefer: "return=minimal" }),
  });
  if (!response.ok) throw new Error("RETENTION_DELETE_FAILED_" + table + "_" + response.status);
}
async function cleanupExpired(ownerId: string): Promise<void> {
  const snapshotCutoff = new Date(Date.now() - SOURCE_RETENTION_DAYS * 86_400_000).toISOString();
  const runCutoff = new Date(Date.now() - RUN_RETENTION_DAYS * 86_400_000).toISOString();
  await deleteExpired("izi_onchain_snapshots", ownerId, snapshotCutoff, "captured_at");
  await deleteExpired("izi_ingestion_runs", ownerId, runCutoff, "started_at");
}
async function updateRun(ownerId: string, runId: string, patch: JsonObject): Promise<void> {
  const query = new URLSearchParams({ owner_id: "eq." + ownerId, run_id: "eq." + runId });
  const response = await fetch(PROJECT_URL + "/rest/v1/izi_ingestion_runs?" + query, {
    method: "PATCH",
    headers: serviceHeaders({ Prefer: "return=minimal" }),
    body: JSON.stringify(patch),
  });
  if (!response.ok) throw new Error("RUN_UPDATE_FAILED_" + response.status);
}
async function fetchJson(url: string, maxBytes = MAX_RESPONSE_BYTES, extraHeaders: Record<string, string> = {}): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8_000);
  try {
    const response = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json", ...extraHeaders },
      signal: controller.signal,
    });
    if (!response.ok) {
      // Preserve HTTP status (especially 402/429/5xx) without reading or
      // retaining an untrusted provider error body.
      try { await response.body?.cancel(); } catch { /* best-effort cancellation */ }
      throw new Error("UPSTREAM_HTTP_" + response.status);
    }
    const raw = await readBoundedText(response, maxBytes);
    try {
      return JSON.parse(raw);
    } catch {
      throw new Error("UPSTREAM_INVALID_JSON");
    }
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw new Error("UPSTREAM_TIMEOUT");
    throw error;
  } finally { clearTimeout(timer); }
}
async function postJson(url: string, body: JsonObject, maxBytes = MAX_RESPONSE_BYTES): Promise<JsonObject> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8_000);
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    // HTTP failures are classified before reading untrusted or potentially
    // non-JSON bodies. This guarantees 401/403/429 stop optional wallet calls.
    await assertHeliusHttpOk(response);
    let raw: string;
    try {
      raw = await readBoundedText(response, maxBytes);
    } catch (error) {
      if (error instanceof Error && error.message === "UPSTREAM_RESPONSE_TOO_LARGE") {
        throw new Error("HELIUS_RESPONSE_TOO_LARGE");
      }
      throw new Error("HELIUS_REQUEST_FAILED");
    }
    let payload: JsonObject;
    try {
      payload = asObject(JSON.parse(raw)) ?? {};
    } catch {
      throw new Error("HELIUS_INVALID_JSON");
    }
    if (payload.error) {
      const rpcError = asObject(payload.error) ?? {};
      const rawCode = rpcError.code;
      const safeCode = (typeof rawCode === "number" && Number.isInteger(rawCode) && Math.abs(rawCode) <= 99_999_999)
        ? String(rawCode)
        : "unknown";
      throw new Error("HELIUS_HTTP_" + response.status + "_RPC_" + safeCode);
    }
    const result = asObject(payload.result);
    if (!result) throw new Error("HELIUS_RESULT_MISSING");
    return result;
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw new Error("HELIUS_TIMEOUT");
    if (error instanceof Error && /^(HELIUS_|UPSTREAM_RESPONSE_TOO_LARGE)/.test(error.message)) throw error;
    throw new Error("HELIUS_REQUEST_FAILED");
  } finally { clearTimeout(timer); }
}
function profileCandidates(payload: unknown): JsonObject[] {
  if (!Array.isArray(payload)) return [];
  const unique = new Map<string, JsonObject>();
  for (const item of payload) {
    const record = asObject(item);
    if (!record || record.chainId !== "solana" || typeof record.tokenAddress !== "string") continue;
    const address = record.tokenAddress.trim();
    if (!address || address.length > 64) continue;
    const current = unique.get(address) ?? { token_address: address, discovery_sources: [] };
    const sources = Array.isArray(current.discovery_sources) ? current.discovery_sources as string[] : [];
    const source = String(record.__source ?? "profile");
    if (!sources.includes(source)) sources.push(source);
    unique.set(address, { token_address: address, discovery_sources: sources });
  }
  return Array.from(unique.values()).slice(0, MAX_CANDIDATES * 10);
}
function pairAddressForMint(pair: JsonObject, mint: string): boolean {
  const base = asObject(pair.baseToken) ?? {};
  const quote = asObject(pair.quoteToken) ?? {};
  return base.address === mint || quote.address === mint;
}
interface CandidateDiscoveryResult {
  candidates: JsonObject[];
  errors: string[];
}

async function discoverCandidates(): Promise<CandidateDiscoveryResult> {
  const [profileResult, boostResult, geckoNewPoolsResult] = await Promise.allSettled([
    fetchJson(DEX_BASE + "/token-profiles/latest/v1"),
    fetchJson(DEX_BASE + "/token-boosts/latest/v1"),
    fetchJson(
      GECKO_BASE + "/networks/solana/new_pools?include=base_token,quote_token,dex&page=1",
      1_200_000,
      { Accept: "application/json;version=20230203" },
    ),
  ]);
  const errors: string[] = [];
  const profilePayload = profileResult.status === "fulfilled" ? profileResult.value : null;
  const boostPayload = boostResult.status === "fulfilled" ? boostResult.value : null;
  const geckoNewPoolsPayload = geckoNewPoolsResult.status === "fulfilled" ? geckoNewPoolsResult.value : null;
  if (profileResult.status === "rejected") errors.push("token_profiles:" + providerErrorCode(profileResult.reason));
  else if (!Array.isArray(profilePayload)) errors.push("token_profiles:INVALID_RESPONSE_SCHEMA");
  if (boostResult.status === "rejected") errors.push("token_boosts:" + providerErrorCode(boostResult.reason));
  else if (!Array.isArray(boostPayload)) errors.push("token_boosts:INVALID_RESPONSE_SCHEMA");
  if (geckoNewPoolsResult.status === "rejected") errors.push("gecko_new_pools:" + providerErrorCode(geckoNewPoolsResult.reason));

  const profileRows = profileCandidates(
    Array.isArray(profilePayload) ? profilePayload.map((x) => ({ ...(asObject(x) ?? {}), __source: "profile" })) : [],
  );
  const boostRows = profileCandidates(
    Array.isArray(boostPayload) ? boostPayload.map((x) => ({ ...(asObject(x) ?? {}), __source: "boost" })) : [],
  );
  let geckoNewPoolRows: JsonObject[] = [];
  if (geckoNewPoolsResult.status === "fulfilled") {
    try {
      geckoNewPoolRows = normalizeGeckoNewPoolCandidates(geckoNewPoolsPayload, MAX_CANDIDATES * 10);
    } catch (error) {
      errors.push("gecko_new_pools:" + providerErrorCode(error));
    }
  }

  // Interleave three independent discovery sources so profiles cannot starve
  // boosts or newly indexed pools.
  const candidates = mergeDiscoveryCandidates(
    [profileRows, boostRows, geckoNewPoolRows],
    MAX_CANDIDATES,
  );
  if (!candidates.length) return { candidates: [], errors };

  const addresses = candidates.map((x) => String(x.token_address));
  let pairPayload: unknown;
  try {
    pairPayload = await fetchJson(
      DEX_BASE + "/tokens/v1/solana/" + addresses.map(encodeURIComponent).join(","),
      1_200_000,
    );
  } catch (error) {
    errors.push("token_pairs:" + providerErrorCode(error));
    return {
      candidates: candidates.map((candidate) => ({
        token_address: candidate.token_address,
        discovery_sources: candidate.discovery_sources,
        contract_security: "NOT_CHECKED",
        screening: { status: "INCOMPLETE", score: 0, reasons: ["PAIR_DATA_UNAVAILABLE"] },
        market: null,
      })),
      errors,
    };
  }

  if (!Array.isArray(pairPayload)) {
    errors.push("token_pairs:INVALID_RESPONSE_SCHEMA");
    return {
      candidates: candidates.map((candidate) => ({
        token_address: candidate.token_address,
        discovery_sources: candidate.discovery_sources,
        contract_security: "NOT_CHECKED",
        screening: { status: "INCOMPLETE", score: 0, reasons: ["PAIR_DATA_SCHEMA_INVALID"] },
        market: null,
      })),
      errors,
    };
  }
  const pairs = pairPayload.map(asObject).filter((x): x is JsonObject => !!x);
  const result: JsonObject[] = [];
  for (const candidate of candidates) {
    const mint = String(candidate.token_address);
    const candidatesPairs = pairs.filter((pair) => pairAddressForMint(pair, mint));
    candidatesPairs.sort((a, b) => toNumber(asObject(b.liquidity)?.usd) - toNumber(asObject(a.liquidity)?.usd));
    const pair = candidatesPairs[0];
    if (!pair) {
      result.push({
        token_address: mint,
        discovery_sources: candidate.discovery_sources,
        contract_security: "NOT_CHECKED",
        screening: { status: "INCOMPLETE", score: 0, reasons: ["NO_PAIR_DATA"] },
        market: null,
      });
      continue;
    }
    const market = normalizeDexScreenerPair(pair, mint);
    const screening = scoreDexScreenerPair(pair);
    result.push({
      token_address: mint,
      discovery_sources: candidate.discovery_sources,
      contract_security: "NOT_CHECKED",
      screening,
      market,
    });
  }
  result.sort((a, b) => toNumber(asObject(b.screening)?.score) - toNumber(asObject(a.screening)?.score));
  return { candidates: result, errors };
}
async function crossCheckWithDexPaprika(candidates: JsonObject[]): Promise<JsonObject[]> {
  const selected = candidates.slice(0, MAX_CROSSCHECK_CANDIDATES);
  const output: JsonObject[] = [];
  let lastRequestAt = 0;
  for (const candidate of selected) {
    const mint = String(candidate.token_address ?? "");
    if (!mint) continue;
    const waitMs = 1_250 - (Date.now() - lastRequestAt);
    if (lastRequestAt > 0 && waitMs > 0) await new Promise((resolve) => setTimeout(resolve, waitMs));
    lastRequestAt = Date.now();
    const market = asObject(candidate.market) ?? {};
    const dexscreenerPrice = numberOrNull(market.price_usd);
    try {
      const payload = await fetchJson(
        PAPRIKA_BASE + "/networks/solana/tokens/" + encodeURIComponent(mint),
        256_000,
      );
      const normalized = normalizeDexPaprikaToken(payload, mint);
      if (!canUseDexPaprikaPriceForCrossCheck(normalized)) {
        output.push({
          ...normalized,
          crosscheck_status: "PARTIAL_NO_KEYLESS_PRICE",
          fallback_reason: "DEXPAPRIKA_PRICE_NOT_AVAILABLE_KEYLESS",
        });
        throw new Error("DEXPAPRIKA_PRICE_NOT_AVAILABLE_KEYLESS");
      }
      output.push({
        ...normalized,
        crosscheck_status: "PRICE_AVAILABLE",
        dexscreener_reference: {
          dex_id: market.dex_id ?? null,
          pair_address: market.pair_address ?? null,
          price_usd: dexscreenerPrice,
          price_scope: "selected_highest_liquidity_pair",
        },
        price_comparison: compareDexPaprikaPrice(dexscreenerPrice, normalized.price_usd),
        scope_note: "DexPaprika token metrics aggregate token coverage; DexScreener reference is the selected highest-liquidity pair. Only price is compared numerically; liquidity and volume scopes may differ.",
      });
    } catch (paprikaError) {
      // Free GeckoTerminal is the independent keyless fallback when the shared-IP
      // DexPaprika quota or provider is unavailable. Limit is 2 fallback calls/run.
      const waitGecko = 1_250 - (Date.now() - lastRequestAt);
      if (lastRequestAt > 0 && waitGecko > 0) await new Promise((resolve) => setTimeout(resolve, waitGecko));
      lastRequestAt = Date.now();
      let payload: unknown;
      let geckoError: unknown = null;
      try {
        payload = await fetchJson(
          GECKO_BASE + "/networks/solana/tokens/" + encodeURIComponent(mint),
          256_000,
          { Accept: "application/json;version=20230203" },
        );
      } catch (error) {
        geckoError = error;
      }
      if (geckoError !== null) {
        output.push({
          token_address: mint,
          provider: "geckoterminal",
          verification_status: "UNAVAILABLE",
          missing_fields: ["price_usd", "fdv_usd", "total_reserve_usd", "volume_24h_usd"],
          fallback_reason: providerErrorCode(paprikaError),
          fallback_error: providerErrorCode(geckoError),
          evidence_policy: "No independent market data was received; never infer values from the primary provider.",
        });
        continue;
      }
      // Keep malformed 200 responses isolated to this token; later candidates
      // must still receive their bounded fallback attempt.
      const normalized = normalizeGeckoFallback(payload, mint, providerErrorCode(paprikaError));
      output.push({
        ...normalized,
        dexscreener_reference: {
          dex_id: market.dex_id ?? null,
          pair_address: market.pair_address ?? null,
          price_usd: dexscreenerPrice,
          price_scope: "selected_highest_liquidity_pair",
        },
        price_comparison: compareGeckoTerminalPrice(
          dexscreenerPrice,
          numberOrNull(normalized.price_usd),
        ),
        scope_note: "GeckoTerminal token-level reserve/volume may cover multiple pools; DexScreener reference is one selected pair. Only price is compared numerically.",
      });
    }
  }
  return output;
}
async function heliusRpc(apiKey: string, method: string, params: unknown): Promise<JsonObject> {
  return await postJson(
    HELIUS_BASE + "?api-key=" + encodeURIComponent(apiKey),
    { jsonrpc: "2.0", id: "izi", method, params: [params] } as JsonObject,
  );
}
async function heliusRpcArray(apiKey: string, method: string, params: unknown[]): Promise<JsonObject> {
  return await postJson(
    HELIUS_BASE + "?api-key=" + encodeURIComponent(apiKey),
    { jsonrpc: "2.0", id: "izi", method, params } as JsonObject,
  );
}
function transactionTime(tx: JsonObject): number | null {
  const time = toNumber(tx.blockTime);
  return time > 0 ? time : null;
}
async function insertSnapshots(
  ownerId: string,
  runId: string,
  provider: "dexscreener" | "dexpaprika" | "geckoterminal" | "helius" | "izi",
  dataset: "market_candidates" | "market_validation" | "largest_holders" | "wallet_activity" | "wallet_signals",
  records: JsonObject[],
  observedAt: number,
  indexOffset = 0,
): Promise<number> {
  const rows: JsonObject[] = [];
  for (let index = 0; index < records.length; index += 1) {
    const record = records[index];
    const encoded = JSON.stringify(record);
    if (new TextEncoder().encode(encoded).length > MAX_RECORD_BYTES) {
      throw new Error("SOURCE_RECORD_TOO_LARGE_" + dataset);
    }
    const eventKey = await sha256Hex([ownerId, runId, provider, dataset, String(index + indexOffset), encoded].join("|"));
    rows.push({
      owner_id: ownerId,
      run_id: runId,
      event_key: eventKey,
      chain: "solana",
      provider,
      dataset,
      record_index: index + indexOffset,
      observed_at_epoch_s: observedAt,
      record_json: { source: provider, dataset, record },
    });
  }
  await insertRows("izi_onchain_snapshots", rows, "owner_id,event_key");
  return rows.length;
}
async function analyzeCandidate(
  apiKey: string,
  candidate: JsonObject,
  tokenOffset: number,
  observedAt: number,
  throttle: () => Promise<void>,
): Promise<{ holders: JsonObject[]; wallets: JsonObject[]; summary: JsonObject }> {
  const mint = String(candidate.token_address ?? "");
  if (!mint) throw new Error("TOKEN_MINT_MISSING");

  await throttle();
  const largestResult = await heliusRpcArray(apiKey, "getTokenLargestAccounts", [mint, { commitment: "finalized" }]);
  const largest = Array.isArray(largestResult.value)
    ? largestResult.value.map(asObject).filter((x): x is JsonObject => !!x)
    : [];
  if (!largest.length) {
    return { holders: [], wallets: [], summary: { token_address: mint, status: "NO_HOLDER_ACCOUNTS" } };
  }

  await throttle();
  const largestWithAddress = largest.filter((row) =>
    typeof row.address === "string" && row.address.trim().length > 0
  );
  if (largestWithAddress.length === 0) {
    return { holders: [], wallets: [], summary: { token_address: mint, status: "NO_VALID_TOKEN_ACCOUNTS" } };
  }
  const accountAddresses = largestWithAddress.map((row) => String(row.address).trim());
  const multipleResult = await heliusRpcArray(apiKey, "getMultipleAccounts", [
    accountAddresses,
    { encoding: "jsonParsed", commitment: "finalized" },
  ]);
  const accountValues = Array.isArray(multipleResult.value) ? multipleResult.value : [];
  if (accountValues.length !== accountAddresses.length) {
    throw new Error("HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH");
  }

  const owners = aggregateLargestOwners(largestWithAddress, accountValues);
  await throttle();
  const supplyResult = await heliusRpcArray(apiKey, "getTokenSupply", [mint, { commitment: "finalized" }]);
  const supplyValue = asObject(supplyResult.value) ?? {};
  const supplyRaw = rawAmount(supplyValue.amount);
  const decimals = toNumber(supplyValue.decimals);

  const holderRows: JsonObject[] = owners.slice(0, 10).map((holder, index) => {
    const amount = rawAmount(holder.raw_amount);
    const percentage = supplyRaw > 0n
      ? Number(amount * 1_000_000n / supplyRaw) / 10_000
      : null;
    return {
      token_address: mint,
      owner: holder.owner,
      raw_amount: amount.toString(),
      token_accounts: holder.token_accounts,
      rank_in_largest_account_sample: index + 1,
      percentage_of_supply_in_largest_account_sample: percentage,
      mint_decimals: decimals,
      supply_observed_at: observedAt,
    };
  });

  const walletRows: JsonObject[] = [];
  const selectedOwners = owners.slice(0, MAX_HOLDER_WALLETS_PER_TOKEN);
  for (const holder of selectedOwners) {
    await throttle();
    const historyResult = await heliusRpcArray(apiKey, "getTransactionsForAddress", [
      String(holder.owner),
      {
        transactionDetails: "full",
        encoding: "jsonParsed",
        maxSupportedTransactionVersion: 1,
        sortOrder: "asc",
        commitment: "finalized",
        limit: MAX_WALLET_TRANSACTIONS,
        filters: {
          status: "succeeded",
          tokenAccounts: "balanceChanged",
          tokenTransfer: { mint },
        },
      },
    ]);
    const transactions = Array.isArray(historyResult.data)
      ? historyResult.data.map(asObject).filter((x): x is JsonObject => !!x)
      : [];
    const effective = transactions
      .map((tx) => ({ tx, delta: transactionTokenDelta(tx, String(holder.owner), mint) }))
      .filter((item) => item.delta !== 0n);
    const firstBuy = effective.find((item) => item.delta > 0n);
    const last = effective.length ? effective[effective.length - 1] : null;
    const market = asObject(candidate.market) ?? {};
    const pairCreatedAt = Math.floor(toNumber(market.pair_created_at_ms) / 1000);
    const firstBuyTime = firstBuy ? transactionTime(firstBuy.tx) : null;
    const secondsAfterPool = firstBuyTime !== null && pairCreatedAt > 0
      ? firstBuyTime - pairCreatedAt
      : null;
    const buys = effective.filter((item) => item.delta > 0n).length;
    const sells = effective.filter((item) => item.delta < 0n).length;
    const netDelta = effective.reduce((sum, item) => sum + item.delta, 0n);
    const candidateTags: string[] = [];
    if (secondsAfterPool !== null && secondsAfterPool >= 0 && secondsAfterPool <= 120) {
      candidateTags.push("early_entry_candidate");
    }
    if (buys >= 2 && netDelta > 0n) candidateTags.push("repeat_accumulator_candidate");
    const signature = (tx: JsonObject): string => {
      const transaction = asObject(tx.transaction) ?? {};
      const signatures = Array.isArray(transaction.signatures) ? transaction.signatures : [];
      return String(signatures[0] ?? tx.signature ?? "");
    };
    walletRows.push({
      token_address: mint,
      wallet: holder.owner,
      first_observed_buy_time: firstBuyTime,
      first_observed_buy_slot: firstBuy ? toNumber(firstBuy.tx.slot) : null,
      seconds_after_pool_creation: secondsAfterPool,
      positive_token_transactions_in_sample: buys,
      negative_token_transactions_in_sample: sells,
      net_raw_token_delta_in_sample: netDelta.toString(),
      transactions_returned: transactions.length,
      returned_window_first_time: transactions.length ? transactionTime(transactions[0]) : null,
      returned_window_last_time: transactions.length ? transactionTime(transactions[transactions.length - 1]) : null,
      evidence_signatures: transactions.slice(0, 10).map(signature).filter(Boolean),
      candidate_tags: candidateTags,
      analysis_policy: "IZI-derived heuristic; not a GMGN classification or verified profit record",
    });
  }

  const slots = new Map<number, number>();
  for (const wallet of walletRows) {
    const slot = toNumber(wallet.first_observed_buy_slot);
    if (slot > 0) slots.set(slot, (slots.get(slot) ?? 0) + 1);
  }
  const clusters = Array.from(slots.entries())
    .filter(([, count]) => count >= 2)
    .map(([slot, walletCount]) => ({ slot, sampled_wallets: walletCount }));
  for (const wallet of walletRows) {
    const slot = toNumber(wallet.first_observed_buy_slot);
    if (clusters.some((cluster) => cluster.slot === slot)) {
      const tags = wallet.candidate_tags as string[];
      if (!tags.includes("same_slot_entry_cluster_candidate")) tags.push("same_slot_entry_cluster_candidate");
    }
  }

  const summary: JsonObject = {
    token_address: mint,
    largest_accounts_returned: largest.length,
    distinct_owners_in_largest_account_sample: owners.length,
    holder_wallets_profiled: walletRows.length,
    same_slot_entry_clusters: clusters,
    label_policy: "IZI-derived indicators only; not GMGN labels",
    caveats: [
      "Largest-account endpoint is a sample, not a complete holder census",
      "Wallet activity covers only the first returned chronological sample up to the configured limit",
      "Same-slot entries are a coordination candidate, not proof of bundling",
    ],
  };
  return { holders: holderRows, wallets: walletRows, summary: { ...summary, index_offset: tokenOffset } };
}
function corsHeaders(origin: string | null): Record<string, string> {
  const headers: Record<string, string> = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  };
  if (origin === "null" || origin === "https://uwbcujjekbxtieockjyd.supabase.co") {
    headers["Access-Control-Allow-Origin"] = origin;
    headers["Access-Control-Allow-Headers"] = "authorization, apikey, content-type, x-izi-cron-token";
    headers["Access-Control-Allow-Methods"] = "POST, OPTIONS";
    headers.Vary = "Origin";
  }
  return headers;
}
function jsonResponse(body: JsonObject, status: number, origin: string | null): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders(origin), "Content-Type": "application/json; charset=utf-8" },
  });
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin");
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
  if (req.method !== "POST") return jsonResponse({ ok: false, code: "POST_REQUIRED" }, 405, origin);
  if (origin && origin !== "null" && origin !== "https://uwbcujjekbxtieockjyd.supabase.co") {
    return jsonResponse({ ok: false, code: "ORIGIN_NOT_ALLOWED" }, 403, origin);
  }
  const contentLength = Number(req.headers.get("content-length") ?? "0");
  if (Number.isFinite(contentLength) && contentLength > 4096) {
    return jsonResponse({ ok: false, code: "REQUEST_TOO_LARGE" }, 413, origin);
  }

  let ownerId = "";
  const suppliedCronToken = req.headers.get("x-izi-cron-token") ?? "";
  if (suppliedCronToken.length >= 32) {
    let expectedToken = "";
    try { expectedToken = String(await rpcService("izi_get_helius_ingest_cron_token") ?? ""); }
    catch { return jsonResponse({ ok: false, code: "CRON_TOKEN_LOOKUP_FAILED" }, 503, origin); }
    if (expectedToken && constantTimeEqual(suppliedCronToken, expectedToken)) {
      try { ownerId = String(await rpcService("izi_get_project_izi_owner_id") ?? ""); }
      catch { return jsonResponse({ ok: false, code: "OWNER_LOOKUP_FAILED" }, 503, origin); }
    }
  }

  if (!ownerId) {
    const sessionOwner = await resolveSessionOwner(req);
    if (!sessionOwner) return jsonResponse({ ok: false, code: "OWNER_SESSION_REQUIRED" }, 401, origin);
    try { ownerId = String(await rpcService("izi_get_project_izi_owner_id") ?? ""); }
    catch { return jsonResponse({ ok: false, code: "OWNER_LOOKUP_FAILED" }, 503, origin); }
    if (sessionOwner !== ownerId) return jsonResponse({ ok: false, code: "PROJECT_IZI_OWNER_REQUIRED" }, 403, origin);
  }
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(ownerId)) {
    return jsonResponse({ ok: false, code: "PROJECT_OWNER_NOT_UNIQUE" }, 503, origin);
  }

  try { await cleanupExpired(ownerId); }
  catch { return jsonResponse({ ok: false, code: "RETENTION_CLEANUP_FAILED" }, 503, origin); }

  const runId = crypto.randomUUID();
  const startedAt = new Date().toISOString();
  const observedAt = Math.floor(Date.now() / 1000);
  try {
    await insertRows("izi_ingestion_runs", [{
      owner_id: ownerId,
      run_id: runId,
      started_at: startedAt,
      status: "running",
      result_json: { source: "izi_free_pipeline", interval: "30m" },
    }], "owner_id,run_id");
  } catch { return jsonResponse({ ok: false, code: "RUN_CREATE_FAILED" }, 502, origin); }

  const results: JsonObject[] = [];
  let candidates: JsonObject[] = [];
  try {
    const discovery = await discoverCandidates();
    candidates = discovery.candidates;
    const stored = await insertSnapshots(
      ownerId, runId, "dexscreener", "market_candidates", candidates, observedAt,
    );
    const geckoNewPoolCandidates = candidates.filter((candidate) => {
      const sources = Array.isArray(candidate.discovery_sources) ? candidate.discovery_sources : [];
      return sources.includes("geckoterminal_new_pool");
    });
    const geckoEvidenceRows = geckoNewPoolCandidates.map((candidate) => ({
      token_address: candidate.token_address,
      discovery_sources: ["geckoterminal_new_pool"],
      discovery_evidence: candidate.discovery_evidence ?? [],
    }));
    const geckoEvidenceStored = await insertSnapshots(
      ownerId, runId, "geckoterminal", "market_candidates", geckoEvidenceRows, observedAt, 100,
    );
    const dexDiscoveryErrors = discovery.errors.filter((error) => !error.startsWith("gecko_new_pools:"));
    const geckoDiscoveryErrors = discovery.errors.filter((error) => error.startsWith("gecko_new_pools:"));
    results.push({
      dataset: "market_candidates",
      provider: "dexscreener",
      ok: dexDiscoveryErrors.length === 0,
      status: dexDiscoveryErrors.length > 0 ? "partial" : "succeeded",
      rows: stored,
      errors: dexDiscoveryErrors,
    });
    results.push({
      dataset: "new_pool_discovery",
      provider: "geckoterminal",
      ok: geckoDiscoveryErrors.length === 0,
      status: geckoDiscoveryErrors.length > 0 ? "partial" : "succeeded",
      rows: geckoEvidenceStored,
      errors: geckoDiscoveryErrors,
    });
  } catch (error) {
    results.push({
      dataset: "market_candidates",
      provider: "dexscreener",
      ok: false,
      error_code: providerErrorCode(error),
    });
  }

  const crossCheckCandidates = candidates
    .filter((candidate) => String(candidate.token_address ?? "").length > 20)
    .slice(0, MAX_CROSSCHECK_CANDIDATES);
  if (crossCheckCandidates.length === 0) {
    results.push({
      dataset: "market_validation",
      provider: "dexpaprika",
      ok: true,
      status: "skipped_no_candidates",
      attempted: 0,
      rows: 0,
      note: "No valid market candidate address was available; DexPaprika and GeckoTerminal were not called.",
    });
  } else try {
    const validations = await crossCheckWithDexPaprika(crossCheckCandidates);
    const paprikaRows = validations.filter((row) => row.provider === "dexpaprika");
    const geckoRows = validations.filter((row) => row.provider === "geckoterminal");
    const paprikaCount = await insertSnapshots(
      ownerId, runId, "dexpaprika", "market_validation", paprikaRows, observedAt,
    );
    const comparablePaprikaRows = paprikaRows.filter((row) =>
      typeof row.price_usd === "number" && Number.isFinite(row.price_usd) && row.price_usd > 0
    );
    // The schema's unique key is (owner_id, run_id, dataset, record_index).
    // Reserve indices 0-1 for DexPaprika and 2-3 for GeckoTerminal so mixed
    // primary/fallback results cannot collide inside one ingestion run.
    const geckoCount = await insertSnapshots(
      ownerId, runId, "geckoterminal", "market_validation", geckoRows, observedAt,
      MAX_CROSSCHECK_CANDIDATES,
    );
    results.push({
      dataset: "market_validation",
      provider: "dexpaprika",
      ok: comparablePaprikaRows.length === crossCheckCandidates.length,
      status: geckoRows.length > 0
        ? (paprikaRows.length > 0 ? "partial_fallback_used" : "fallback_used")
        : "succeeded",
      attempted: crossCheckCandidates.length,
      rows: paprikaCount,
      fallback_rows: geckoCount,
      failed_primary: Math.max(0, crossCheckCandidates.length - comparablePaprikaRows.length),
      note: "Primary keyless cross-check only; fallback results are separately attributed to GeckoTerminal.",
    });
    if (geckoCount > 0) results.push({
      dataset: "market_validation_fallback",
      provider: "geckoterminal",
      ok: geckoRows.every((row) => !("fallback_error" in row)),
      rows: geckoCount,
      failed_fallbacks: geckoRows.filter((row) => "fallback_error" in row).length,
      note: "Public keyless fallback used for candidates whose DexPaprika lookup failed",
    });
  } catch (error) {
    results.push({
      dataset: "market_validation",
      provider: "dexpaprika",
      ok: false,
      error_code: providerErrorCode(error),
    });
  }

  let heliusKey = "";
  try { heliusKey = String(await rpcService("izi_get_helius_api_key", { p_owner_id: ownerId }) ?? ""); }
  catch {
    results.push({ dataset: "helius_key", provider: "helius", ok: false, error_code: "HELIUS_VAULT_READ_FAILED" });
  }

  if (!heliusKey) {
    results.push({
      dataset: "wallet_analysis",
      provider: "helius",
      ok: true,
      status: "awaiting_free_helius_key",
      note: "DEX Screener market discovery remains available without this optional key",
    });
  } else if (candidates.length > 0) {
    const eligible = candidates
      .filter((candidate) => asObject(candidate.screening)?.status === "WATCH")
      .slice(0, 2);
    if (eligible.length === 0) {
      results.push({ dataset: "wallet_analysis", provider: "helius", ok: true, status: "no_eligible_watch_candidates" });
    }
    let lastHeliusAt = 0;
    let heliusAccessBlocked = false;
    const throttle = async () => {
      const delay = PROVIDER_GAP_MS - (Date.now() - lastHeliusAt);
      if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
      lastHeliusAt = Date.now();
    };
    for (let candidateIndex = 0; candidateIndex < eligible.length; candidateIndex += 1) {
      const candidate = eligible[candidateIndex];
      try {
        const analysis = await analyzeCandidate(
          heliusKey, candidate, candidateIndex * 100, observedAt, throttle,
        );
        const holderCount = await insertSnapshots(
          ownerId, runId, "helius", "largest_holders", analysis.holders, observedAt, candidateIndex * 100,
        );
        const walletCount = await insertSnapshots(
          ownerId, runId, "helius", "wallet_activity", analysis.wallets, observedAt, candidateIndex * 100,
        );
        const summaryCount = await insertSnapshots(
          ownerId, runId, "izi", "wallet_signals", [analysis.summary], observedAt, candidateIndex,
        );
        results.push({
          dataset: "wallet_analysis",
          provider: "helius",
          token_address: candidate.token_address,
          ok: true,
          holders: holderCount,
          wallets: walletCount,
          summaries: summaryCount,
        });
      } catch (error) {
        results.push({
          dataset: "wallet_analysis",
          provider: "helius",
          token_address: candidate.token_address,
          ok: false,
          error_code: heliusErrorCode(error),
        });
        if (isHeliusAccessBlocked(error)) {
          heliusAccessBlocked = true;
          break;
        }
      }
    }
    if (heliusAccessBlocked) {
      results.push({ dataset: "wallet_analysis", provider: "helius", ok: false, status: "STOPPED_AFTER_PROVIDER_REJECTION" });
    }
  } else {
    results.push({ dataset: "wallet_analysis", provider: "helius", ok: true, status: "no_eligible_market_candidates" });
  }

  const failures = results.filter((result) => result.ok === false).length;
  const successes = results.filter((result) => result.ok === true).length;
  const marketDiscovery = results.find((result) => result.dataset === "market_candidates");
  const status = deriveIngestionRunStatus({
    marketDiscoveryOk: marketDiscovery?.ok === true,
    candidatesFound: candidates.length,
    failedDatasets: failures,
    successfulDatasets: successes,
  });
  try {
    await updateRun(ownerId, runId, {
      finished_at: new Date().toISOString(),
      status,
      result_json: {
        source: "izi_free_pipeline",
        providers: heliusKey ? ["dexscreener", "dexpaprika", "geckoterminal", "helius"] : ["dexscreener", "dexpaprika", "geckoterminal"],
        schedule: "30m",
        wallet_layer: heliusKey ? "enabled" : "waiting_for_free_helius_key",
        candidates_found: candidates.length,
        successes,
        failures,
        datasets: results,
      },
    });
  } catch {
    return jsonResponse({ ok: false, code: "RUN_FINALIZE_FAILED", run_id: runId, datasets: results }, 502, origin);
  }

  return jsonResponse({
    ok: status !== "failed",
    status,
    run_id: runId,
    data_mode: heliusKey ? "dexscreener_plus_dexpaprika_plus_geckoterminal_plus_helius" : "dexscreener_plus_dexpaprika_plus_geckoterminal",
    label_mode: "izi_derived_not_gmgn",
    candidates_found: candidates.length,
    datasets: results,
  }, status === "failed" ? 502 : 200, origin);
});
