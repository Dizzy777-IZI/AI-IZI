import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { canUseDexPaprikaPriceForCrossCheck, compareDexPaprikaPrice, normalizeDexPaprikaToken } from "../_shared/dexpaprika.ts";
import {
  incompleteDexScreenerScreening,
  isEligibleDexScreenerCandidate,
  normalizeDexScreenerPair,
  rankEligibleDexScreenerCandidates,
  scoreDexScreenerPair,
  selectDexScreenerBasePair,
  summarizeDexScreenerCandidates,
} from "../_shared/dexscreener.ts";
import { fetchBoundedText, readBoundedText } from "../_shared/bounded-response.ts";
import { isProjectIziOwnerUser } from "../_shared/owner-session.ts";
import { aggregateLargestOwners, hasMoreHeliusWalletHistory, rawAmount, safeSolanaSlot, safeTokenDecimals, safeUnixTimestampSeconds, transactionTokenDelta, walletSampleCandidateTags } from "../_shared/helius.ts";
import { requestHeliusJsonRpc } from "../_shared/helius-http.ts";
import { compareGeckoTerminalPrice } from "../_shared/geckoterminal.ts";
import { normalizeGeckoFallback } from "../_shared/geckoterminal-fallback.ts";
import { normalizeGeckoNewPoolCandidates } from "../_shared/geckoterminal-discovery.ts";
import { heliusFailureResult, isHeliusAccessBlocked, providerErrorCode } from "../_shared/provider-errors.ts";
import { deriveIngestionRunStatus } from "../_shared/ingestion-status.ts";
import { mergeDiscoveryCandidates } from "../_shared/discovery-candidates.ts";

import { resolveProjectRuntimeConfig } from "../_shared/project-runtime-config.ts";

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
const DEX_BASE = "https://api.dexscreener.com";
const PAPRIKA_BASE = "https://api.dexpaprika.com";
const GECKO_BASE = "https://api.geckoterminal.com/api/v2";
const MAX_CROSSCHECK_CANDIDATES = 2;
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
  const { response, text } = await fetchBoundedText(
    PROJECT_URL + "/rest/v1/rpc/" + name,
    {
      method: "POST",
      headers: serviceHeaders(),
      body: JSON.stringify(body),
    },
    65_536,
    "INTERNAL_RPC_RESPONSE_TOO_LARGE",
  );
  if (!response.ok) throw new Error("INTERNAL_RPC_FAILED_" + response.status);
  if (response.status === 204) return null;
  const raw = text;
  try { return JSON.parse(raw); } catch { throw new Error("INTERNAL_RPC_INVALID_JSON"); }
}
async function resolveSessionOwner(req: Request): Promise<string | null> {
  const authorization = req.headers.get("authorization") ?? "";
  const match = authorization.match(/^Bearer\s+([A-Za-z0-9._-]+)$/i);
  if (!match || !PROJECT_URL) return null;
  const { response, text } = await fetchBoundedText(
    PROJECT_URL + "/auth/v1/user",
    {
      method: "GET",
      headers: { apikey: PUBLISHABLE_KEY, Authorization: "Bearer " + match[1] },
    },
    32_768,
    "OWNER_SESSION_RESPONSE_TOO_LARGE",
  );
  if (!response.ok) return null;
  try {
    const user = asObject(JSON.parse(text));
    if (!user) return null;
    if (!isProjectIziOwnerUser(user)) return null;
    return user.id;
  } catch {
    return null;
  }
}
async function insertRows(
  table: "izi_ingestion_runs" | "izi_onchain_snapshots",
  rows: JsonObject[],
  onConflict: string,
): Promise<void> {
  if (rows.length === 0) return;
  const response = await fetchWithTimeout(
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
  const response = await fetchWithTimeout(PROJECT_URL + "/rest/v1/" + table + "?" + query, {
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
  const response = await fetchWithTimeout(PROJECT_URL + "/rest/v1/izi_ingestion_runs?" + query, {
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
        ...candidate,
        contract_security: "NOT_CHECKED",
        screening: incompleteDexScreenerScreening("PAIR_DATA_UNAVAILABLE"),
        market: null,
      })),
      errors,
    };
  }

  if (!Array.isArray(pairPayload)) {
    errors.push("token_pairs:INVALID_RESPONSE_SCHEMA");
    return {
      candidates: candidates.map((candidate) => ({
        ...candidate,
        contract_security: "NOT_CHECKED",
        screening: incompleteDexScreenerScreening("PAIR_DATA_SCHEMA_INVALID"),
        market: null,
      })),
      errors,
    };
  }
  const pairs = pairPayload.map(asObject).filter((x): x is JsonObject => !!x);
  const result: JsonObject[] = [];
  for (const candidate of candidates) {
    const mint = String(candidate.token_address);
    const pair = selectDexScreenerBasePair(pairs, mint);
    if (!pair) {
      result.push({
        ...candidate,
        contract_security: "NOT_CHECKED",
        screening: incompleteDexScreenerScreening("NO_BASE_TOKEN_PAIR_DATA"),
        market: null,
      });
      continue;
    }
    const market = normalizeDexScreenerPair(pair, mint);
    const screening = scoreDexScreenerPair(pair);
    result.push({
      ...candidate,
      contract_security: "NOT_CHECKED",
      screening,
      market,
    });
  }
  return { candidates: rankEligibleDexScreenerCandidates(result), errors };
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
  const result = await requestHeliusJsonRpc(apiKey,{jsonrpc:"2.0",id:"izi",method,params:[params]});
  const object = asObject(result);
  if (!object) throw new Error("HELIUS_RESULT_MISSING");
  return object;
}
async function heliusRpcArray(apiKey: string, method: string, params: unknown[]): Promise<JsonObject> {
  const result = await requestHeliusJsonRpc(apiKey,{jsonrpc:"2.0",id:"izi",method,params});
  const object = asObject(result);
  if (!object) throw new Error("HELIUS_RESULT_MISSING");
  return object;
}
function transactionTime(tx: JsonObject): number | null {
  return safeUnixTimestampSeconds(tx.blockTime);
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
  const decimals = safeTokenDecimals(supplyValue.decimals);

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
    const fetchWalletWindow = async (sortOrder: "asc" | "desc") => {
      await throttle();
      const historyResult = await heliusRpcArray(apiKey, "getTransactionsForAddress", [
        String(holder.owner),
        {
          transactionDetails: "full",
          encoding: "jsonParsed",
          maxSupportedTransactionVersion: 1,
          sortOrder,
          commitment: "finalized",
          limit: MAX_WALLET_TRANSACTIONS,
          filters: {
            status: "succeeded",
            tokenAccounts: "balanceChanged",
            tokenTransfer: { mint },
          },
        },
      ]);
      if (!Array.isArray(historyResult.data)) throw new Error("HELIUS_HISTORY_RESPONSE_SCHEMA_INVALID");
      const hasMore = hasMoreHeliusWalletHistory(historyResult.paginationToken);
      if (hasMore === null) throw new Error("HELIUS_HISTORY_PAGINATION_SCHEMA_INVALID");
      const transactions = historyResult.data.map(asObject).filter((x): x is JsonObject => !!x);
      const evaluated = transactions.map((tx) => ({
        tx, delta: transactionTokenDelta(tx, String(holder.owner), mint),
      }));
      const unusableMetadata = historyResult.data.length -
        evaluated.filter((item) => item.delta !== null).length;
      const effective = evaluated.filter(
        (item): item is { tx: JsonObject; delta: bigint } => item.delta !== null && item.delta !== 0n,
      );
      return { transactions, effective, unusableMetadata, returned: historyResult.data.length, hasMore, sortOrder };
    };

    // The oldest window anchors launch timing. Fetch a separate newest window only
    // when the oldest page reports more history; short histories are already complete.
    const historical = await fetchWalletWindow("asc");
    const recent = historical.hasMore ? await fetchWalletWindow("desc") : historical;
    const firstPositive = historical.effective.find((item) => item.delta > 0n);
    const market = asObject(candidate.market) ?? {};
    const pairCreatedAt = Math.floor(toNumber(market.pair_created_at_ms) / 1000);
    const firstPositiveTime = firstPositive ? transactionTime(firstPositive.tx) : null;
    const secondsAfterPool = firstPositiveTime !== null && pairCreatedAt > 0
      ? firstPositiveTime - pairCreatedAt
      : null;
    const recentPositiveChanges = recent.effective.filter((item) => item.delta > 0n).length;
    const recentNegativeChanges = recent.effective.filter((item) => item.delta < 0n).length;
    const recentNetDelta = recent.effective.reduce((sum, item) => sum + item.delta, 0n);
    const candidateTags = walletSampleCandidateTags(
      historical.unusableMetadata,
      recent.unusableMetadata,
      secondsAfterPool,
      recentPositiveChanges,
      recentNetDelta,
    );
    const signature = (tx: JsonObject): string => {
      const transaction = asObject(tx.transaction) ?? {};
      const signatures = Array.isArray(transaction.signatures) ? transaction.signatures : [];
      return String(signatures[0] ?? tx.signature ?? "");
    };
    walletRows.push({
      token_address: mint,
      wallet: holder.owner,
      first_observed_positive_balance_change_time: firstPositiveTime,
      first_observed_positive_balance_change_slot: firstPositive ? safeSolanaSlot(firstPositive.tx.slot) : null,
      seconds_after_pool_creation: secondsAfterPool,
      positive_token_balance_changes_in_recent_sample: recentPositiveChanges,
      negative_token_balance_changes_in_recent_sample: recentNegativeChanges,
      net_raw_token_delta_in_recent_sample: recentNetDelta.toString(),
      historical_transactions_returned: historical.returned,
      recent_transactions_returned: recent.returned,
      historical_window_has_more: historical.hasMore,
      recent_window_has_more: recent.hasMore,
      analysis_completeness_scope: "bounded_sample_only_not_lifetime_history",
      historical_unusable_transaction_metadata_count: historical.unusableMetadata,
      recent_unusable_transaction_metadata_count: recent.unusableMetadata,
      historical_analysis_completeness: historical.unusableMetadata === 0 ? "complete_sample" : "partial_sample",
      recent_analysis_completeness: recent.unusableMetadata === 0 ? "complete_sample" : "partial_sample",
      analysis_completeness: historical.unusableMetadata === 0 && recent.unusableMetadata === 0
        ? "complete_sample"
        : "partial_sample",
      historical_window_oldest_time: historical.transactions.length
        ? transactionTime(historical.transactions[0])
        : null,
      historical_window_newest_time: historical.transactions.length
        ? transactionTime(historical.transactions[historical.transactions.length - 1])
        : null,
      recent_window_newest_time: recent.transactions.length
        ? transactionTime(recent.sortOrder === "asc" ? recent.transactions[recent.transactions.length - 1] : recent.transactions[0])
        : null,
      recent_window_oldest_time: recent.transactions.length
        ? transactionTime(recent.sortOrder === "asc" ? recent.transactions[0] : recent.transactions[recent.transactions.length - 1])
        : null,
      evidence_signatures: recent.transactions.slice(0, 10).map(signature).filter(Boolean),
      candidate_tags: candidateTags,
      analysis_policy: "IZI heuristics only; positive balance changes may be transfers, not verified buys or swaps, Smart Money, coordinated activity, or profit",
    });
  }

  const slots = new Map<number, number>();
  for (const wallet of walletRows) {
    if (wallet.historical_analysis_completeness !== "complete_sample") continue;
    const slot = safeSolanaSlot(wallet.first_observed_positive_balance_change_slot);
    if (slot !== null) slots.set(slot, (slots.get(slot) ?? 0) + 1);
  }
  const clusters = Array.from(slots.entries())
    .filter(([, count]) => count >= 2)
    .map(([slot, walletCount]) => ({ slot, sampled_wallets: walletCount }));
  for (const wallet of walletRows) {
    if (wallet.historical_analysis_completeness !== "complete_sample") continue;
    const slot = safeSolanaSlot(wallet.first_observed_positive_balance_change_slot);
    if (slot !== null && clusters.some((cluster) => cluster.slot === slot)) {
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
    label_policy: "IZI-derived candidates only; not GMGN Smart Money/KOL/Sniper/Insider/Bundled labels or proof of buys, swaps, coordination, or profit",
    caveats: [
      "Largest-account endpoint is a sample, not a complete holder census",
      "Early-entry uses the oldest bounded history window; repeat-inflow analysis uses a separate newest-first bounded window",
      "Each wallet window is capped at 50 transactions; completeness means metadata quality within that bounded sample, not complete lifetime history",
      "Positive and negative token-balance changes can be transfers and do not prove swaps or buys",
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
  if (origin && ALLOWED_ORIGINS.has(origin)) {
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

export async function handleIziFreeIngestRequest(req: Request): Promise<Response> {
  const origin = req.headers.get("origin");
  if (!PROJECT_RUNTIME_CONFIG) {
    return jsonResponse({ ok: false, code: "SERVER_CONFIGURATION_UNAVAILABLE" }, 503, origin);
  }
  if (origin && !ALLOWED_ORIGINS.has(origin)) {
    return jsonResponse({ ok: false, code: "ORIGIN_NOT_ALLOWED" }, 403, origin);
  }
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders(origin) });
  if (req.method !== "POST") return jsonResponse({ ok: false, code: "POST_REQUIRED" }, 405, origin);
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
    let sessionOwner: string | null;
    try { sessionOwner = await resolveSessionOwner(req); }
    catch { return jsonResponse({ ok:false, code:"OWNER_SESSION_VERIFICATION_FAILED" }, 401, origin); }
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
  let marketScreeningSummary = summarizeDexScreenerCandidates(candidates);
  try {
    const discovery = await discoverCandidates();
    candidates = discovery.candidates;
    marketScreeningSummary = summarizeDexScreenerCandidates(candidates);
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
      screening_summary: marketScreeningSummary,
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
    .filter(isEligibleDexScreenerCandidate)
    .filter((candidate) => String(candidate.token_address ?? "").length > 20)
    .slice(0, MAX_CROSSCHECK_CANDIDATES);
  if (crossCheckCandidates.length === 0) {
    results.push({
      dataset: "market_validation",
      provider: "dexpaprika",
      ok: true,
      status: "skipped_no_eligible_watch_candidates",
      attempted: 0,
      rows: 0,
      note: "No fully eligible WATCH candidate was available; DexPaprika and GeckoTerminal were not called.",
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
      .filter(isEligibleDexScreenerCandidate)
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
        results.push(heliusFailureResult(String(candidate.token_address ?? ""), error));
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
        market_screening_summary: marketScreeningSummary,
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
    market_screening_summary: marketScreeningSummary,
    datasets: results,
  }, status === "failed" ? 502 : 200, origin);
}

if (import.meta.main) Deno.serve(handleIziFreeIngestRequest);
