import type { JsonObject } from "./dexpaprika.ts";

const SOLANA_MINT_PATTERN = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const QUOTE_SYMBOLS = new Set(["SOL", "WSOL", "USDC", "USDT"]);

function asObject(value: unknown): JsonObject | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as JsonObject;
}

export function normalizeGeckoNewPoolCandidates(payload: unknown, limit: number): JsonObject[] {
  if (!Number.isSafeInteger(limit) || limit < 0) {
    throw new RangeError("GECKOTERMINAL_CANDIDATE_LIMIT_INVALID");
  }
  if (limit === 0) return [];
  const root = asObject(payload);
  if (!root || !Array.isArray(root.data)) {
    throw new Error("GECKOTERMINAL_NEW_POOLS_SCHEMA_INVALID");
  }

  const includedTokens = new Map<string, JsonObject>();
  const included = Array.isArray(root.included) ? root.included : [];
  for (const value of included) {
    const item = asObject(value);
    if (!item || item.type !== "token" || typeof item.id !== "string" || !item.id.startsWith("solana_")) continue;
    const attributes = asObject(item.attributes) ?? {};
    includedTokens.set(item.id, {
      address: attributes.address,
      name: attributes.name,
      symbol: attributes.symbol,
    });
  }

  if (root.data.length > 0 && includedTokens.size === 0) {
    throw new Error("GECKOTERMINAL_NEW_POOLS_TOKENS_MISSING");
  }

  const output: JsonObject[] = [];
  const seen = new Set<string>();
  for (const value of root.data) {
    const pool = asObject(value);
    if (!pool || pool.type !== "pool") continue;
    const relationships = asObject(pool.relationships) ?? {};
    const base = asObject(relationships.base_token) ?? {};
    const quote = asObject(relationships.quote_token) ?? {};
    const baseData = asObject(base.data) ?? {};
    const quoteData = asObject(quote.data) ?? {};
    const baseToken = typeof baseData.id === "string" ? includedTokens.get(baseData.id) : null;
    const quoteToken = typeof quoteData.id === "string" ? includedTokens.get(quoteData.id) : null;
    const selected = [baseToken, quoteToken].find((item) => {
      if (!item) return false;
      const symbol = typeof item.symbol === "string" ? item.symbol.trim().toUpperCase() : "";
      const address = typeof item.address === "string" ? item.address : "";
      return Boolean(symbol) && !QUOTE_SYMBOLS.has(symbol) && SOLANA_MINT_PATTERN.test(address);
    });
    if (!selected || typeof selected.address !== "string" || seen.has(selected.address)) continue;

    seen.add(selected.address);
    const attributes = asObject(pool.attributes) ?? {};
    output.push({
      token_address: selected.address,
      discovery_sources: ["geckoterminal_new_pool"],
      discovery_pool_address: typeof attributes.address === "string" ? attributes.address : null,
      discovery_pool_created_at: typeof attributes.pool_created_at === "string" ? attributes.pool_created_at : null,
    });
    if (output.length >= limit) break;
  }
  return output;
}
