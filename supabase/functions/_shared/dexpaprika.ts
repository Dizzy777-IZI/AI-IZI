export type JsonObject = Record<string, unknown>;

export interface DexPaprikaSnapshot extends JsonObject {
  token_address: string;
  provider: "dexpaprika";
  verification_status: "INDEPENDENT_MARKET_DATA";
  name: string | null;
  symbol: string | null;
  price_usd: number | null;
  liquidity_usd: number | null;
  fdv_usd: number | null;
  volume_1h_usd: number | null;
  buys_1h: number | null;
  sells_1h: number | null;
  volume_24h_usd: number | null;
  buys_24h: number | null;
  sells_24h: number | null;
  last_updated: string | null;
  data_completeness: "complete" | "partial";
  missing_fields: string[];
  evidence_policy: string;
}

function asObject(value: unknown): JsonObject | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}

function numberOrNull(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const number = typeof value === "number" ? value : Number(value.trim());
  return Number.isFinite(number) ? number : null;
}

function nonnegativeOrNull(value: unknown): number | null {
  const number = numberOrNull(value);
  return number !== null && number >= 0 ? number : null;
}

function countOrNull(value: unknown): number | null {
  const number = numberOrNull(value);
  return number !== null && Number.isSafeInteger(number) && number >= 0 ? number : null;
}

export function normalizeDexPaprikaToken(
  payload: unknown,
  requestedAddress: string,
): DexPaprikaSnapshot {
  const root = asObject(payload);
  if (!root) throw new Error("DEXPAPRIKA_RESPONSE_NOT_OBJECT");

  if (typeof root.id !== "string" || root.id !== requestedAddress) {
    throw new Error("DEXPAPRIKA_TOKEN_ID_MISMATCH");
  }
  const summary = asObject(root.summary);
  if (!summary) throw new Error("DEXPAPRIKA_SUMMARY_MISSING");

  const oneHour = asObject(summary["1h"]) ?? {};
  const oneDay = asObject(summary["24h"]) ?? {};
  const metrics = {
    price_usd: nonnegativeOrNull(summary.price_usd),
    liquidity_usd: nonnegativeOrNull(summary.liquidity_usd),
    fdv_usd: nonnegativeOrNull(summary.fdv),
    volume_1h_usd: nonnegativeOrNull(oneHour.volume_usd),
    buys_1h: countOrNull(oneHour.buys),
    sells_1h: countOrNull(oneHour.sells),
    volume_24h_usd: nonnegativeOrNull(oneDay.volume_usd),
    buys_24h: countOrNull(oneDay.buys),
    sells_24h: countOrNull(oneDay.sells),
  };

  const missingFields = Object.entries(metrics)
    .filter(([, value]) => value === null)
    .map(([key]) => key);

  return {
    token_address: requestedAddress,
    provider: "dexpaprika",
    verification_status: "INDEPENDENT_MARKET_DATA",
    name: typeof root.name === "string" ? root.name.slice(0, 80) : null,
    symbol: typeof root.symbol === "string" ? root.symbol.slice(0, 24) : null,
    ...metrics,
    last_updated: typeof root.last_updated === "string" ? root.last_updated : null,
    data_completeness: missingFields.length === 0 ? "complete" : "partial",
    missing_fields: missingFields,
    evidence_policy: "Independent DexPaprika market metrics; not wallet labels, holder identities, or contract audit",
  };
}

export interface DexPaprikaPriceComparison {
  status: "CLOSE" | "CHECK" | "DIVERGENT" | "NOT_COMPARABLE";
  dexscreener_price_usd: number | null;
  dexpaprika_price_usd: number | null;
  absolute_difference_pct: number | null;
  interpretation: string;
}

export function compareDexPaprikaPrice(
  dexscreenerPrice: number | null,
  dexpaprikaPrice: number | null,
): DexPaprikaPriceComparison {
  if (
    dexscreenerPrice === null ||
    dexpaprikaPrice === null ||
    !Number.isFinite(dexscreenerPrice) ||
    !Number.isFinite(dexpaprikaPrice) ||
    dexscreenerPrice <= 0 ||
    dexpaprikaPrice <= 0
  ) {
    return {
      status: "NOT_COMPARABLE",
      dexscreener_price_usd: dexscreenerPrice,
      dexpaprika_price_usd: dexpaprikaPrice,
      absolute_difference_pct: null,
      interpretation: "A valid positive price is missing from at least one provider.",
    };
  }

  const difference = Math.abs(dexpaprikaPrice - dexscreenerPrice) / dexscreenerPrice * 100;
  const rounded = Number(difference.toFixed(2));
  if (rounded <= 5) {
    return {
      status: "CLOSE",
      dexscreener_price_usd: dexscreenerPrice,
      dexpaprika_price_usd: dexpaprikaPrice,
      absolute_difference_pct: rounded,
      interpretation: "Provider prices are within the IZI 5% review band; this is not a safety or trade signal.",
    };
  }
  if (rounded <= 20) {
    return {
      status: "CHECK",
      dexscreener_price_usd: dexscreenerPrice,
      dexpaprika_price_usd: dexpaprikaPrice,
      absolute_difference_pct: rounded,
      interpretation: "Provider prices differ by 5–20%; inspect timestamps, pair liquidity and pool scope.",
    };
  }
  return {
    status: "DIVERGENT",
    dexscreener_price_usd: dexscreenerPrice,
    dexpaprika_price_usd: dexpaprikaPrice,
    absolute_difference_pct: rounded,
    interpretation: "Provider prices differ by more than 20%; do not rely on a single displayed price without investigation.",
  };
}

export function canUseDexPaprikaPriceForCrossCheck(snapshot: Pick<DexPaprikaSnapshot, "price_usd">): boolean {
  return typeof snapshot.price_usd === "number" &&
    Number.isFinite(snapshot.price_usd) &&
    snapshot.price_usd > 0;
}
