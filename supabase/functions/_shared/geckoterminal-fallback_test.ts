import { assertEquals } from "jsr:@std/assert@1";
import { normalizeGeckoFallback } from "./geckoterminal-fallback.ts";

Deno.test("normalizes a valid GeckoTerminal fallback payload", () => {
  const actual = normalizeGeckoFallback({
    data: {
      attributes: {
        address: "MintA",
        name: "Example",
        symbol: "EX",
        price_usd: "1.25",
        fdv_usd: "1250000",
        total_reserve_in_usd: "500000",
        volume_usd: { h24: "250000" },
      },
    },
  }, "MintA", "UPSTREAM_HTTP_402");

  assertEquals(actual.provider, "geckoterminal");
  assertEquals(actual.price_usd, 1.25);
  assertEquals(actual.fallback_reason, "UPSTREAM_HTTP_402");
  assertEquals(actual.verification_status, "INDEPENDENT_MARKET_DATA");
});

Deno.test("isolates malformed GeckoTerminal HTTP-200 response as unavailable data", () => {
  const actual = normalizeGeckoFallback({
    data: { id: "solana_MintB", type: "token" },
  }, "MintB", "UPSTREAM_HTTP_429");

  assertEquals(actual.provider, "geckoterminal");
  assertEquals(actual.token_address, "MintB");
  assertEquals(actual.verification_status, "UNAVAILABLE");
  assertEquals(actual.data_completeness, "unavailable");
  assertEquals(actual.price_usd, null);
  assertEquals(actual.fallback_reason, "UPSTREAM_HTTP_429");
  assertEquals(actual.fallback_error, "GECKOTERMINAL_ATTRIBUTES_MISSING");
});

Deno.test("does not expose arbitrary error text or secret-bearing URLs", () => {
  const actual = normalizeGeckoFallback({ data: null }, "MintC", "UPSTREAM_HTTP_402");
  assertEquals(actual.fallback_error, "GECKOTERMINAL_ATTRIBUTES_MISSING");
  assertEquals(JSON.stringify(actual).includes("api-key="), false);
  assertEquals(JSON.stringify(actual).includes("secret-value"), false);
});
