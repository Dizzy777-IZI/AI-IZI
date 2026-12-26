import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import { compareDexPaprikaPrice, normalizeDexPaprikaToken } from "./dexpaprika.ts";

Deno.test("normalizes documented DexPaprika token summary fields", () => {
  const actual = normalizeDexPaprikaToken({
    id: "So11111111111111111111111111111111111111112",
    name: "Wrapped SOL",
    symbol: "SOL",
    chain: "solana",
    summary: {
      price_usd: 103.8,
      fdv: 1_009_959_040,
      liquidity_usd: 553_505_769,
      "24h": { volume_usd: 5_148_862_944, sells: 17, buys: 10 },
      "1h": { volume_usd: 216_030_300, sells: 7, buys: 4 },
    },
    last_updated: "2026-09-09T11:40:47.439Z",
  }, "So11111111111111111111111111111111111111112");

  assertEquals(actual.price_usd, 103.8);
  assertEquals(actual.liquidity_usd, 553_505_769);
  assertEquals(actual.fdv_usd, 1_009_959_040);
  assertEquals(actual.volume_1h_usd, 216_030_300);
  assertEquals(actual.buys_1h, 4);
  assertEquals(actual.sells_24h, 17);
  assertEquals(actual.data_completeness, "complete");
  assertEquals(actual.missing_fields, []);
});

Deno.test("preserves absent market metrics as null instead of false zero", () => {
  const actual = normalizeDexPaprikaToken({
    id: "ExampleMint",
    chain: "solana",
    name: "Partial",
    symbol: "PART",
    summary: { price_usd: 0.25, "1h": { volume_usd: 100 } },
  }, "ExampleMint");

  assertEquals(actual.price_usd, 0.25);
  assertEquals(actual.liquidity_usd, null);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.buys_1h, null);
  assertEquals(actual.data_completeness, "partial");
  assertEquals(actual.missing_fields.includes("liquidity_usd"), true);
});

Deno.test("rejects an unexpected response envelope", () => {
  assertThrows(
    () => normalizeDexPaprikaToken({ id: "Mint", price_usd: 1 }, "Mint"),
    Error,
    "DEXPAPRIKA_SUMMARY_MISSING",
  );
});

Deno.test("compares independent provider prices without averaging them", () => {
  assertEquals(compareDexPaprikaPrice(100, 103).status, "CLOSE");
  assertEquals(compareDexPaprikaPrice(100, 112).status, "CHECK");
  assertEquals(compareDexPaprikaPrice(100, 130).status, "DIVERGENT");
  assertEquals(compareDexPaprikaPrice(100, null).status, "NOT_COMPARABLE");
  assertEquals(compareDexPaprikaPrice(100, 103).dexscreener_price_usd, 100);
  assertEquals(compareDexPaprikaPrice(100, 103).dexpaprika_price_usd, 103);
});

import { canUseDexPaprikaPriceForCrossCheck } from "./dexpaprika.ts";

Deno.test("requires an actual positive DexPaprika price before treating keyless cross-check as usable", () => {
  assertEquals(canUseDexPaprikaPriceForCrossCheck({ price_usd: 0.125 }), true);
  assertEquals(canUseDexPaprikaPriceForCrossCheck({ price_usd: null }), false);
  assertEquals(canUseDexPaprikaPriceForCrossCheck({ price_usd: 0 }), false);
  assertEquals(canUseDexPaprikaPriceForCrossCheck({ price_usd: Number.NaN }), false);
});

Deno.test("rejects a DexPaprika response for a different token address", () => {
  assertThrows(
    () => normalizeDexPaprikaToken({
      id: "DifferentMint",
      summary: { price_usd: 1 },
    }, "RequestedMint"),
    Error,
    "DEXPAPRIKA_TOKEN_ID_MISMATCH",
  );
});

Deno.test("normalizes negative market values and invalid trade counts as missing", () => {
  const actual = normalizeDexPaprikaToken({
    id: "MintA",
    chain: "solana",
    summary: {
      price_usd: -1,
      liquidity_usd: -20,
      fdv: -30,
      "1h": { volume_usd: -40, buys: 1.5, sells: -2 },
      "24h": { volume_usd: 50, buys: 3, sells: 4 },
    },
  }, "MintA");

  assertEquals(actual.price_usd, null);
  assertEquals(actual.liquidity_usd, null);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.volume_1h_usd, null);
  assertEquals(actual.buys_1h, null);
  assertEquals(actual.sells_1h, null);
  assertEquals(actual.missing_fields.includes("price_usd"), true);
  assertEquals(actual.missing_fields.includes("buys_1h"), true);
  assertEquals(actual.missing_fields.includes("sells_1h"), true);
  assertEquals(actual.data_completeness, "partial");
});

Deno.test("does not coerce nonnumeric JSON types or whitespace into DexPaprika metrics", () => {
  const actual = normalizeDexPaprikaToken({
    id: "MintB",
    summary: {
      price_usd: true,
      liquidity_usd: "   ",
      fdv: {},
      "1h": { volume_usd: " ", buys: true, sells: 2 },
      "24h": { volume_usd: false, buys: 3, sells: 4 },
    },
  }, "MintB");
  assertEquals(actual.price_usd, null);
  assertEquals(actual.liquidity_usd, null);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.volume_1h_usd, null);
  assertEquals(actual.buys_1h, null);
  assertEquals(actual.sells_1h, 2);
  assertEquals(actual.volume_24h_usd, null);
  assertEquals(actual.data_completeness, "partial");
});
