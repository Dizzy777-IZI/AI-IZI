import { resolveProjectRuntimeConfig } from "../supabase/functions/_shared/project-runtime-config.ts";
import { assertEquals, assertStringIncludes } from "jsr:@std/assert@1";
import { createFailClosedHandler } from "../supabase/functions/_shared/fail-closed.ts";

const projectUrl = "https://example.supabase.co";
const publishableKey = "sb_publishable_test_only";
const ownerJwt = "owner.jwt.canary";
const allowedOrigins = ["https://dashboard.example"];
const nonOwnerJwt = "nonowner.jwt.canary";

function authResponse(appMetadata: Record<string, unknown>, userMetadata: Record<string, unknown> = {}): Response {
  return Response.json({
    id: "11111111-1111-4111-8111-111111111111",
    app_metadata: appMetadata,
    user_metadata: userMetadata,
  });
}

Deno.test("owner session receives a fail-closed 503 and performs only Auth user lookup", async () => {
  const calls: Array<{ url: string; method: string; headers: Headers }> = [];
  const handler = createFailClosedHandler({
    projectUrl,
    publishableKey,
    allowedOrigins,
    fetchImpl: async (input, init = {}) => {
      calls.push({ url: String(input), method: init.method ?? "GET", headers: new Headers(init.headers) });
      return authResponse({ project_role: "izi_owner_console" });
    },
  });
  const response = await handler(new Request(projectUrl + "/functions/v1/izi-free-ingest", {
    method: "POST",
    headers: { Authorization: "Bearer " + ownerJwt, apikey: publishableKey },
    body: JSON.stringify({ action: "must-never-be-processed" }),
  }));
  assertEquals(response.status, 503);
  assertEquals((await response.json()).code, "FUNCTION_DISABLED");
  assertEquals(calls.length, 1);
  assertEquals(calls[0].url, projectUrl + "/auth/v1/user");
  assertEquals(calls[0].method, "GET");
  assertEquals(calls[0].headers.get("authorization"), "Bearer " + ownerJwt);
  assertEquals(calls.some((call) => call.url.includes("/rest/v1/") || call.url.includes("/rpc/")), false);
});

Deno.test("user_metadata cannot turn a non-owner into an owner", async () => {
  const handler = createFailClosedHandler({
    projectUrl,
    publishableKey,
    allowedOrigins,
    fetchImpl: async () => authResponse({}, { project_role: "izi_owner_console", workspace: "PROJECT-IZI" }),
  });
  const response = await handler(new Request(projectUrl, {
    method: "POST",
    headers: { Authorization: "Bearer " + nonOwnerJwt },
  }));
  assertEquals(response.status, 403);
  assertEquals((await response.json()).code, "PROJECT_IZI_OWNER_REQUIRED");
});

Deno.test("missing or invalid session is rejected before any privileged operation", async () => {
  let calls = 0;
  const handler = createFailClosedHandler({
    projectUrl,
    publishableKey,
    allowedOrigins,
    fetchImpl: async () => {
      calls += 1;
      return new Response("invalid", { status: 401 });
    },
  });
  const missing = await handler(new Request(projectUrl, { method: "POST" }));
  assertEquals(missing.status, 401);
  const invalid = await handler(new Request(projectUrl, {
    method: "POST",
    headers: { Authorization: "Bearer " + nonOwnerJwt },
  }));
  assertEquals(invalid.status, 401);
  assertEquals(calls, 1);
});

Deno.test("origin and method restrictions remain in place", async () => {
  const handler = createFailClosedHandler({ projectUrl, publishableKey, allowedOrigins, fetchImpl: async () => authResponse({ project_role: "izi_owner_console" }) });
  const wrongOrigin = await handler(new Request(projectUrl, { method: "POST", headers: { Origin: "https://attacker.example" } }));
  assertEquals(wrongOrigin.status, 403);
  const wrongMethod = await handler(new Request(projectUrl, { method: "GET" }));
  assertEquals(wrongMethod.status, 405);
  const preflight = await handler(new Request(projectUrl, { method: "OPTIONS", headers: { Origin: allowedOrigins[0] } }));
  assertEquals(preflight.status, 204);
  assertEquals(preflight.headers.get("Access-Control-Allow-Origin"), allowedOrigins[0]);
  const opaqueOrigin = await handler(new Request(projectUrl, { method: "POST", headers: { Origin: "null" } }));
  assertEquals(opaqueOrigin.status, 403);
  assertEquals(opaqueOrigin.headers.get("Access-Control-Allow-Origin"), null);
});

Deno.test("Auth network exceptions return a generic fail-closed response", async () => {
  const handler = createFailClosedHandler({
    projectUrl,
    publishableKey,
    allowedOrigins,
    fetchImpl: async () => { throw new TypeError("network-error-with-secret-canary"); },
  });
  const response = await handler(new Request(projectUrl, {
    method: "POST",
    headers: { Authorization: "Bearer " + ownerJwt },
  }));
  const payload = await response.text();
  assertEquals(response.status, 503);
  assertStringIncludes(payload, "AUTH_VERIFICATION_UNAVAILABLE");
  assertEquals(payload.includes("network-error-with-secret-canary"), false);
});


Deno.test("Auth body timeout remains active until the response is fully read", async () => {
  let bodyCancelled = false;
  const handler = createFailClosedHandler({
    projectUrl,
    publishableKey,
    allowedOrigins,
    timeoutMs: 10,
    fetchImpl: async (_input, init = {}) => {
      const signal = init.signal as AbortSignal;
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          signal.addEventListener("abort", () => {
            bodyCancelled = true;
            controller.error(new DOMException("aborted", "AbortError"));
          }, { once: true });
        },
      });
      return new Response(body, { status: 200, headers: { "Content-Type": "application/json" } });
    },
  });
  const response = await handler(new Request(projectUrl, {
    method: "POST",
    headers: { Authorization: "Bearer " + ownerJwt },
  }));
  assertEquals(response.status, 503);
  assertEquals((await response.json()).code, "AUTH_VERIFICATION_TIMEOUT");
  assertEquals(bodyCancelled, true);
});


Deno.test("rollback entrypoint validates explicit runtime identity", () => {
  const ref = "rollbackprojref12345";
  const config = resolveProjectRuntimeConfig({
    IZI_ENVIRONMENT: "staging",
    IZI_EXPECTED_PROJECT_REF: ref,
    SUPABASE_URL: "https://" + ref + ".supabase.co",
    SUPABASE_PUBLISHABLE_KEYS: JSON.stringify({ default: "sb_publishable_rollback_test_only_012345" }),
    IZI_ALLOWED_ORIGINS: JSON.stringify(["https://dashboard.example"]),
  });
  if (!config || config.projectUrl !== "https://" + ref + ".supabase.co") throw new Error("runtime binding failed");
});
