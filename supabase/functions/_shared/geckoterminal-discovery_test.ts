import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import { normalizeGeckoNewPoolCandidates } from "./geckoterminal-discovery.ts";

const wsol = "So11111111111111111111111111111111111111112";
const usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v";
const mintA = "9xQeWvG816bUx9EPjHmaT23yvVM4bP8w4X8JY4gW8J9x";
const mintB = "7xQeWvG816bUx9EPjHmaT23yvVM4bP8w4X8JY4gW8J9x";

Deno.test("extracts the non-quote Solana token from a GeckoTerminal new-pool response", () => {
  const actual = normalizeGeckoNewPoolCandidates({
    data: [{
      id: "solana_pool-a",
      type: "pool",
      attributes: { address: "PoolAddressA", pool_created_at: "2026-12-24T00:00:00Z" },
      relationships: {
        base_token: { data: { id: "solana_"+mintA, type: "token" } },
        quote_token: { data: { id: "solana_"+wsol, type: "token" } },
      },
    }],
    included: [
      { id: "solana_"+mintA, type: "token", attributes: { address: mintA, name: "Token A", symbol: "TKA" } },
      { id: "solana_"+wsol, type: "token", attributes: { address: wsol, name: "Wrapped SOL", symbol: "SOL" } },
    ],
  }, 12);
  assertEquals(actual.length, 1);
  assertEquals(actual[0].token_address, mintA);
  assertEquals(actual[0].discovery_sources, ["geckoterminal_new_pool"]);
  assertEquals(actual[0].discovery_pool_address, "PoolAddressA");
});

Deno.test("selects the quote asset when the base token is a stable or native quote", () => {
  const actual = normalizeGeckoNewPoolCandidates({
    data: [{
      id: "solana_pool-b",
      type: "pool",
      attributes: { address: "PoolAddressB" },
      relationships: {
        base_token: { data: { id: "solana_"+usdc, type: "token" } },
        quote_token: { data: { id: "solana_"+mintB, type: "token" } },
      },
    }],
    included: [
      { id: "solana_"+usdc, type: "token", attributes: { address: usdc, name: "USD Coin", symbol: "USDC" } },
      { id: "solana_"+mintB, type: "token", attributes: { address: mintB, name: "Token B", symbol: "TKB" } },
    ],
  }, 12);
  assertEquals(actual.length, 1);
  assertEquals(actual[0].token_address, mintB);
});

Deno.test("deduplicates mints and ignores invalid or quote-only pool entries", () => {
  const actual = normalizeGeckoNewPoolCandidates({
    data: [
      { id: "p1", type: "pool", relationships: {
        base_token: { data: { id: "solana_"+mintA } }, quote_token: { data: { id: "solana_"+wsol } },
      } },
      { id: "p2", type: "pool", relationships: {
        base_token: { data: { id: "solana_"+mintA } }, quote_token: { data: { id: "solana_"+usdc } },
      } },
      { id: "p3", type: "pool", relationships: {
        base_token: { data: { id: "solana_"+wsol } }, quote_token: { data: { id: "solana_"+usdc } },
      } },
      { id: "p4", type: "pool", relationships: {
        base_token: { data: { id: "solana_invalid" } }, quote_token: { data: { id: "solana_"+usdc } },
      } },
    ],
    included: [
      { id: "solana_"+mintA, type: "token", attributes: { address: mintA, symbol: "TKA" } },
      { id: "solana_"+wsol, type: "token", attributes: { address: wsol, symbol: "WSOL" } },
      { id: "solana_"+usdc, type: "token", attributes: { address: usdc, symbol: "USDC" } },
      { id: "solana_invalid", type: "token", attributes: { address: "invalid", symbol: "BAD" } },
    ],
  }, 12);
  assertEquals(actual.length, 1);
  assertEquals(actual[0].token_address, mintA);
});

Deno.test("bounds results and rejects invalid response envelopes", () => {
  assertEquals(normalizeGeckoNewPoolCandidates({ data: [], included: [] }, 0), []);
  assertThrows(() => normalizeGeckoNewPoolCandidates([], 12), Error, "GECKOTERMINAL_NEW_POOLS_SCHEMA_INVALID");
  assertThrows(() => normalizeGeckoNewPoolCandidates({ data: [] }, -1), RangeError);
});

Deno.test("rejects new-pool responses that omit requested included token resources", () => {
  assertThrows(
    () => normalizeGeckoNewPoolCandidates({
      data: [{ id: "solana_pool", type: "pool", relationships: {} }],
    }, 12),
    Error,
    "GECKOTERMINAL_NEW_POOLS_TOKENS_MISSING",
  );
});

Deno.test("does not guess a mint from a non-Solana id or missing token symbol", () => {
  const mint = "9xQeWvG816bUx9EPjHmaT23yvVM4bP8w4X8JY4gW8J9x";
  const actual = normalizeGeckoNewPoolCandidates({
    data: [
      {
        id: "solana_pool-non-solana-token",
        type: "pool",
        relationships: {
          base_token: { data: { id: "ethereum_"+mint } },
          quote_token: { data: { id: "solana_"+mint } },
        },
      },
    ],
    included: [
      { id: "ethereum_"+mint, type: "token", attributes: { address: mint, symbol: "ETHMINT" } },
      { id: "solana_"+mint, type: "token", attributes: { address: mint } },
    ],
  }, 12);
  assertEquals(actual, []);
});
