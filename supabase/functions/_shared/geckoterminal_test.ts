import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import { compareGeckoTerminalPrice, normalizeGeckoTerminalToken } from "./geckoterminal.ts";

Deno.test("normalizes official GeckoTerminal token attributes", () => {
  const actual = normalizeGeckoTerminalToken({
    data: {
      id: "solana_ExampleMint",
      type: "token",
      attributes: {
        address: "ExampleMint",
        name: "Example",
        symbol: "EX",
        price_usd: "1.25",
        fdv_usd: "1250000",
        total_reserve_in_usd: "500000",
        volume_usd: { h24: "250000" },
      },
    },
  }, "ExampleMint");
  assertEquals(actual.price_usd, 1.25);
  assertEquals(actual.fdv_usd, 1250000);
  assertEquals(actual.total_reserve_usd, 500000);
  assertEquals(actual.volume_24h_usd, 250000);
  assertEquals(actual.data_completeness, "complete");
});

Deno.test("does not convert missing GeckoTerminal fields into zero", () => {
  const actual = normalizeGeckoTerminalToken({ data: { attributes: { address: "Mint", price_usd: "0.4" } } }, "Mint");
  assertEquals(actual.price_usd, 0.4);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.total_reserve_usd, null);
  assertEquals(actual.volume_24h_usd, null);
  assertEquals(actual.data_completeness, "partial");
});

Deno.test("classifies fallback price agreement without averaging", () => {
  assertEquals(compareGeckoTerminalPrice(100, 103).status, "CLOSE");
  assertEquals(compareGeckoTerminalPrice(100, 112).status, "CHECK");
  assertEquals(compareGeckoTerminalPrice(100, 130).status, "DIVERGENT");
  assertEquals(compareGeckoTerminalPrice(100, null).status, "NOT_COMPARABLE");
});

Deno.test("rejects unexpected GeckoTerminal response envelopes", () => {
  assertThrows(
    () => normalizeGeckoTerminalToken({ price_usd: 1 }, "Mint"),
    Error,
    "GECKOTERMINAL_ATTRIBUTES_MISSING",
  );
});

Deno.test("rejects a GeckoTerminal response for a different token address", () => {
  assertThrows(
    () => normalizeGeckoTerminalToken({
      data: { attributes: { address: "DifferentMint", price_usd: "1" } },
    }, "RequestedMint"),
    Error,
    "GECKOTERMINAL_TOKEN_ADDRESS_MISMATCH",
  );
});

Deno.test("normalizes negative GeckoTerminal market values as missing", () => {
  const actual = normalizeGeckoTerminalToken({
    data: {
      attributes: {
        address: "MintA",
        price_usd: "-1",
        fdv_usd: "-2",
        total_reserve_in_usd: "-3",
        volume_usd: { h24: "-4" },
      },
    },
  }, "MintA");
  assertEquals(actual.price_usd, null);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.total_reserve_usd, null);
  assertEquals(actual.volume_24h_usd, null);
  assertEquals(actual.data_completeness, "partial");
});

Deno.test("does not coerce nonnumeric JSON types or whitespace into GeckoTerminal metrics", () => {
  const actual = normalizeGeckoTerminalToken({
    data: {
      attributes: {
        address: "MintB",
        price_usd: true,
        fdv_usd: " ",
        total_reserve_in_usd: {},
        volume_usd: { h24: false },
      },
    },
  }, "MintB");
  assertEquals(actual.price_usd, null);
  assertEquals(actual.fdv_usd, null);
  assertEquals(actual.total_reserve_usd, null);
  assertEquals(actual.volume_24h_usd, null);
  assertEquals(actual.data_completeness, "partial");
});
