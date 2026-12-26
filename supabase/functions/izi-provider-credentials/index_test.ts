import { assertEquals } from "jsr:@std/assert@1";

const OWNER_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_OWNER_ID = "22222222-2222-4222-8222-222222222222";
const USER_BEARER = "test-owner-session.header.signature";
const PUBLISHABLE_KEY = "sb_publishable_integration_test";
const SERVICE_ROLE_KEY = "test-only-service-role-secret";
const HELIUS_API_KEY = "TEST_HELIUS_KEY_123456";
const VAULT_KEY_CANARY = "VAULT_KEY_CANARY_NEVER_RETURN";
const ORIGIN = "http://localhost:3000";
const PROJECT_URL = "http://127.0.0.1:54321";

type RecordedCall = {
  url: URL;
  method: string;
  headers: Headers;
  body: string;
};

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeRequest(options: {
  method?: string;
  origin?: string;
  authorization?: string | null;
  body?: string;
  contentLength?: string;
} = {}): Request {
  const method = options.method ?? "POST";
  const headers = new Headers();
  if (options.origin !== null) headers.set("origin", options.origin ?? ORIGIN);
  if (options.authorization !== null) {
    headers.set("authorization", options.authorization ?? "Bearer " + USER_BEARER);
  }
  if (options.body !== undefined) headers.set("content-type", "application/json");
  if (options.contentLength !== undefined) headers.set("content-length", options.contentLength);
  const body = method === "GET" || method === "OPTIONS" ? undefined : options.body ?? JSON.stringify({});
  return new Request(PROJECT_URL + "/functions/v1/izi-provider-credentials", {
    method,
    headers,
    body,
  });
}

Deno.test({
  name: "IZI provider-credentials handler integration: owner boundary, Vault isolation, Helius verification and key redaction",
  permissions: {
    env: [
      "IZI_ENVIRONMENT",
      "IZI_EXPECTED_PROJECT_REF",
      "IZI_ALLOWED_ORIGINS",
      "SUPABASE_URL",
      "SUPABASE_PUBLISHABLE_KEYS",
      "SUPABASE_PUBLISHABLE_KEY",
      "SUPABASE_ANON_KEY",
      "SUPABASE_SERVICE_ROLE_KEY",
      "SUPABASE_SECRET_KEYS",
    ],
  },
  fn: async () => {
    const envNames = [
      "IZI_ENVIRONMENT",
      "IZI_EXPECTED_PROJECT_REF",
      "IZI_ALLOWED_ORIGINS",
      "SUPABASE_URL",
      "SUPABASE_PUBLISHABLE_KEYS",
      "SUPABASE_PUBLISHABLE_KEY",
      "SUPABASE_ANON_KEY",
      "SUPABASE_SERVICE_ROLE_KEY",
      "SUPABASE_SECRET_KEYS",
    ];
    const priorEnv = new Map(envNames.map((name) => [name, Deno.env.get(name)]));
    const originalFetch = globalThis.fetch;
    const calls: RecordedCall[] = [];
    let authStatus = 200;
    let authUser: Record<string, unknown> = {
      id: OWNER_ID,
      app_metadata: { project_role: "izi_owner_console" },
      user_metadata: { project_role: "untrusted-user-value" },
    };
    let projectOwnerId = OWNER_ID;
    let heliusStatus = 200;
    let heliusThrowsAbort = false;
    let providerBodyCancelled = false;
    let vaultFailures = new Map<string, number>();
    let savedApiKey: string | null = VAULT_KEY_CANARY;
    const encoder = new TextEncoder();

    for (const [name, value] of [
      ["IZI_ENVIRONMENT", "development"],
      ["IZI_EXPECTED_PROJECT_REF", "local"],
      ["IZI_ALLOWED_ORIGINS", JSON.stringify([ORIGIN])],
      ["SUPABASE_URL", PROJECT_URL],
      ["SUPABASE_PUBLISHABLE_KEYS", JSON.stringify({ default: PUBLISHABLE_KEY })],
      ["SUPABASE_PUBLISHABLE_KEY", ""],
      ["SUPABASE_ANON_KEY", ""],
      ["SUPABASE_SERVICE_ROLE_KEY", SERVICE_ROLE_KEY],
      ["SUPABASE_SECRET_KEYS", ""],
    ] as Array<[string, string]>) {
      Deno.env.set(name, value);
    }

    globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
      const method = init?.method ?? (input instanceof Request ? input.method : "GET");
      const body = typeof init?.body === "string" ? init.body : "";
      calls.push({ url, method, headers, body });

      if (url.pathname === "/auth/v1/user") {
        return jsonResponse(authUser, authStatus);
      }
      if (url.pathname.startsWith("/rest/v1/rpc/")) {
        const name = url.pathname.split("/").pop() ?? "";
        const failureStatus = vaultFailures.get(name);
        if (failureStatus) return jsonResponse({ message: "sensitive Vault diagnostic must not escape" }, failureStatus);
        const args = body ? JSON.parse(body) as Record<string, unknown> : {};
        if (name === "izi_get_project_izi_owner_id") return jsonResponse(projectOwnerId);
        if (name === "izi_get_helius_api_key") return jsonResponse(savedApiKey);
        if (name === "izi_set_helius_api_key") {
          savedApiKey = String(args.p_api_key ?? "");
          return jsonResponse(null);
        }
        if (name === "izi_delete_helius_api_key") {
          savedApiKey = null;
          return jsonResponse(null);
        }
        return jsonResponse({ message: "unknown RPC" }, 404);
      }
      if (url.hostname === "mainnet.helius-rpc.com") {
        if (heliusThrowsAbort) throw new DOMException("private timeout diagnostic", "AbortError");
        if (heliusStatus !== 200) {
          const responseBody = new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(encoder.encode("sensitive Helius provider diagnostic"));
            },
            cancel() {
              providerBodyCancelled = true;
            },
          });
          return new Response(responseBody, { status: heliusStatus });
        }
        return jsonResponse({ jsonrpc: "2.0", id: 1, result: "ok" });
      }
      return jsonResponse({ message: "unexpected mocked URL" }, 404);
    };

    try {
      const { handleIziProviderCredentialsRequest } = await import("./index.ts");
      const invoke = (body: string, options: Parameters<typeof makeRequest>[0] = {}) =>
        handleIziProviderCredentialsRequest(makeRequest({ body, ...options }));
      const action = (name: string, params: Record<string, unknown> = {}, extra: Record<string, unknown> = {}) =>
        JSON.stringify({ action: name, params, ...extra });

      // CORS and method checks happen before Auth/Vault/provider access.
      calls.length = 0;
      const preflight = await handleIziProviderCredentialsRequest(makeRequest({ method: "OPTIONS" }));
      assertEquals(preflight.status, 204);
      assertEquals(preflight.headers.get("access-control-allow-origin"), ORIGIN);
      assertEquals(calls.length, 0);

      calls.length = 0;
      const blockedOrigin = await handleIziProviderCredentialsRequest(
        makeRequest({ origin: "https://attacker.example" }),
      );
      assertEquals(blockedOrigin.status, 403);
      assertEquals((await blockedOrigin.json()).code, "ORIGIN_NOT_ALLOWED");
      assertEquals(calls.length, 0);

      calls.length = 0;
      const wrongMethod = await handleIziProviderCredentialsRequest(makeRequest({ method: "GET" }));
      assertEquals(wrongMethod.status, 405);
      assertEquals((await wrongMethod.json()).code, "POST_REQUIRED");
      assertEquals(calls.length, 0);

      calls.length = 0;
      const missingBearer = await handleIziProviderCredentialsRequest(
        makeRequest({ authorization: null }),
      );
      assertEquals(missingBearer.status, 401);
      assertEquals((await missingBearer.json()).code, "OWNER_SESSION_REQUIRED");
      assertEquals(calls.length, 0);

      // Only Auth app_metadata grants the owner role; editable user_metadata is ignored.
      calls.length = 0;
      authUser = {
        id: OWNER_ID,
        app_metadata: {},
        user_metadata: { project_role: "izi_owner_console" },
      };
      const roleSpoof = await handleIziProviderCredentialsRequest(makeRequest());
      assertEquals(roleSpoof.status, 403);
      assertEquals((await roleSpoof.json()).code, "PROJECT_IZI_OWNER_REQUIRED");
      assertEquals(calls.map((call) => call.url.pathname), ["/auth/v1/user"]);

      // A verified owner session must also match the server-side single-project owner.
      calls.length = 0;
      authUser = { id: OWNER_ID, app_metadata: { project_role: "izi_owner_console" } };
      projectOwnerId = OTHER_OWNER_ID;
      const ownerMismatch = await invoke(action("helius_key_status"));
      assertEquals(ownerMismatch.status, 403);
      assertEquals((await ownerMismatch.json()).code, "PROJECT_IZI_OWNER_REQUIRED");
      assertEquals(calls.map((call) => call.url.pathname), [
        "/auth/v1/user",
        "/rest/v1/rpc/izi_get_project_izi_owner_id",
      ]);
      projectOwnerId = OWNER_ID;

      // Auth failures stop before owner lookup, Vault, or provider verification.
      calls.length = 0;
      authStatus = 401;
      const rejectedAuth = await invoke(action("helius_key_status"));
      assertEquals(rejectedAuth.status, 401);
      assertEquals((await rejectedAuth.json()).code, "OWNER_SESSION_INVALID");
      assertEquals(calls.map((call) => call.url.pathname), ["/auth/v1/user"]);
      authStatus = 200;

      // Request parsing is bounded; invalid and oversized bodies never verify/store a key.
      calls.length = 0;
      const malformed = await invoke("{not-json");
      assertEquals(malformed.status, 400);
      assertEquals((await malformed.json()).code, "INVALID_JSON");
      assertEquals(calls.some((call) => call.url.hostname === "mainnet.helius-rpc.com"), false);

      calls.length = 0;
      const declaredOversized = await invoke("{}", { contentLength: "4097" });
      assertEquals(declaredOversized.status, 413);
      assertEquals((await declaredOversized.json()).code, "REQUEST_TOO_LARGE");
      assertEquals(calls.some((call) => call.url.hostname === "mainnet.helius-rpc.com"), false);

      calls.length = 0;
      const streamedOversized = await invoke("x".repeat(4097));
      assertEquals(streamedOversized.status, 413);
      assertEquals((await streamedOversized.json()).code, "REQUEST_TOO_LARGE");
      assertEquals(calls.some((call) => call.url.hostname === "mainnet.helius-rpc.com"), false);

      // Status returns only a boolean, never the raw Vault key.
      calls.length = 0;
      savedApiKey = VAULT_KEY_CANARY;
      const statusResponse = await invoke(action("helius_key_status", { owner_id: OTHER_OWNER_ID }));
      assertEquals(statusResponse.status, 200);
      const statusBody = await statusResponse.json();
      assertEquals(statusBody, { ok: true, configured: true });
      const statusCalls = calls.filter((call) => call.url.pathname.startsWith("/rest/v1/rpc/"));
      assertEquals(statusCalls.map((call) => call.url.pathname.split("/").pop()), [
        "izi_get_project_izi_owner_id",
        "izi_get_helius_api_key",
      ]);
      assertEquals(JSON.stringify(statusBody).includes(VAULT_KEY_CANARY), false);
      assertEquals(JSON.parse(statusCalls[1].body).p_owner_id, OWNER_ID);

      // Reject malformed keys before contacting Helius or attempting Vault writes.
      calls.length = 0;
      const invalidKey = await invoke(action("configure_helius_key", { api_key: "not valid!" }));
      assertEquals(invalidKey.status, 400);
      assertEquals((await invalidKey.json()).code, "HELIUS_API_KEY_FORMAT_INVALID");
      assertEquals(calls.some((call) => call.url.hostname === "mainnet.helius-rpc.com"), false);
      assertEquals(calls.some((call) => call.url.pathname.endsWith("/izi_set_helius_api_key")), false);

      // A valid key is verified first, then written using only the server credential.
      calls.length = 0;
      heliusStatus = 200;
      heliusThrowsAbort = false;
      const configure = await invoke(action("configure_helius_key", {
        api_key: HELIUS_API_KEY,
        owner_id: OTHER_OWNER_ID,
      }));
      assertEquals(configure.status, 200);
      const configureBody = await configure.json();
      assertEquals(configureBody, { ok: true, configured: true, stored: "supabase_vault" });
      const configureCalls = calls;
      assertEquals(configureCalls.map((call) => call.url.pathname), [
        "/auth/v1/user",
        "/rest/v1/rpc/izi_get_project_izi_owner_id",
        "/",
        "/rest/v1/rpc/izi_set_helius_api_key",
      ]);
      const authCall = configureCalls[0];
      assertEquals(authCall.method, "GET");
      assertEquals(authCall.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(authCall.headers.get("authorization"), "Bearer " + USER_BEARER);
      const heliusCall = configureCalls[2];
      assertEquals(heliusCall.url.hostname, "mainnet.helius-rpc.com");
      assertEquals(heliusCall.method, "POST");
      assertEquals(heliusCall.url.searchParams.get("api-key"), HELIUS_API_KEY);
      assertEquals(heliusCall.headers.has("apikey"), false);
      assertEquals(heliusCall.headers.has("authorization"), false);
      const setCall = configureCalls[3];
      assertEquals(setCall.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(setCall.headers.has("authorization"), false);
      assertEquals(JSON.parse(setCall.body), {
        p_owner_id: OWNER_ID,
        p_api_key: HELIUS_API_KEY,
      });
      const configureJson = JSON.stringify(configureBody);
      assertEquals(configureJson.includes(HELIUS_API_KEY), false);
      assertEquals(configureJson.includes(SERVICE_ROLE_KEY), false);
      assertEquals(configureJson.includes(VAULT_KEY_CANARY), false);

      // Provider rejections cancel the response body, never store the key, and expose only a safe code.
      for (const statusCode of [401, 402, 403, 429]) {
        calls.length = 0;
        heliusStatus = statusCode;
        providerBodyCancelled = false;
        savedApiKey = null;
        const rejected = await invoke(action("configure_helius_key", { api_key: HELIUS_API_KEY }));
        assertEquals(rejected.status, 400);
        const rejectedBody = await rejected.json();
        assertEquals(rejectedBody.code,
          "HELIUS_KEY_VERIFICATION_FAILED_HTTP_" + statusCode + "_CODE_unknown");
        assertEquals(providerBodyCancelled, true);
        assertEquals(calls.some((call) => call.url.pathname.endsWith("/izi_set_helius_api_key")), false);
        const serialized = JSON.stringify(rejectedBody);
        assertEquals(serialized.includes(HELIUS_API_KEY), false);
        assertEquals(serialized.includes("sensitive Helius provider diagnostic"), false);
        const vaultCalls = calls.filter((call) => call.url.pathname.startsWith("/rest/v1/rpc/"));
        for (const call of vaultCalls) assertEquals(call.headers.get("apikey"), SERVICE_ROLE_KEY);
      }

      // Timeouts are sanitized at the handler boundary and cannot persist credentials.
      calls.length = 0;
      heliusStatus = 200;
      heliusThrowsAbort = true;
      const timedOut = await invoke(action("configure_helius_key", { api_key: HELIUS_API_KEY }));
      assertEquals(timedOut.status, 400);
      const timeoutBody = await timedOut.json();
      assertEquals(timeoutBody.code, "HELIUS_VERIFY_TIMEOUT");
      assertEquals(calls.some((call) => call.url.pathname.endsWith("/izi_set_helius_api_key")), false);
      assertEquals(JSON.stringify(timeoutBody).includes(HELIUS_API_KEY), false);
      heliusThrowsAbort = false;

      // Vault failures are reduced to stable public codes, even when the RPC body contains diagnostics.
      calls.length = 0;
      vaultFailures = new Map([["izi_get_helius_api_key", 403]]);
      const statusFailure = await invoke(action("helius_key_status"));
      assertEquals(statusFailure.status, 503);
      const statusFailureBody = await statusFailure.json();
      assertEquals(statusFailureBody.code, "HELIUS_VAULT_STATUS_FAILED");
      assertEquals(JSON.stringify(statusFailureBody).includes("sensitive Vault diagnostic"), false);
      vaultFailures = new Map([["izi_set_helius_api_key", 500]]);
      const writeFailure = await invoke(action("configure_helius_key", { api_key: HELIUS_API_KEY }));
      assertEquals(writeFailure.status, 503);
      assertEquals((await writeFailure.json()).code, "HELIUS_VAULT_WRITE_FAILED");
      vaultFailures = new Map([["izi_delete_helius_api_key", 500]]);
      const deleteFailure = await invoke(action("disconnect_helius_key"));
      assertEquals(deleteFailure.status, 503);
      const deleteFailureBody = await deleteFailure.json();
      assertEquals(deleteFailureBody.code, "HELIUS_VAULT_DELETE_FAILED");
      assertEquals(JSON.stringify(deleteFailureBody).includes("sensitive Vault diagnostic"), false);
      vaultFailures = new Map();

      // Disconnect is owner-scoped and does not send the user bearer to the Vault RPC.
      calls.length = 0;
      const disconnect = await invoke(action("disconnect_helius_key", { owner_id: OTHER_OWNER_ID }));
      assertEquals(disconnect.status, 200);
      assertEquals(await disconnect.json(), { ok: true, configured: false });
      const deleteCall = calls.find((call) => call.url.pathname.endsWith("/izi_delete_helius_api_key"));
      assertEquals(deleteCall?.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(deleteCall?.headers.has("authorization"), false);
      assertEquals(JSON.parse(deleteCall?.body ?? "{}").p_owner_id, OWNER_ID);
      assertEquals(savedApiKey, null);

      // Unknown actions cannot fall through into any privileged RPC.
      calls.length = 0;
      const unknown = await invoke(action("arbitrary_rpc", { api_key: HELIUS_API_KEY }));
      assertEquals(unknown.status, 400);
      assertEquals((await unknown.json()).code, "ACTION_NOT_ALLOWED");
      assertEquals(calls.some((call) => call.url.pathname.endsWith("/izi_set_helius_api_key")), false);
    } finally {
      globalThis.fetch = originalFetch;
      for (const [name, value] of priorEnv) {
        if (value === undefined) Deno.env.delete(name);
        else Deno.env.set(name, value);
      }
    }
  },
});
