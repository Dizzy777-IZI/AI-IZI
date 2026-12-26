import type { JsonObject } from "./dexpaprika.ts";

function asObject(value: unknown): JsonObject | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}
function numberOrNull(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const n = typeof value === "number" ? value : Number(value.trim());
  return Number.isFinite(n) ? n : null;
}
function nonnegativeOrNull(value: unknown): number | null {
  const number = numberOrNull(value);
  return number !== null && number >= 0 ? number : null;
}
export interface GeckoTerminalSnapshot extends JsonObject {
  token_address: string;
  provider: "geckoterminal";
  verification_status: "INDEPENDENT_MARKET_DATA";
  name: string | null;
  symbol: string | null;
  price_usd: number | null;
  fdv_usd: number | null;
  total_reserve_usd: number | null;
  volume_24h_usd: number | null;
  last_trade_timestamp: string | null;
  data_completeness: "complete" | "partial";
  missing_fields: string[];
  evidence_policy: string;
}
export function normalizeGeckoTerminalToken(payload: unknown, requestedAddress: string): GeckoTerminalSnapshot {
  const root = asObject(payload);
  if (!root) throw new Error("GECKOTERMINAL_RESPONSE_NOT_OBJECT");
  const data = asObject(root.data);
  const attributes = asObject(data?.attributes);
  if (!attributes) throw new Error("GECKOTERMINAL_ATTRIBUTES_MISSING");
  if (typeof attributes.address !== "string" || attributes.address !== requestedAddress) {
    throw new Error("GECKOTERMINAL_TOKEN_ADDRESS_MISMATCH");
  }
  const volume = asObject(attributes.volume_usd) ?? {};
  const metrics = {
    price_usd: nonnegativeOrNull(attributes.price_usd),
    fdv_usd: nonnegativeOrNull(attributes.fdv_usd),
    total_reserve_usd: nonnegativeOrNull(attributes.total_reserve_in_usd),
    volume_24h_usd: nonnegativeOrNull(volume.h24),
  };
  const missingFields = Object.entries(metrics).filter(([, value]) => value === null).map(([key]) => key);
  return {
    token_address: requestedAddress,
    provider: "geckoterminal",
    verification_status: "INDEPENDENT_MARKET_DATA",
    name: typeof attributes.name === "string" ? attributes.name.slice(0, 80) : null,
    symbol: typeof attributes.symbol === "string" ? attributes.symbol.slice(0, 24) : null,
    ...metrics,
    last_trade_timestamp: typeof attributes.last_trade_timestamp === "string" ? attributes.last_trade_timestamp : null,
    data_completeness: missingFields.length === 0 ? "complete" : "partial",
    missing_fields: missingFields,
    evidence_policy: "Independent GeckoTerminal token-level market metrics; not wallet labels, holder identities, or contract audit",
  };
}
export interface GeckoPriceComparison extends JsonObject {
  status: "CLOSE" | "CHECK" | "DIVERGENT" | "NOT_COMPARABLE";
  dexscreener_price_usd: number | null;
  geckoterminal_price_usd: number | null;
  absolute_difference_pct: number | null;
}
export function compareGeckoTerminalPrice(dexscreenerPrice: number | null, geckoPrice: number | null): GeckoPriceComparison {
  if (dexscreenerPrice === null || geckoPrice === null ||
      !Number.isFinite(dexscreenerPrice) || !Number.isFinite(geckoPrice) ||
      dexscreenerPrice <= 0 || geckoPrice <= 0) {
    return {
      status: "NOT_COMPARABLE",
      dexscreener_price_usd: dexscreenerPrice,
      geckoterminal_price_usd: geckoPrice,
      absolute_difference_pct: null,
    };
  }
  const difference = Math.abs(geckoPrice - dexscreenerPrice) / dexscreenerPrice * 100;
  const rounded = Number(difference.toFixed(2));
  return {
    status: rounded <= 5 ? "CLOSE" : rounded <= 20 ? "CHECK" : "DIVERGENT",
    dexscreener_price_usd: dexscreenerPrice,
    geckoterminal_price_usd: geckoPrice,
    absolute_difference_pct: rounded,
  };
}
