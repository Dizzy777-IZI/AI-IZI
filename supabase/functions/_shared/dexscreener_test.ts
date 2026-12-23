import { assertEquals } from "jsr:@std/assert@1";
import { normalizeDexScreenerPair, scoreDexScreenerPair } from "./dexscreener.ts";

Deno.test("normalizes an available DexScreener pair without changing provider scope", () => {
  const actual = normalizeDexScreenerPair({
    baseToken: { address: "MintA", name: "Token A", symbol: "TKA" },
    quoteToken: { address: "So11111111111111111111111111111111111111112", name: "Wrapped SOL", symbol: "SOL" },
    dexId: "raydium",
    pairAddress: "PairA",
    priceUsd: "0.125",
    liquidity: { usd: 25_000 },
    volume: { h1: 8_000, h24: 75_000 },
    txns: { h1: { buys: 40, sells: 15 } },
    priceChange: { h1: 12.5 },
    pairCreatedAt: 1_798_000_000_000,
    marketCap: 1_250_000,
    fdv: 1_500_000,
  }, "MintA");

  assertEquals(actual.price_usd, 0.125);
  assertEquals(actual.liquidity_usd, 25_000);
  assertEquals(actual.volume_h1_usd, 8_000);
  assertEquals(actual.buys_h1, 40);
  assertEquals(actual.sells_h1, 15);
  assertEquals(actual.market_cap_usd, 1_250_000);
  assertEquals(actual.token_symbol, "TKA");
});

Deno.test("preserves missing DexScreener metrics as null rather than numeric zero", () => {
  const actual = normalizeDexScreenerPair({
    baseToken: { address: "MintA", name: "Token A" },
    quoteToken: { address: "Quote" },
    liquidity: {},
    volume: { h1: null },
    txns: { h1: {} },
  }, "MintA");

  assertEquals(actual.price_usd, null);
  assertEquals(actual.liquidity_usd, null);
  assertEquals(actual.volume_h1_usd, null);
  assertEquals(actual.volume_h24_usd, null);
  assertEquals(actual.buys_h1, null);
  assertEquals(actual.sells_h1, null);
  assertEquals(actual.market_cap_usd, null);
  assertEquals(actual.fdv_usd, null);
});

Deno.test("does not mark a high-liquidity pair WATCH when price is missing", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: null,
    liquidity: { usd: 100_000 },
    volume: { h1: 50_000 },
    txns: { h1: { buys: 100, sells: 20 } },
    pairCreatedAt: Date.now() - 60 * 60_000,
  });

  assertEquals(actual.status, "INCOMPLETE");
  assertEquals((actual.reasons as string[]).includes("price_missing_or_invalid"), true);
});

Deno.test("marks incomplete provider evidence explicitly", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: "0.5",
    liquidity: {},
    volume: { h1: 2_000 },
    txns: { h1: { buys: 4 } },
  });

  assertEquals(actual.status, "INCOMPLETE");
  assertEquals(actual.evidence_complete, false);
  assertEquals((actual.reasons as string[]).includes("liquidity_missing"), true);
  assertEquals((actual.reasons as string[]).includes("hourly_trade_counts_missing"), true);
});
