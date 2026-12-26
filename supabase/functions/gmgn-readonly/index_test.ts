import { assertEquals, assertStringIncludes } from "jsr:@std/assert@1";
import { handleGmgnReadonlyRequest } from "./index.ts";

const USER_ID = "11111111-1111-4111-8111-111111111111";
const USER_JWT = "test-user.header.signature";
const PUBLISHABLE_KEY = "sb_publishable_integration_test";
const SERVICE_ROLE_KEY = "test-only-service-role-secret";
const GMGN_API_KEY = "test-only-gmgn-readonly-key";

type Mode = "auth_rejected" | "vault_rejected" | "provider_rejected" | "success";
type CallKind = "auth" | "vault" | "provider" | "postgrest";

interface OutboundCall {
  kind: CallKind;
  url: URL;
  method: string;
  headers: Headers;
  body: string | null;
}

function makeRequest(): Request {
  return new Request("http://127.0.0.1/functions/v1/gmgn-readonly", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${USER_JWT}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      action: "token_info",
      params: {
        chain: "sol",
        address: "So11111111111111111111111111111111111111112",
      },
    }),
  });
}

Deno.test({
  name: "GMGN handler integration: Auth -> Vault -> provider -> RLS persistence",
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
      else if (url.pathname === "/rest/v1/rpc/izi_get_gmgn_api_key") kind = "vault";
      else if (url.hostname === "openapi.gmgn.ai") kind = "provider";
      else if (url.pathname === "/rest/v1/gmgn_token_intelligence_snapshots") kind = "postgrest";
      else throw new Error("Unexpected outbound request in offline integration test.");

      calls.push({ kind, url, method, headers, body });

      if (kind === "auth") {
        if (mode === "auth_rejected") {
          return new Response('{"message":"invalid session"}', { status: 401 });
        }
        return new Response(JSON.stringify({
          id: USER_ID,
          app_metadata: {},
          user_metadata: {},
        }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (kind === "vault") {
        if (mode === "vault_rejected") {
          return new Response("sensitive database diagnostic must not escape", { status: 403 });
        }
        return new Response(JSON.stringify(GMGN_API_KEY), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (kind === "provider") {
        if (mode === "provider_rejected") {
          return new Response("sensitive provider diagnostic must not escape", { status: 429 });
        }
        return new Response(JSON.stringify({
          code: 0,
          data: {
            address: "So11111111111111111111111111111111111111112",
            symbol: "TEST",
            price_usd: 1,
          },
        }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      return new Response(null, { status: 201 });
    };

    try {
      mode = "auth_rejected";
      calls.length = 0;
      const authRejected = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(authRejected.status, 401);
      assertEquals(calls.map((call) => call.kind), ["auth"]);

      mode = "vault_rejected";
      calls.length = 0;
      const vaultRejected = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(vaultRejected.status, 502);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault"]);
      assertEquals(JSON.parse(calls[1].body ?? "{}").p_owner_id, USER_ID);
      assertEquals(calls[1].headers.get("authorization"), `Bearer ${SERVICE_ROLE_KEY}`);

      mode = "provider_rejected";
      calls.length = 0;
      const providerRejected = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(providerRejected.status, 429);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault", "provider"]);

      mode = "success";
      calls.length = 0;
      const success = await handleGmgnReadonlyRequest(makeRequest());
      assertEquals(success.status, 200);
      assertEquals(calls.map((call) => call.kind), ["auth", "vault", "provider", "postgrest"]);

      const authCall = calls[0];
      assertEquals(authCall.method, "GET");
      assertEquals(authCall.url.href, "https://projectref.supabase.co/auth/v1/user");
      assertEquals(authCall.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(authCall.headers.get("authorization"), `Bearer ${USER_JWT}`);

      const vaultCall = calls[1];
      assertEquals(vaultCall.method, "POST");
      assertEquals(vaultCall.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(vaultCall.headers.get("authorization"), `Bearer ${SERVICE_ROLE_KEY}`);
      assertEquals(JSON.parse(vaultCall.body ?? "{}").p_owner_id, USER_ID);

      const providerCall = calls[2];
      assertEquals(providerCall.method, "GET");
      assertStringIncludes(providerCall.url.pathname, "/v1/token/info");
      assertEquals(providerCall.headers.get("x-apikey"), GMGN_API_KEY);

      const postgrestCall = calls[3];
      assertEquals(postgrestCall.method, "POST");
      assertEquals(postgrestCall.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(postgrestCall.headers.get("authorization"), `Bearer ${USER_JWT}`);
      assertEquals(postgrestCall.headers.get("authorization") === `Bearer ${SERVICE_ROLE_KEY}`, false);
      assertEquals(postgrestCall.headers.get("prefer"), "resolution=ignore-duplicates,return=minimal");

      const persistedRows = JSON.parse(postgrestCall.body ?? "[]") as Array<Record<string, unknown>>;
      assertEquals(persistedRows.length, 1);
      assertEquals(persistedRows[0].owner_id, USER_ID);
      assertEquals(typeof persistedRows[0].event_key, "string");

      const result = await success.json();
      assertEquals(result.ok, true);
      assertEquals(result.persisted_rows, 1);
      assertEquals(result.persistence, "completed_or_not_applicable");
    } finally {
      globalThis.fetch = originalFetch;
      for (const [name, value] of previousEnv) {
        if (value === undefined) Deno.env.delete(name);
        else Deno.env.set(name, value);
      }
    }
  },
});
