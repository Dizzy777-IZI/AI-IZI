import { assertEquals } from "jsr:@std/assert@1";
import { providerErrorCode } from "./provider-errors.ts";

Deno.test("preserves upstream 4xx and 5xx status codes for safe fallback diagnostics", () => {
  for (const status of [400, 401, 402, 403, 404, 408, 429, 500, 502, 503, 504]) {
    assertEquals(
      providerErrorCode(new Error("UPSTREAM_HTTP_" + status)),
      "UPSTREAM_HTTP_" + status,
    );
  }
});

Deno.test("preserves bounded transport failure codes", () => {
  assertEquals(providerErrorCode(new Error("UPSTREAM_TIMEOUT")), "UPSTREAM_TIMEOUT");
  assertEquals(providerErrorCode(new Error("UPSTREAM_RESPONSE_TOO_LARGE")), "UPSTREAM_RESPONSE_TOO_LARGE");
});

Deno.test("does not leak arbitrary upstream error messages", () => {
  assertEquals(providerErrorCode(new Error("token abc-secret rejected")), "UPSTREAM_REQUEST_FAILED");
  assertEquals(providerErrorCode("UPSTREAM_HTTP_429"), "UPSTREAM_REQUEST_FAILED");
  assertEquals(providerErrorCode(new Error("UPSTREAM_HTTP_9999")), "UPSTREAM_REQUEST_FAILED");
});

import { heliusCredentialErrorCode, heliusErrorCode, isHeliusAccessBlocked } from "./provider-errors.ts";

Deno.test("preserves safe Helius HTTP and JSON-RPC diagnostics", () => {
  assertEquals(heliusErrorCode(new Error("HELIUS_HTTP_429_RPC_-32005")), "HELIUS_HTTP_429_RPC_-32005");
  assertEquals(heliusErrorCode(new Error("HELIUS_HTTP_503_RPC_unknown")), "HELIUS_HTTP_503_RPC_unknown");
  assertEquals(heliusErrorCode(new Error("HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH")), "HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH");
  assertEquals(heliusErrorCode(new Error("HELIUS_RESPONSE_TOO_LARGE")), "HELIUS_RESPONSE_TOO_LARGE");
});

Deno.test("never returns Helius request URLs or credentials in provider errors", () => {
  const networkError = new TypeError("error sending request for url (https://mainnet.helius-rpc.com/?api-key=secret-value)");
  assertEquals(heliusErrorCode(networkError), "HELIUS_REQUEST_FAILED");
  assertEquals(heliusErrorCode(new Error("HELIUS_HTTP_429_RPC_secret-api-key")), "HELIUS_REQUEST_FAILED");
  assertEquals(heliusErrorCode(new Error("wallet key secret-value")), "HELIUS_REQUEST_FAILED");
});

Deno.test("sanitizes Helius credential verification failures", () => {
  assertEquals(
    heliusCredentialErrorCode(new Error("HELIUS_KEY_VERIFICATION_FAILED_HTTP_401_CODE_-32001")),
    "HELIUS_KEY_VERIFICATION_FAILED_HTTP_401_CODE_-32001",
  );
  assertEquals(heliusCredentialErrorCode(new Error("HELIUS_VERIFY_TIMEOUT")), "HELIUS_VERIFY_TIMEOUT");
  assertEquals(
    heliusCredentialErrorCode(new TypeError("fetch failed https://mainnet.helius-rpc.com/?api-key=secret-value")),
    "HELIUS_VERIFY_FAILED",
  );
});

Deno.test("stops Helius enrichment after authentication and quota rejections", () => {
  assertEquals(isHeliusAccessBlocked(new Error("HELIUS_HTTP_401_RPC_-32001")), true);
  assertEquals(isHeliusAccessBlocked(new Error("HELIUS_HTTP_402_RPC_unknown")), true);
  assertEquals(isHeliusAccessBlocked(new Error("HELIUS_HTTP_403_RPC_-32001")), true);
  assertEquals(isHeliusAccessBlocked(new Error("HELIUS_HTTP_429_RPC_-32005")), true);
  assertEquals(isHeliusAccessBlocked(new Error("HELIUS_HTTP_503_RPC_unknown")), false);
  assertEquals(isHeliusAccessBlocked(new TypeError("fetch failed api-key=secret")), false);
});

Deno.test("preserves the known DexPaprika keyless coverage condition", () => {
  assertEquals(
    providerErrorCode(new Error("DEXPAPRIKA_PRICE_NOT_AVAILABLE_KEYLESS")),
    "DEXPAPRIKA_PRICE_NOT_AVAILABLE_KEYLESS",
  );
});

Deno.test("keeps safe invalid JSON and provider schema diagnostics", () => {
  assertEquals(providerErrorCode(new Error("UPSTREAM_INVALID_JSON")), "UPSTREAM_INVALID_JSON");
  assertEquals(providerErrorCode(new Error("DEXPAPRIKA_SUMMARY_MISSING")), "DEXPAPRIKA_SUMMARY_MISSING");
  assertEquals(providerErrorCode(new Error("GECKOTERMINAL_ATTRIBUTES_MISSING")), "GECKOTERMINAL_ATTRIBUTES_MISSING");
  assertEquals(providerErrorCode(new Error("fetch failed url?api-key=secret-value")), "UPSTREAM_REQUEST_FAILED");
});

Deno.test("preserves safe GeckoTerminal new-pool schema diagnostics", () => {
  assertEquals(providerErrorCode(new Error("GECKOTERMINAL_NEW_POOLS_SCHEMA_INVALID")), "GECKOTERMINAL_NEW_POOLS_SCHEMA_INVALID");
  assertEquals(providerErrorCode(new Error("GECKOTERMINAL_NEW_POOLS_TOKENS_MISSING")), "GECKOTERMINAL_NEW_POOLS_TOKENS_MISSING");
});

Deno.test("preserves safe provider token-identity mismatch diagnostics", () => {
  assertEquals(providerErrorCode(new Error("DEXPAPRIKA_TOKEN_ID_MISMATCH")), "DEXPAPRIKA_TOKEN_ID_MISMATCH");
  assertEquals(providerErrorCode(new Error("GECKOTERMINAL_TOKEN_ADDRESS_MISMATCH")), "GECKOTERMINAL_TOKEN_ADDRESS_MISMATCH");
  assertEquals(providerErrorCode(new Error("unexpected token response with secret-value")), "UPSTREAM_REQUEST_FAILED");
});
