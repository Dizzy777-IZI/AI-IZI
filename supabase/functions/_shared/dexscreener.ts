export type JsonObject = Record<string, unknown>;

function asObject(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as JsonObject
    : {};
}

function numberOrNull(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function safeText(value: unknown, maxLength: number): string | null {
  return typeof value === "string" && value.length > 0
    ? value.slice(0, maxLength)
    : null;
}

export function normalizeDexScreenerPair(pairValue: unknown, mint: string): JsonObject {
  const pair = asObject(pairValue);
  const base = asObject(pair.baseToken);
  const quote = asObject(pair.quoteToken);
  const token = base.address === mint ? base : quote.address === mint ? quote : {};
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
    price_usd: numberOrNull(pair.priceUsd),
    liquidity_usd: numberOrNull(liquidity.usd),
    volume_h1_usd: numberOrNull(volume.h1),
    volume_h24_usd: numberOrNull(volume.h24),
    buys_h1: numberOrNull(hour.buys),
    sells_h1: numberOrNull(hour.sells),
    price_change_h1_pct: numberOrNull(change.h1),
    pair_created_at_ms: numberOrNull(pair.pairCreatedAt),
    market_cap_usd: numberOrNull(pair.marketCap),
    fdv_usd: numberOrNull(pair.fdv),
  };
}

export function scoreDexScreenerPair(pairValue: unknown): JsonObject {
  const pair = asObject(pairValue);
  const volume = asObject(pair.volume);
  const transactions = asObject(pair.txns);
  const hour = asObject(transactions.h1);
  const liquidity = numberOrNull(asObject(pair.liquidity).usd);
  const volume1h = numberOrNull(volume.h1);
  const buys = numberOrNull(hour.buys);
  const sells = numberOrNull(hour.sells);
  const price = numberOrNull(pair.priceUsd);
  const created = numberOrNull(pair.pairCreatedAt);
  const ageMinutes = created !== null && created > 0
    ? Math.max(0, (Date.now() - created) / 60_000)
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
  if (ageMinutes !== null && ageMinutes < 5) reasons.push("very_new_pool_high_uncertainty");

  const evidenceComplete = price !== null && price > 0 &&
    liquidity !== null && volume1h !== null &&
    buys !== null && sells !== null;
  const passesThresholds = evidenceComplete &&
    liquidity >= 10_000 && volume1h >= 1_000 && tradeCount >= 5;

  return {
    score,
    status: passesThresholds ? "WATCH" : "INCOMPLETE",
    reasons,
    evidence_complete: evidenceComplete,
    formula_version: "izi_market_v2",
    interpretation: "Market-data screening only; not a buy/sell signal or contract safety verdict.",
  };
}
