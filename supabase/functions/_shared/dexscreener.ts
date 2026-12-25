export type JsonObject = Record<string, unknown>;

function asObject(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as JsonObject
    : {};
}

function numberOrNull(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function nonnegativeOrNull(value: unknown): number | null {
  const number = numberOrNull(value);
  return number !== null && number >= 0 ? number : null;
}

function countOrNull(value: unknown): number | null {
  const number = nonnegativeOrNull(value);
  return number !== null && Number.isSafeInteger(number) ? number : null;
}

function timestampMsOrNull(value: unknown): number | null {
  const number = nonnegativeOrNull(value);
  return number !== null && Number.isSafeInteger(number) && number > 0 ? number : null;
}

// DexScreener's price, change, FDV and transaction direction describe the
// base token. A quote-token match cannot use those metrics for screening.
export function selectDexScreenerBasePair(pairs: JsonObject[], mint: string): JsonObject | null {
  let selected: JsonObject | null = null;
  let bestLiquidity = -1;
  for (const pair of pairs) {
    if (asObject(pair.baseToken).address !== mint) continue;
    const liquidity = numberOrNull(asObject(pair.liquidity).usd);
    const rank = liquidity !== null && liquidity >= 0 ? liquidity : -1;
    if (!selected || rank > bestLiquidity) {
      selected = pair;
      bestLiquidity = rank;
    }
  }
  return selected;
}

function safeText(value: unknown, maxLength: number): string | null {
  return typeof value === "string" && value.length > 0
    ? value.slice(0, maxLength)
    : null;
}

export function normalizeDexScreenerPair(pairValue: unknown, mint: string): JsonObject {
  const pair = asObject(pairValue);
  const base = asObject(pair.baseToken);
  if (base.address !== mint) throw new Error("DEXSCREENER_BASE_TOKEN_MISMATCH");
  const token = base;
  const volume = asObject(pair.volume);
  const transactions = asObject(pair.txns);
  const hour = asObject(transactions.h1);
  const change = asObject(pair.priceChange);
  const liquidity = asObject(pair.liquidity);

  return {
    token_address: mint,
    token_name: safeText(token.name, 80),
    token_symbol: safeText(token.symbol, 24),
    dex_id: safeText(pair.dexId, 40),
    pair_address: safeText(pair.pairAddress, 80),
    price_usd: nonnegativeOrNull(pair.priceUsd),
    liquidity_usd: nonnegativeOrNull(liquidity.usd),
    volume_h1_usd: nonnegativeOrNull(volume.h1),
    volume_h24_usd: nonnegativeOrNull(volume.h24),
    buys_h1: countOrNull(hour.buys),
    sells_h1: countOrNull(hour.sells),
    price_change_h1_pct: numberOrNull(change.h1),
    pair_created_at_ms: timestampMsOrNull(pair.pairCreatedAt),
    market_cap_usd: nonnegativeOrNull(pair.marketCap),
    fdv_usd: nonnegativeOrNull(pair.fdv),
  };
}

export function scoreDexScreenerPair(pairValue: unknown): JsonObject {
  const pair = asObject(pairValue);
  const volume = asObject(pair.volume);
  const transactions = asObject(pair.txns);
  const hour = asObject(transactions.h1);
  const liquidity = nonnegativeOrNull(asObject(pair.liquidity).usd);
  const volume1h = nonnegativeOrNull(volume.h1);
  const buys = countOrNull(hour.buys);
  const sells = countOrNull(hour.sells);
  const price = nonnegativeOrNull(pair.priceUsd);
  const created = timestampMsOrNull(pair.pairCreatedAt);
  const hasCreationTimestamp = pair.pairCreatedAt !== null &&
    pair.pairCreatedAt !== undefined && pair.pairCreatedAt !== "";
  const creationTimestampInvalid = hasCreationTimestamp &&
    (created === null || created > Date.now());
  const ageMinutes = created !== null && created <= Date.now()
    ? (Date.now() - created) / 60_000
    : null;

  const availableLiquidity = liquidity ?? 0;
  const availableVolume = volume1h ?? 0;
  const tradeCount = (buys ?? 0) + (sells ?? 0);
  const buyRatio = tradeCount > 0 ? (buys ?? 0) / tradeCount : 0;
  const liquidityScore = Math.max(0, Math.min(30, Math.log10(availableLiquidity + 1) * 5));
  const volumeScore = Math.max(0, Math.min(25, Math.log10(availableVolume + 1) * 6));
  const flowScore = tradeCount > 0 ? Math.max(0, Math.min(20, buyRatio * 20)) : 0;
  const ageScore = ageMinutes === null ? 0 : Math.max(0, 15 - Math.abs(ageMinutes - 60) / 60);
  const score = Math.round(Math.min(100, liquidityScore + volumeScore + flowScore + ageScore));
  const reasons: string[] = [];

  if (price === null || price <= 0) reasons.push("price_missing_or_invalid");
  if (liquidity === null) reasons.push("liquidity_missing");
  else if (liquidity < 10_000) reasons.push("liquidity_below_10k");
  if (volume1h === null) reasons.push("hourly_volume_missing");
  else if (volume1h < 1_000) reasons.push("hourly_volume_below_1k");
  if (buys === null || sells === null) reasons.push("hourly_trade_counts_missing");
  else if (tradeCount < 5) reasons.push("limited_hourly_trade_sample");
  if (!hasCreationTimestamp) reasons.push("pool_creation_time_missing");
  else if (creationTimestampInvalid) reasons.push("pool_creation_time_invalid");
  if (ageMinutes !== null && ageMinutes < 5) reasons.push("very_new_pool_high_uncertainty");

  // The v2 score uses pool age. Do not expose a partial or threshold-failing
  // score as if it were comparable with a fully eligible WATCH candidate.
  const evidenceComplete = price !== null && price > 0 &&
    liquidity !== null && volume1h !== null &&
    buys !== null && sells !== null &&
    created !== null && created <= Date.now();
  const passesThresholds = evidenceComplete &&
    liquidity >= 10_000 && volume1h >= 1_000 && tradeCount >= 5;

  return {
    score: passesThresholds ? score : null,
    score_eligible: passesThresholds,
    status: passesThresholds ? "WATCH" : "INCOMPLETE",
    reasons,
    evidence_complete: evidenceComplete,
    formula_version: "izi_market_v2",
    interpretation: "Market-data screening only; not a buy/sell signal or contract safety verdict.",
  };
}
