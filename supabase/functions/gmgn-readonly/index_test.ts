import { assertEquals, assertStringIncludes } from "jsr:@std/assert@1";
import { handleGmgnReadonlyRequest } from "./index.ts";

const USER_ID = "11111111-1111-4111-8111-111111111111";
const SECOND_USER_ID = "22222222-2222-4222-8222-222222222222";
const USER_JWT = "test-user.header.signature";
const SECOND_USER_JWT = "second-test-user.header.signature";
const PUBLISHABLE_KEY = "sb_publishable_integration_test";
const SERVICE_ROLE_KEY = "test-only-service-role-secret";
const GMGN_API_KEY = "test-only-gmgn-readonly-key";
const SUBMITTED_GMGN_API_KEY = "submitted-test-gmgn-readonly-key";

type Mode =
  | "auth_rejected"
  | "auth_forbidden"
  | "auth_rate_limited"
  | "auth_malformed"
  | "auth_oversized"
  | "auth_timeout"
  | "vault_rejected"
  | "provider_rejected"
  | "provider_http_status"
  | "upstream_oversized"
  | "success"
  | "configure_storage_rejected"
  | "configure_timeout"
  | "configure_malformed"
  | "key_status_empty"
  | "key_status_failed"
  | "vault_get_oversized"
  | "vault_get_malformed"
  | "vault_get_body_timeout"
  | "disconnect_storage_rejected"
  | "persistence_rejected"
  | "persistence_oversized"
  | "persistence_body_timeout"
  | "upstream_timeout"
  | "upstream_malformed";

type CallKind = "auth" | "vault_get" | "vault_set" | "vault_delete" | "provider" | "postgrest";

interface OutboundCall {
  kind: CallKind;
  url: URL;
  method: string;
  headers: Headers;
  body: string | null;
}

function makeRequest(
  payload: Record<string, unknown> = {
    action: "token_info",
    params: {
      chain: "sol",
      address: "So11111111111111111111111111111111111111112",
    },
  },
  authorization = "Bearer " + USER_JWT,
): Request {
  return new Request("http://127.0.0.1/functions/v1/gmgn-readonly", {
    method: "POST",
    headers: {
      Authorization: authorization,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
}

function configureRequest(apiKey = SUBMITTED_GMGN_API_KEY): Request {
  return makeRequest({ action: "configure_key", params: { api_key: apiKey } });
}

function assertNoSensitiveText(text: string) {
  assertEquals(text.includes(SERVICE_ROLE_KEY), false);
  assertEquals(text.includes(GMGN_API_KEY), false);
  assertEquals(text.includes(SUBMITTED_GMGN_API_KEY), false);
  assertEquals(text.includes("sensitive database diagnostic"), false);
  assertEquals(text.includes("sensitive provider diagnostic"), false);
  assertEquals(text.includes("sensitive Auth diagnostic"), false);
  assertEquals(text.includes("mock Auth timeout"), false);
  assertEquals(text.includes("mock provider timeout"), false);
  assertEquals(text.includes("mock response body timeout"), false);
}

function abortingResponseBody(): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    pull() {
      throw new DOMException("mock response body timeout", "AbortError");
    },
  });
}

Deno.test({
  name: "GMGN handler integration: authentication, Vault lifecycle, provider failures and RLS persistence",
  permissions: {
    env: [
      "SUPABASE_URL",
      "SUPABASE_PUBLISHABLE_KEYS",
      "SUPABASE_SERVICE_ROLE_KEY",
    ],
  },
  fn: async () => {
    const envNames = [
      "SUPABASE_URL",
      "SUPABASE_PUBLISHABLE_KEYS",
      "SUPABASE_SERVICE_ROLE_KEY",
    ];
    const previousEnv = new Map(envNames.map((name) => [name, Deno.env.get(name)]));
    const originalFetch = globalThis.fetch;
    const calls: OutboundCall[] = [];
    let mode: Mode = "success";
    let authUserId = USER_ID;
    let providerHttpStatus = 429;
    let providerErrorBodyCancelled = false;

    Deno.env.set("SUPABASE_URL", "https://projectref.supabase.co");
    Deno.env.set("SUPABASE_PUBLISHABLE_KEYS", JSON.stringify({ default: PUBLISHABLE_KEY }));
    Deno.env.set("SUPABASE_SERVICE_ROLE_KEY", SERVICE_ROLE_KEY);

    globalThis.fetch = async (input, init) => {
      const url = input instanceof Request
        ? new URL(input.url)
        : new URL(input.toString());
      const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
      const method = String(init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
      const body = typeof init?.body === "string" ? init.body : null;

      let kind: CallKind;
      if (url.pathname === "/auth/v1/user") kind = "auth";
      else if (url.pathname.endsWith("/rpc/izi_get_gmgn_api_key")) kind = "vault_get";
      else if (url.pathname.endsWith("/rpc/izi_set_gmgn_api_key")) kind = "vault_set";
      else if (url.pathname.endsWith("/rpc/izi_delete_gmgn_api_key")) kind = "vault_delete";
      else if (url.hostname === "openapi.gmgn.ai") kind = "provider";
      else if (url.pathname === "/rest/v1/gmgn_token_intelligence_snapshots") kind = "postgrest";
      else throw new Error("Unexpected outbound request in offline integration test: " + url.pathname);

      calls.push({ kind, url, method, headers, body });

      if (kind === "auth") {
        if (mode === "auth_rejected") {
          return new Response('{"message":"invalid session"}', { status: 401 });
        }
        if (mode === "auth_forbidden") return new Response("sensitive Auth diagnostic", { status: 403 });
        if (mode === "auth_rate_limited") return new Response("sensitive Auth diagnostic", { status: 429 });
        if (mode === "auth_malformed") return new Response("{ malformed Auth JSON", { status: 200 });
        if (mode === "auth_oversized") return new Response("x".repeat(32_769), { status: 200 });
        if (mode === "auth_timeout") throw new DOMException("mock Auth timeout", "AbortError");
        return new Response(JSON.stringify({
          id: authUserId,
          app_metadata: {},
          user_metadata: {},
        }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (kind === "vault_get") {
        if (mode === "vault_rejected" || mode === "key_status_failed") {
          return new Response("sensitive database diagnostic must not escape", { status: 403 });
        }
        if (mode === "key_status_empty") {
          return new Response("null", { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (mode === "vault_get_oversized") {
          return new Response("x".repeat(65_537), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (mode === "vault_get_malformed") {
          return new Response("{ malformed Vault RPC JSON", {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (mode === "vault_get_body_timeout") {
          return new Response(abortingResponseBody(), { status: 200 });
        }
        return new Response(JSON.stringify(GMGN_API_KEY), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (kind === "vault_set") {
        if (mode === "configure_storage_rejected") {
          return new Response("sensitive database diagnostic must not escape", { status: 403 });
        }
        return new Response(null, { status: 204 });
      }

      if (kind === "vault_delete") {
        if (mode === "disconnect_storage_rejected") {
          return new Response("sensitive database diagnostic must not escape", { status: 403 });
        }
        return new Response(null, { status: 204 });
      }

      if (kind === "provider") {
        if (mode === "provider_rejected") {
          return new Response("sensitive provider diagnostic must not escape", { status: 429 });
        }
        if (mode === "provider_http_status") {
          const body = new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(new TextEncoder().encode("sensitive provider diagnostic must not escape"));
              controller.close();
            },
            cancel() {
              providerErrorBodyCancelled = true;
            },
          });
          return new Response(body, { status: providerHttpStatus });
        }
        if (mode === "upstream_oversized" && url.pathname === "/v1/token/info") {
          return new Response("x".repeat(2_000_001), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (mode === "configure_timeout" && url.pathname === "/v1/user/info") {
          throw new DOMException("mock provider timeout", "AbortError");
        }
        if (mode === "upstream_timeout" && url.pathname === "/v1/token/info") {
          throw new DOMException("mock provider timeout", "AbortError");
        }
        if (mode === "configure_malformed" && url.pathname === "/v1/user/info") {
          return new Response("{ malformed key-verification JSON", {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (mode === "upstream_malformed" && url.pathname === "/v1/token/info") {
          return new Response("{ malformed provider JSON", {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const payload = url.pathname === "/v1/user/info"
          ? { code: 0, data: {} }
          : {
            code: 0,
            data: {
              address: "So11111111111111111111111111111111111111112",
              symbol: "TEST",
              price_usd: 1,
            },
          };
        return new Response(JSON.stringify(payload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (kind === "postgrest") {
        if (mode === "persistence_rejected") {
          return new Response("sensitive database diagnostic must not escape", { status: 403 });
        }
        if (mode === "persistence_oversized") {
          return new Response("x".repeat(4_097), { status: 201 });
        }
        if (mode === "persistence_body_timeout") {
          return new Response(abortingResponseBody(), { status: 201 });
        }
        return new Response(null, { status: 201 });
      }

      throw new Error("Unhandled mock request.");
    };

    try {
      // Auth API HTTP failures, malformed/oversized responses and transport timeout
      // must all stop at the request-handler boundary before Vault/provider access.
      for (const [authMode, expectedStatus] of [
        ["auth_rejected", 401],
        ["auth_forbidden", 401],
        ["auth_rate_limited", 401],
        ["auth_malformed", 401],
        ["auth_oversized", 401],
        ["auth_timeout", 401],
      ] as const) {
        mode = authMode;
        calls.length = 0;
        const authFailure = await handleGmgnReadonlyRequest(makeRequest());
        assertEquals(authFailure.status, expectedStatus, authMode);
        assertEquals(calls.map((call) => call.kind), ["auth"], authMode);
        const authFailureBody = await authFailure.text();
        assertNoSensitiveText(authFailureBody);
      }

      mode = "success";
      authUserId = USER_ID;

      mode = "vault_rejected";
      calls.length = 0;
      const vaultRejected = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(vaultRejected.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);
      assertEquals(JSON.parse(calls[1].body ?? "{}").p_owner_id, USER_ID);
      assertEquals(calls[1].headers.get("authorization"), "Bearer " + SERVICE_ROLE_KEY);
      assertNoSensitiveText(await vaultRejected.text());

      // Every documented GMGN HTTP rejection stops before persistence and cancels
      // the untrusted provider response body without reflecting its diagnostics.
      for (const status of [401, 402, 403, 429]) {
        mode = "provider_http_status";
        providerHttpStatus = status;
        providerErrorBodyCancelled = false;
        calls.length = 0;
        const providerFailure = await handleGmgnReadonlyRequest(makeRequest());
        assertEquals(providerFailure.status, status);
        const providerFailureBody = await providerFailure.text();
        assertStringIncludes(providerFailureBody, "GMGN_HTTP_" + status);
        assertNoSensitiveText(providerFailureBody);
        assertEquals(providerErrorBodyCancelled, true);
        assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider"]);
        assertEquals(calls[2].headers.get("x-apikey"), GMGN_API_KEY);
        assertEquals(calls[2].headers.has("authorization"), false);
        assertEquals(calls[2].headers.get("apikey"), null);
      }

      mode = "success";
      calls.length = 0;
      const success = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(success.status, 200);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider", "postgrest"]);

      const authCall = calls[0];
      assertEquals(authCall.method, "GET");
      assertEquals(authCall.url.href, "https://projectref.supabase.co/auth/v1/user");
      assertEquals(authCall.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(authCall.headers.get("authorization"), "Bearer " + USER_JWT);
      assertEquals(authCall.headers.get("apikey") === SERVICE_ROLE_KEY, false);
      assertEquals(authCall.headers.get("authorization") === "Bearer " + SERVICE_ROLE_KEY, false);

      const vaultCall = calls[1];
      assertEquals(vaultCall.method, "POST");
      assertEquals(vaultCall.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(vaultCall.headers.get("authorization"), "Bearer " + SERVICE_ROLE_KEY);
      assertEquals(JSON.parse(vaultCall.body ?? "{}").p_owner_id, USER_ID);

      const providerCall = calls[2];
      assertEquals(providerCall.method, "GET");
      assertStringIncludes(providerCall.url.pathname, "/v1/token/info");
      assertEquals(providerCall.headers.get("x-apikey"), GMGN_API_KEY);
      assertEquals(providerCall.headers.has("authorization"), false);
      assertEquals(providerCall.headers.get("apikey"), null);
      assertEquals(providerCall.headers.get("x-apikey") === SERVICE_ROLE_KEY, false);

      const postgrestCall = calls[3];
      assertEquals(postgrestCall.method, "POST");
      assertEquals(postgrestCall.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(postgrestCall.headers.get("authorization"), "Bearer " + USER_JWT);
      assertEquals(postgrestCall.headers.get("apikey") === SERVICE_ROLE_KEY, false);
      assertEquals(postgrestCall.headers.get("authorization") === "Bearer " + SERVICE_ROLE_KEY, false);
      assertEquals(postgrestCall.headers.get("prefer"), "resolution=ignore-duplicates,return=minimal");
      assertEquals(postgrestCall.url.searchParams.get("on_conflict"), "owner_id,event_key");

      const persistedRows = JSON.parse(postgrestCall.body ?? "[]") as Array<Record<string, unknown>>;
      assertEquals(persistedRows.length, 1);
      assertEquals(persistedRows[0].owner_id, USER_ID);
      assertEquals(/^[0-9a-f]{64}$/.test(String(persistedRows[0].event_key)), true);

      const successResult = await success.json();
      assertEquals(successResult.ok, true);
      assertEquals(successResult.persisted_rows, 1);
      assertEquals(successResult.persistence, "completed_or_not_applicable");
      assertNoSensitiveText(JSON.stringify(successResult));

      // The request body cannot select another owner's scope. Auth API identity
      // determines both the Vault owner parameter and the PostgREST row owner.
      authUserId = SECOND_USER_ID;
      calls.length = 0;
      const forgedOwnerRequest = makeRequest({
        action: "token_info",
        owner_id: USER_ID,
        params: {
          chain: "sol",
          address: "So11111111111111111111111111111111111111112",
        },
      }, "Bearer " + SECOND_USER_JWT);
      const secondOwnerSuccess = await handleGmgnReadonlyRequest(forgedOwnerRequest);
      assertEquals(secondOwnerSuccess.status, 200);
      const secondAuthCall = calls.find((call) => call.kind === "auth");
      assertEquals(secondAuthCall?.headers.get("authorization"), "Bearer " + SECOND_USER_JWT);
      const secondVaultCall = calls.find((call) => call.kind === "vault_get");
      assertEquals(JSON.parse(secondVaultCall?.body ?? "{}").p_owner_id, SECOND_USER_ID);
      const secondPostgrestCall = calls.find((call) => call.kind === "postgrest");
      assertEquals(secondPostgrestCall?.headers.get("authorization"), "Bearer " + SECOND_USER_JWT);
      const secondPersistedRows = JSON.parse(secondPostgrestCall?.body ?? "[]") as Array<Record<string, unknown>>;
      assertEquals(secondPersistedRows.length, 1);
      assertEquals(secondPersistedRows[0].owner_id, SECOND_USER_ID);
      assertEquals(secondPersistedRows[0].owner_id === USER_ID, false);
      assertNoSensitiveText(await secondOwnerSuccess.clone().text());
      authUserId = USER_ID;

      // configure_key: verified upstream key is stored with the Auth-derived owner.
      mode = "success";
      calls.length = 0;
      const configured = await handleGmgnReadonlyRequest(configureRequest());
      assertEquals(configured.status, 200);
      assertEquals(calls.map((call) => call.kind), ["auth", "provider", "vault_set"]);
      assertEquals(calls[1].url.pathname, "/v1/user/info");
      assertEquals(calls[1].headers.get("x-apikey"), SUBMITTED_GMGN_API_KEY);
      assertEquals(calls[2].headers.get("authorization"), "Bearer " + SERVICE_ROLE_KEY);
      assertEquals(calls[2].headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(JSON.parse(calls[2].body ?? "{}").p_owner_id, USER_ID);
      assertEquals(JSON.parse(calls[2].body ?? "{}").p_api_key, SUBMITTED_GMGN_API_KEY);
      const configuredResult = await configured.json();
      assertEquals(configuredResult.key_saved, true);
      assertEquals(JSON.stringify(configuredResult).includes(SUBMITTED_GMGN_API_KEY), false);

      // Invalid key format is rejected before any provider or Vault operation.
      calls.length = 0;
      const invalidKey = await handleGmgnReadonlyRequest(configureRequest("invalid"));
      assertEquals(invalidKey.status, 400);
      assertEquals(calls.map((call) => call.kind), ["auth"]);

      // configure_key persistence failure remains generic and never echoes secrets/diagnostics.
      mode = "configure_storage_rejected";
      calls.length = 0;
      const configureStorageFailed = await handleGmgnReadonlyRequest(configureRequest());
      assertEquals(configureStorageFailed.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "provider", "vault_set"]);
      const configureStorageBody = await configureStorageFailed.text();
      assertStringIncludes(configureStorageBody, "GMGN_API_KEY_STORAGE_FAILED");
      assertNoSensitiveText(configureStorageBody);

      // Malformed key-verification JSON is rejected without attempting Vault storage.
      mode = "configure_malformed";
      calls.length = 0;
      const configureMalformed = await handleGmgnReadonlyRequest(configureRequest());
      assertEquals(configureMalformed.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "provider"]);
      const configureMalformedBody = await configureMalformed.text();
      assertStringIncludes(configureMalformedBody, "GMGN_API_KEY_VERIFICATION_FAILED");
      assertNoSensitiveText(configureMalformedBody);

      // A provider AbortError is mapped to the stable configure-key timeout response.
      mode = "configure_timeout";
      calls.length = 0;
      const configureTimeout = await handleGmgnReadonlyRequest(configureRequest());
      assertEquals(configureTimeout.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "provider"]);
      const configureTimeoutBody = await configureTimeout.text();
      assertStringIncludes(configureTimeoutBody, "GMGN_API_KEY_TEST_TIMEOUT");
      assertNoSensitiveText(configureTimeoutBody);

      // key_status returns only whether a key exists, never the Vault value.
      mode = "success";
      calls.length = 0;
      const keyStatus = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(keyStatus.status, 200);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);
      const keyStatusBody = await keyStatus.text();
      assertStringIncludes(keyStatusBody, '"configured":true');
      assertEquals(keyStatusBody.includes(GMGN_API_KEY), false);
      assertEquals(calls[1].headers.get("authorization"), "Bearer " + SERVICE_ROLE_KEY);
      assertEquals(JSON.parse(calls[1].body ?? "{}").p_owner_id, USER_ID);

      mode = "key_status_empty";
      calls.length = 0;
      const emptyKeyStatus = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(emptyKeyStatus.status, 200);
      assertStringIncludes(await emptyKeyStatus.text(), '"configured":false');
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);

      mode = "key_status_failed";
      calls.length = 0;
      const failedKeyStatus = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(failedKeyStatus.status, 502);
      const failedKeyStatusBody = await failedKeyStatus.text();
      assertStringIncludes(failedKeyStatusBody, "GMGN_KEY_STATUS_FAILED");
      assertNoSensitiveText(failedKeyStatusBody);

      // Vault RPC bodies are bounded, parsed strictly, and kept under the timeout.
      mode = "vault_get_oversized";
      calls.length = 0;
      const oversizedVault = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(oversizedVault.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);
      const oversizedVaultBody = await oversizedVault.text();
      assertStringIncludes(oversizedVaultBody, "GMGN_KEY_STATUS_FAILED");
      assertStringIncludes(oversizedVaultBody, "GMGN_VAULT_RESPONSE_TOO_LARGE");
      assertNoSensitiveText(oversizedVaultBody);

      mode = "vault_get_malformed";
      calls.length = 0;
      const malformedVault = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(malformedVault.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);
      const malformedVaultBody = await malformedVault.text();
      assertStringIncludes(malformedVaultBody, "GMGN_KEY_STATUS_FAILED");
      assertStringIncludes(malformedVaultBody, "GMGN_VAULT_RESPONSE_INVALID");
      assertNoSensitiveText(malformedVaultBody);

      mode = "vault_get_body_timeout";
      calls.length = 0;
      const timedOutVaultBody = await handleGmgnReadonlyRequest(makeRequest({ action: "key_status" }));
      assertEquals(timedOutVaultBody.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get"]);
      const timedOutVaultText = await timedOutVaultBody.text();
      assertStringIncludes(timedOutVaultText, "GMGN_KEY_STATUS_FAILED");
      assertStringIncludes(timedOutVaultText, "UPSTREAM_TIMEOUT");
      assertNoSensitiveText(timedOutVaultText);

      // disconnect_key calls only the owner-scoped delete RPC.
      mode = "success";
      calls.length = 0;
      const disconnected = await handleGmgnReadonlyRequest(makeRequest({ action: "disconnect_key" }));
      assertEquals(disconnected.status, 200);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_delete"]);
      assertEquals(calls[1].headers.get("authorization"), "Bearer " + SERVICE_ROLE_KEY);
      assertEquals(JSON.parse(calls[1].body ?? "{}").p_owner_id, USER_ID);
      assertEquals((await disconnected.json()).deleted, true);

      mode = "disconnect_storage_rejected";
      calls.length = 0;
      const disconnectFailed = await handleGmgnReadonlyRequest(makeRequest({ action: "disconnect_key" }));
      assertEquals(disconnectFailed.status, 502);
      assertStringIncludes(await disconnectFailed.text(), "GMGN_KEY_DELETE_FAILED");
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_delete"]);

      // Provider success followed by a PostgREST failure must not be reported as saved.
      mode = "persistence_rejected";
      calls.length = 0;
      const persistenceFailed = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(persistenceFailed.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider", "postgrest"]);
      const persistenceFailureBody = await persistenceFailed.text();
      assertStringIncludes(persistenceFailureBody, "SUPABASE_INSERT_FAILED_403");
      assertNoSensitiveText(persistenceFailureBody);

      // PostgREST return=minimal response bodies remain bounded and timeout-protected.
      mode = "persistence_oversized";
      calls.length = 0;
      const oversizedPersistence = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(oversizedPersistence.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider", "postgrest"]);
      const oversizedPersistenceBody = await oversizedPersistence.text();
      assertStringIncludes(oversizedPersistenceBody, "SUPABASE_INSERT_RESPONSE_TOO_LARGE");
      assertNoSensitiveText(oversizedPersistenceBody);

      mode = "persistence_body_timeout";
      calls.length = 0;
      const timedOutPersistence = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(timedOutPersistence.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider", "postgrest"]);
      const timedOutPersistenceBody = await timedOutPersistence.text();
      assertStringIncludes(timedOutPersistenceBody, "UPSTREAM_TIMEOUT");
      assertNoSensitiveText(timedOutPersistenceBody);

      // GMGN success with a body above the 2 MB response budget must not persist.
      mode = "upstream_oversized";
      calls.length = 0;
      const upstreamOversized = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(upstreamOversized.status, 502);
      assertStringIncludes(await upstreamOversized.text(), "GMGN_RESPONSE_TOO_LARGE");
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider"]);

      // Malformed market response and timeout fail closed at the same request-handler boundary.
      mode = "upstream_malformed";
      calls.length = 0;
      const upstreamMalformed = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(upstreamMalformed.status, 502);
      assertStringIncludes(await upstreamMalformed.text(), "GMGN_RESPONSE_INVALID");
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider"]);

      mode = "upstream_timeout";
      calls.length = 0;
      const upstreamTimeout = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(upstreamTimeout.status, 502);
      assertStringIncludes(await upstreamTimeout.text(), "GMGN_UPSTREAM_TIMEOUT");
      assertEquals(calls.map((call) => call.kind), ["auth", "vault_get", "provider"]);
    } finally {
      globalThis.fetch = originalFetch;
      for (const [name, value] of previousEnv) {
        if (value === undefined) Deno.env.delete(name);
        else Deno.env.set(name, value);
      }
    }
  },
});
