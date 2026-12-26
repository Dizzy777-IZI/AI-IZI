import { assertEquals, assertRejects } from "jsr:@std/assert@1";
import {
  hasWellFormedBearerAuthorization,
  isMarketProxyOriginAllowed,
  marketProxyCorsHeaders,
  readBoundedRequestText,
} from "./market-proxy-security.ts";

Deno.test("allows only the local file and same-project Supabase origins", () => {
  assertEquals(isMarketProxyOriginAllowed("null"), true);
  assertEquals(isMarketProxyOriginAllowed("https://uwbcujjekbxtieockjyd.supabase.co"), true);
  assertEquals(isMarketProxyOriginAllowed("https://evil.example"), false);
  assertEquals(isMarketProxyOriginAllowed(null), true);
});

Deno.test("does not emit wildcard CORS headers", () => {
  const allowed = marketProxyCorsHeaders("null");
  assertEquals(allowed["Access-Control-Allow-Origin"], "null");
  const denied = marketProxyCorsHeaders("https://evil.example");
  assertEquals("Access-Control-Allow-Origin" in denied, false);
  assertEquals(allowed["Access-Control-Allow-Origin"] === "*", false);
});

Deno.test("reads a bounded request body", async () => {
  assertEquals(await readBoundedRequestText(new Request("https://local.test", {
    method: "POST", body: JSON.stringify({ action: "latest_profiles" }),
  }), 64), '{"action":"latest_profiles"}');
});

Deno.test("enforces UTF-8 byte limits for request bodies", async () => {
  const body = new Request("https://local.test", { method: "POST", body: "é" });
  assertEquals(await readBoundedRequestText(body, 2), "é");
  await assertRejects(
    () => readBoundedRequestText(new Request("https://local.test", { method: "POST", body: "é" }), 1),
    Error,
    "REQUEST_BODY_TOO_LARGE",
  );
});

Deno.test("rejects declared oversized bodies before parsing", async () => {
  await assertRejects(
    () => readBoundedRequestText(new Request("https://local.test", {
      method: "POST", headers: { "Content-Length": "5000" }, body: "{}",
    }), 4096),
    Error,
    "REQUEST_BODY_TOO_LARGE",
  );
});

Deno.test("rejects invalid UTF-8 and invalid byte limits", async () => {
  const body = new Request("https://local.test", {
    method: "POST",
    body: new Uint8Array([0xc3, 0x28]),
  });
  await assertRejects(() => readBoundedRequestText(body, 64), Error, "REQUEST_BODY_INVALID_UTF8");
  await assertRejects(
    () => readBoundedRequestText(new Request("https://local.test", { method: "POST", body: "{}" }), -1),
    RangeError,
    "MAX_REQUEST_BYTES_INVALID",
  );
});

Deno.test("recognizes a conventional bearer header without confusing literal backslashes", () => {
  assertEquals(hasWellFormedBearerAuthorization("Bearer abc.def-123"), true);
  assertEquals(hasWellFormedBearerAuthorization("bearer abc_def"), true);
  assertEquals(hasWellFormedBearerAuthorization("Bearer"), false);
  assertEquals(hasWellFormedBearerAuthorization("Bearer\\sabc"), false);
  assertEquals(hasWellFormedBearerAuthorization("Basic abc"), false);
});
