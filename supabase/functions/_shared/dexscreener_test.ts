import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import {
  incompleteDexScreenerScreening,
  isEligibleDexScreenerCandidate,
  MARKET_FORMULA_VERSION,
  normalizeDexScreenerPair,
  rankEligibleDexScreenerCandidates,
  scoreDexScreenerPair,
  selectDexScreenerBasePair,
  summarizeDexScreenerCandidates,
} from "./dexscreener.ts";

Deno.test("never assigns base-token prices or flow to a quote-token candidate", () => {
  const quoteMatch = {
    baseToken: { address: "Other" }, quoteToken: { address: "MintA" },
    priceUsd: "500", liquidity: { usd: 1_000_000 },
  };
  const baseMatch = {
    baseToken: { address: "MintA" }, quoteToken: { address: "Other" },
    priceUsd: "0.25", liquidity: { usd: 10_000 },
  };
  assertEquals(selectDexScreenerBasePair([quoteMatch], "MintA"), null);
  assertThrows(() => normalizeDexScreenerPair(quoteMatch, "MintA"), Error, "DEXSCREENER_BASE_TOKEN_MISMATCH");
  assertEquals(selectDexScreenerBasePair([quoteMatch, baseMatch], "MintA"), baseMatch);
  assertEquals(normalizeDexScreenerPair(baseMatch, "MintA").price_usd, 0.25);
});

Deno.test("rejects nonnumeric provider values instead of coercing them into evidence", () => {
  const pair = {
    baseToken: { address: "MintA" }, priceUsd: true,
    liquidity: { usd: 100_000 }, volume: { h1: 5_000 },
    txns: { h1: { buys: 10, sells: [] } },
  };
  const normalized = normalizeDexScreenerPair(pair, "MintA");
  assertEquals(normalized.price_usd, null);
  assertEquals(normalized.sells_h1, null);
  assertEquals(scoreDexScreenerPair(pair).status, "INCOMPLETE");
});

Deno.test("negative and fractional trade counts cannot produce a WATCH result", () => {
  for (const buys of [-1, 1.5]) {
    const pair = {
      baseToken: { address: "MintA" }, priceUsd: "1",
      liquidity: { usd: 100_000 }, volume: { h1: 5_000 }, txns: { h1: { buys, sells: 20 } },
    };
    assertEquals(normalizeDexScreenerPair(pair, "MintA").buys_h1, null);
    assertEquals(scoreDexScreenerPair(pair).status, "INCOMPLETE");
  }
});

Deno.test("rejects negative market values and invalid pair creation timestamps", () => {
  const pair = {
    baseToken: { address: "MintA" },
    priceUsd: "1",
    liquidity: { usd: 100_000 },
    volume: { h1: 5_000 },
    txns: { h1: { buys: 10, sells: 5 } },
    marketCap: "-1",
    fdv: -2,
    pairCreatedAt: 1_798_000_000_000.5,
  };

  const normalized = normalizeDexScreenerPair(pair, "MintA");
  assertEquals(normalized.market_cap_usd, null);
  assertEquals(normalized.fdv_usd, null);
  assertEquals(normalized.pair_created_at_ms, null);

  const score = scoreDexScreenerPair(pair);
  assertEquals((score.reasons as string[]).includes("pool_creation_time_invalid"), true);
});

Deno.test("does not treat a future pair creation timestamp as zero-age evidence", () => {
  const pair = {
    priceUsd: "1",
    liquidity: { usd: 100_000 },
    volume: { h1: 5_000 },
    txns: { h1: { buys: 10, sells: 5 } },
    pairCreatedAt: Date.now() + 60_000,
  };

  const score = scoreDexScreenerPair(pair);
  assertEquals((score.reasons as string[]).includes("pool_creation_time_invalid"), true);
  assertEquals((score.reasons as string[]).includes("very_new_pool_high_uncertainty"), false);
});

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

Deno.test("does not expose a numeric score for incomplete provider evidence", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: null,
    liquidity: { usd: 100_000 },
    volume: { h1: 50_000 },
    txns: { h1: { buys: 100, sells: 20 } },
    pairCreatedAt: Date.now() - 60 * 60_000,
  });

  assertEquals(actual.status, "INCOMPLETE");
  assertEquals(actual.score, null);
  assertEquals(actual.score_eligible, false);
});

Deno.test("does not expose a score when the complete trade sample misses the minimum count", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: "1",
    liquidity: { usd: 100_000 },
    volume: { h1: 50_000 },
    txns: { h1: { buys: 2, sells: 2 } },
    pairCreatedAt: Date.now() - 60 * 60_000,
  });

  assertEquals(actual.evidence_complete, true);
  assertEquals(actual.status, "INCOMPLETE");
  assertEquals(actual.score, null);
  assertEquals(actual.score_eligible, false);
});

Deno.test("requires valid pool-age evidence because age contributes to izi_market_v2", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: "1",
    liquidity: { usd: 100_000 },
    volume: { h1: 50_000 },
    txns: { h1: { buys: 50, sells: 20 } },
  });

  assertEquals(actual.evidence_complete, false);
  assertEquals(actual.status, "INCOMPLETE");
  assertEquals(actual.score, null);
  assertEquals((actual.reasons as string[]).includes("pool_creation_time_missing"), true);
});

Deno.test("exposes the izi_market_v2 score only for an eligible WATCH candidate", () => {
  const actual = scoreDexScreenerPair({
    priceUsd: "1",
    liquidity: { usd: 100_000 },
    volume: { h1: 50_000 },
    txns: { h1: { buys: 50, sells: 20 } },
    pairCreatedAt: Date.now() - 60 * 60_000,
  });

  assertEquals(actual.status, "WATCH");
  assertEquals(actual.score_eligible, true);
  assertEquals(typeof actual.score, "number");
});

Deno.test("incomplete fallback screening is explicitly unscored and unranked", () => {
  const actual = incompleteDexScreenerScreening("PAIR_DATA_UNAVAILABLE");
  assertEquals(actual.status, "INCOMPLETE");
  assertEquals(actual.score, null);
  assertEquals(actual.score_eligible, false);
  assertEquals(actual.evidence_complete, false);
  assertEquals(actual.formula_version, MARKET_FORMULA_VERSION);
  assertEquals(MARKET_FORMULA_VERSION, "izi_market_v2");
});

Deno.test("ranks only contract-valid WATCH candidates and preserves stable order", () => {
  const candidate = (id: string, screening: Record<string, unknown>) => ({ id, screening });
  const eligible = (score: number) => ({
    status: "WATCH",
    score,
    score_eligible: true,
    evidence_complete: true,
    formula_version: "izi_market_v2",
  });
  const source = [
    candidate("incomplete-first", incompleteDexScreenerScreening("PRICE_MISSING")),
    candidate("tie-first", eligible(80)),
    candidate("wrong-version", { ...eligible(99), formula_version: "izi_market_v1" }),
    candidate("highest", eligible(95)),
    candidate("tie-second", eligible(80)),
    candidate("watch-flag-false", { ...eligible(100), score_eligible: false }),
    candidate("watch-score-out-of-range", eligible(101)),
    candidate("watch-score-not-finite", eligible(Number.NaN)),
  ];

  assertEquals(isEligibleDexScreenerCandidate(source[1]), true);
  assertEquals(isEligibleDexScreenerCandidate(source[0]), false);
  assertEquals(rankEligibleDexScreenerCandidates(source).map((item) => item.id), [
    "highest",
    "tie-first",
    "tie-second",
    "incomplete-first",
    "wrong-version",
    "watch-flag-false",
    "watch-score-out-of-range",
    "watch-score-not-finite",
  ]);
});

Deno.test("market summary distinguishes eligible WATCH, incomplete and unranked records", () => {
  const actual = summarizeDexScreenerCandidates([
    {
      screening: {
        status: "WATCH", score: 72, score_eligible: true,
        evidence_complete: true, formula_version: "izi_market_v2",
      },
    },
    { screening: incompleteDexScreenerScreening("PAIR_DATA_UNAVAILABLE") },
    {
      screening: {
        status: "WATCH", score: 72, score_eligible: true,
        evidence_complete: true, formula_version: "izi_market_v1",
      },
    },
  ]);
  assertEquals(actual.total_candidates, 3);
  assertEquals(actual.eligible_watch_candidates, 1);
  assertEquals(actual.incomplete_candidates, 1);
  assertEquals(actual.unranked_candidates, 1);
});
