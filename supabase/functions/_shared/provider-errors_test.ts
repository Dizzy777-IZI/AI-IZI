import { assertEquals } from "jsr:@std/assert@1";
import { providerErrorCode } from "./provider-errors.ts";

Deno.test("preserves exact upstream HTTP status codes for provider diagnostics", () => {
  assertEquals(providerErrorCode(new Error("UPSTREAM_HTTP_400")), "UPSTREAM_HTTP_400");
  assertEquals(providerErrorCode(new Error("UPSTREAM_HTTP_429")), "UPSTREAM_HTTP_429");
  assertEquals(providerErrorCode(new Error("UPSTREAM_HTTP_503")), "UPSTREAM_HTTP_503");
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
