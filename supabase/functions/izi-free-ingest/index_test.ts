import { assertEquals, assertStringIncludes } from "jsr:@std/assert@1";

const OWNER_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_OWNER_ID = "22222222-2222-4222-8222-222222222222";
const USER_JWT = "test-user.header.signature";
const PUBLISHABLE_KEY = "sb_publishable_integration_test";
const SERVICE_ROLE_KEY = "test-only-service-role-secret";
const ORIGIN = "http://localhost:3000";
const PROJECT_URL = "http://127.0.0.1:54321";
const MINT = "11111111111111111111111111111111";
const WSOL = "So11111111111111111111111111111111111111112";

interface RecordedCall {
  url: URL;
  method: string;
  headers: Headers;
  body: string | null;
}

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
  headers?: Record<string, string>;
} = {}): Request {
  const headers = new Headers({
    Origin: options.origin ?? ORIGIN,
    ...(options.authorization === null ? {} : {
      Authorization: options.authorization ?? "Bearer " + USER_JWT,
    }),
    ...options.headers,
  });
  return new Request(PROJECT_URL + "/functions/v1/izi-free-ingest", {
    method: options.method ?? "POST",
    headers,
    body: options.method === "GET" || options.method === "OPTIONS" ? undefined : options.body,
  });
}

Deno.test({
  name: "IZI free-ingest handler integration: owner authorization, market fallback, optional Helius snapshots and provider rejection",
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
    let ownerLookupValue: string = OWNER_ID;
    let cleanupFails = false;
    let runCreateFails = false;
    let dexPaprikaStatus = 200;
    let providerErrorBodyCancelled = false;
    let heliusApiKey: string | null = null;
    let heliusHttpStatus = 200;
    let heliusErrorBodyCancelled = false;
    const HELIUS_API_KEY = "test-only-helius-key-never-persist";
    const WALLET_OWNER = "FixtureWalletOwner111111111111111111111111111";
    const TOKEN_ACCOUNT = "FixtureTokenAccount1111111111111111111111";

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

    globalThis.fetch = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
      const url = input instanceof Request
        ? new URL(input.url)
        : input instanceof URL
        ? new URL(input.href)
        : new URL(String(input));
      const method = init.method ?? (input instanceof Request ? input.method : "GET");
      const headers = new Headers(init.headers ?? (input instanceof Request ? input.headers : undefined));
      const body = typeof init.body === "string" ? init.body : null;
      calls.push({ url, method, headers, body });

      if (url.hostname === "mainnet.helius-rpc.com") {
        if (heliusHttpStatus !== 200) {
          const errorBody = new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(new TextEncoder().encode("sensitive Helius provider diagnostic"));
            },
            cancel() { heliusErrorBodyCancelled = true; },
          });
          return new Response(errorBody, { status: heliusHttpStatus });
        }
        const rpcRequest = JSON.parse(body ?? "{}") as Record<string, unknown>;
        const rpcMethod = rpcRequest.method;
        if (rpcMethod === "getTokenLargestAccounts") {
          return jsonResponse({
            jsonrpc: "2.0", id: "izi",
            result: { value: [{ address: TOKEN_ACCOUNT, amount: "600", decimals: 2, uiAmount: 6 }] },
          });
        }
        if (rpcMethod === "getMultipleAccounts") {
          return jsonResponse({
            jsonrpc: "2.0", id: "izi",
            result: {
              value: [{
                data: {
                  parsed: {
                    info: {
                      owner: WALLET_OWNER,
                      tokenAmount: { amount: "600", decimals: 2, uiAmount: 6 },
                    },
                  },
                },
              }],
            },
          });
        }
        if (rpcMethod === "getTokenSupply") {
          return jsonResponse({
            jsonrpc: "2.0", id: "izi",
            result: { value: { amount: "1000", decimals: 2, uiAmount: 10 } },
          });
        }
        if (rpcMethod === "getTransactionsForAddress") {
          const now = Math.floor(Date.now() / 1000);
          const transaction = (
            blockTime: number,
            slot: number,
            signature: string,
            before: string,
            after: string,
          ) => ({
            blockTime,
            slot,
            transaction: { signatures: [signature] },
            meta: {
              preTokenBalances: [{
                mint: MINT, owner: WALLET_OWNER,
                uiTokenAmount: { amount: before, decimals: 2 },
              }],
              postTokenBalances: [{
                mint: MINT, owner: WALLET_OWNER,
                uiTokenAmount: { amount: after, decimals: 2 },
              }],
            },
          });
          return jsonResponse({
            jsonrpc: "2.0", id: "izi",
            result: {
              data: [
                transaction(now - 3540, 100, "fixture-signature-early", "0", "10"),
                transaction(now - 1800, 101, "fixture-signature-recent", "10", "20"),
              ],
              paginationToken: null,
            },
          });
        }
        throw new Error("Unexpected mocked Helius method: " + String(rpcMethod));
      }

      if (url.pathname === "/auth/v1/user") {
        return authStatus === 200
          ? jsonResponse(authUser)
          : new Response("sensitive auth diagnostic", { status: authStatus });
      }

      if (url.pathname === "/rest/v1/rpc/izi_get_project_izi_owner_id") {
        return jsonResponse(ownerLookupValue);
      }
      if (url.pathname === "/rest/v1/rpc/izi_get_helius_api_key") {
        return jsonResponse(heliusApiKey);
      }

      if (url.pathname === "/rest/v1/izi_onchain_snapshots" && method === "DELETE") {
        return cleanupFails
          ? new Response(null, { status: 403 })
          : new Response(null, { status: 204 });
      }
      if (url.pathname === "/rest/v1/izi_ingestion_runs" && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      if (url.pathname === "/rest/v1/izi_ingestion_runs" && method === "POST") {
        return runCreateFails
          ? new Response(null, { status: 500 })
          : new Response(null, { status: 201 });
      }
      if (url.pathname === "/rest/v1/izi_ingestion_runs" && method === "PATCH") {
        return new Response(null, { status: 204 });
      }
      if (url.pathname === "/rest/v1/izi_onchain_snapshots" && method === "POST") {
        return new Response(null, { status: 201 });
      }

      if (url.hostname === "api.dexscreener.com" && url.pathname === "/token-profiles/latest/v1") {
        return jsonResponse([{ chainId: "solana", tokenAddress: MINT }]);
      }
      if (url.hostname === "api.dexscreener.com" && url.pathname === "/token-boosts/latest/v1") {
        return jsonResponse([]);
      }
      if (url.hostname === "api.dexscreener.com" && url.pathname.startsWith("/tokens/v1/solana/")) {
        return jsonResponse([{
          chainId: "solana",
          dexId: "raydium",
          pairAddress: "FixturePairAddress",
          baseToken: { address: MINT, name: "IZI Fixture", symbol: "IZIF" },
          quoteToken: { address: WSOL, name: "Wrapped SOL", symbol: "SOL" },
          priceUsd: "1",
          liquidity: { usd: 100000 },
          volume: { h1: 50000, h24: 200000 },
          txns: { h1: { buys: 50, sells: 20 } },
          priceChange: { h1: 1 },
          pairCreatedAt: Date.now() - 60 * 60 * 1000,
          marketCap: 1000000,
          fdv: 1200000,
        }]);
      }
      if (url.hostname === "api.geckoterminal.com" &&
          url.pathname === "/api/v2/networks/solana/new_pools") {
        return jsonResponse({ data: [], included: [] });
      }
      if (url.hostname === "api.dexpaprika.com" &&
          url.pathname === "/networks/solana/tokens/" + MINT) {
        if (dexPaprikaStatus !== 200) {
          const body = new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(new TextEncoder().encode("sensitive provider error diagnostic"));
            },
            cancel() { providerErrorBodyCancelled = true; },
          });
          return new Response(body, { status: dexPaprikaStatus });
        }
        return jsonResponse({
          id: MINT,
          name: "IZI Fixture",
          symbol: "IZIF",
          summary: {
            price_usd: 1,
            liquidity_usd: 80000,
            fdv: 1000000,
            "1h": { volume_usd: 45000, buys: 35, sells: 15 },
            "24h": { volume_usd: 180000, buys: 400, sells: 150 },
          },
          last_updated: "2026-12-26T00:00:00Z",
        });
      }
      if (url.hostname === "api.geckoterminal.com" &&
          url.pathname === "/api/v2/networks/solana/tokens/" + MINT) {
        return jsonResponse({
          data: {
            attributes: {
              address: MINT,
              name: "IZI Fixture",
              symbol: "IZIF",
              price_usd: "1.01",
              fdv_usd: "1010000",
              total_reserve_in_usd: "85000",
              volume_usd: { h24: "190000" },
            },
          },
        });
      }

      throw new Error("Unexpected mock request: " + method + " " + url.href);
    };

    try {
      const { handleIziFreeIngestRequest } = await import("./index.ts");

      // CORS and HTTP gates must reject before making outbound calls.
      calls.length = 0;
      const deniedOrigin = await handleIziFreeIngestRequest(makeRequest({ origin: "https://attacker.example" }));
      assertEquals(deniedOrigin.status, 403);
      assertEquals(calls.length, 0);

      const options = await handleIziFreeIngestRequest(makeRequest({ method: "OPTIONS" }));
      assertEquals(options.status, 204);
      assertEquals(options.headers.get("Access-Control-Allow-Origin"), ORIGIN);
      assertEquals(calls.length, 0);

      const wrongMethod = await handleIziFreeIngestRequest(makeRequest({ method: "GET" }));
      assertEquals(wrongMethod.status, 405);
      assertEquals(calls.length, 0);

      const missingBearer = await handleIziFreeIngestRequest(makeRequest({ authorization: null }));
      assertEquals(missingBearer.status, 401);
      assertEquals(calls.length, 0);

      // Auth rejection and editable user_metadata must never grant owner access.
      authStatus = 401;
      const rejectedAuth = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(rejectedAuth.status, 401);
      assertEquals(calls.map((call) => call.url.pathname), ["/auth/v1/user"]);

      calls.length = 0;
      authStatus = 200;
      authUser = {
        id: OWNER_ID,
        app_metadata: {},
        user_metadata: { project_role: "izi_owner_console" },
      };
      const spoofedRole = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(spoofedRole.status, 401);
      assertEquals(calls.map((call) => call.url.pathname), ["/auth/v1/user"]);

      // A valid Auth user must still match the unique server-side IZI owner.
      calls.length = 0;
      authUser = {
        id: OWNER_ID,
        app_metadata: { project_role: "izi_owner_console" },
        user_metadata: {},
      };
      ownerLookupValue = OTHER_OWNER_ID;
      const ownerMismatch = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(ownerMismatch.status, 403);
      assertEquals(calls.map((call) => call.url.pathname), [
        "/auth/v1/user",
        "/rest/v1/rpc/izi_get_project_izi_owner_id",
      ]);

      // Retention failure must stop before run creation or any provider request.
      calls.length = 0;
      ownerLookupValue = OWNER_ID;
      cleanupFails = true;
      const cleanupFailure = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(cleanupFailure.status, 503);
      assertEquals((await cleanupFailure.json()).code, "RETENTION_CLEANUP_FAILED");
      assertEquals(calls.map((call) => call.url.pathname), [
        "/auth/v1/user",
        "/rest/v1/rpc/izi_get_project_izi_owner_id",
        "/rest/v1/izi_onchain_snapshots",
      ]);

      // A failed run insert must not start public discovery or provider validation.
      calls.length = 0;
      cleanupFails = false;
      runCreateFails = true;
      const runCreateFailure = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(runCreateFailure.status, 502);
      assertEquals((await runCreateFailure.json()).code, "RUN_CREATE_FAILED");
      assertEquals(calls.some((call) => call.url.hostname.startsWith("api.")), false);

      // Full successful handler path: Auth -> owner lookup -> owner-scoped cleanup
      // -> run creation -> DexScreener -> free DexPaprika cross-check -> persistence.
      calls.length = 0;
      runCreateFails = false;
      const success = await handleIziFreeIngestRequest(makeRequest({
        body: JSON.stringify({ owner_id: OTHER_OWNER_ID }),
      }));
      assertEquals(success.status, 200);
      const result = await success.json();
      assertEquals(result.ok, true);
      assertEquals(result.status, "succeeded");
      assertEquals(result.candidates_found, 1);
      assertEquals(result.label_mode, "izi_derived_not_gmgn");
      assertEquals(result.data_mode, "dexscreener_plus_dexpaprika_plus_geckoterminal");
      assertEquals(result.market_screening_summary.eligible_watch_candidates, 1);

      const authCall = calls.find((call) => call.url.pathname === "/auth/v1/user");
      assertEquals(authCall?.method, "GET");
      assertEquals(authCall?.headers.get("apikey"), PUBLISHABLE_KEY);
      assertEquals(authCall?.headers.get("authorization"), "Bearer " + USER_JWT);

      const rpcCall = calls.find((call) =>
        call.url.pathname === "/rest/v1/rpc/izi_get_project_izi_owner_id"
      );
      assertEquals(rpcCall?.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(rpcCall?.headers.has("authorization"), false);

      const cleanupCalls = calls.filter((call) => call.method === "DELETE");
      assertEquals(cleanupCalls.length, 2);
      for (const call of cleanupCalls) {
        assertStringIncludes(call.url.search, "owner_id=eq." + OWNER_ID);
        assertEquals(call.headers.get("apikey"), SERVICE_ROLE_KEY);
      }

      const providerCalls = calls.filter((call) => call.url.hostname.startsWith("api."));
      assertEquals(providerCalls.length, 5);
      for (const call of providerCalls) {
        assertEquals(call.headers.has("apikey"), false);
        assertEquals(call.headers.has("authorization"), false);
      }
      assertEquals(providerCalls.some((call) => call.url.hostname === "api.dexpaprika.com"), true);
      assertEquals(providerCalls.some((call) => call.url.hostname === "api.geckoterminal.com"), true);

      const runCreate = calls.find((call) =>
        call.url.pathname === "/rest/v1/izi_ingestion_runs" && call.method === "POST"
      );
      assertEquals(runCreate?.headers.get("apikey"), SERVICE_ROLE_KEY);
      const createdRuns = JSON.parse(runCreate?.body ?? "[]") as Array<Record<string, unknown>>;
      assertEquals(createdRuns.length, 1);
      assertEquals(createdRuns[0].owner_id, OWNER_ID);
      assertEquals(typeof createdRuns[0].run_id, "string");
      assertEquals(result.run_id, createdRuns[0].run_id);

      const snapshotCalls = calls.filter((call) =>
        call.url.pathname === "/rest/v1/izi_onchain_snapshots" && call.method === "POST"
      );
      assertEquals(snapshotCalls.length, 2);
      const snapshotRows = snapshotCalls.flatMap((call) =>
        JSON.parse(call.body ?? "[]") as Array<Record<string, unknown>>
      );
      assertEquals(snapshotRows.length, 2);
      for (const row of snapshotRows) {
        assertEquals(row.owner_id, OWNER_ID);
        assertEquals(row.run_id, result.run_id);
        assertEquals(row.chain, "solana");
        assertEquals(typeof row.event_key, "string");
        assertEquals((row.event_key as string).length, 64);
        assertEquals(row.record_index, 0);
        assertEquals(row.record_json !== null, true);
      }
      const marketSnapshot = snapshotRows.find((row) => row.provider === "dexscreener");
      const marketRecord = (marketSnapshot?.record_json as Record<string, unknown>)?.record as Record<string, unknown>;
      assertEquals(marketSnapshot?.dataset, "market_candidates");
      assertEquals(marketRecord.token_address, MINT);
      assertEquals((marketRecord.screening as Record<string, unknown>).status, "WATCH");

      const validationSnapshot = snapshotRows.find((row) => row.provider === "dexpaprika");
      const validationRecord = (validationSnapshot?.record_json as Record<string, unknown>)?.record as Record<string, unknown>;
      assertEquals(validationSnapshot?.dataset, "market_validation");
      assertEquals(validationRecord.provider, "dexpaprika");
      assertEquals(validationRecord.verification_status, "INDEPENDENT_MARKET_DATA");
      assertEquals((validationRecord.price_comparison as Record<string, unknown>).status, "CLOSE");

      const vaultRead = calls.find((call) =>
        call.url.pathname === "/rest/v1/rpc/izi_get_helius_api_key"
      );
      assertEquals(vaultRead?.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(result.datasets.some((item: Record<string, unknown>) =>
        item.dataset === "wallet_analysis" && item.status === "awaiting_free_helius_key"
      ), true);
      assertEquals(calls.some((call) => call.url.hostname.includes("helius")), false);

      const finalUpdate = calls.find((call) =>
        call.url.pathname === "/rest/v1/izi_ingestion_runs" && call.method === "PATCH"
      );
      assertEquals(finalUpdate?.headers.get("apikey"), SERVICE_ROLE_KEY);
      const runPatch = JSON.parse(finalUpdate?.body ?? "{}") as Record<string, unknown>;
      assertEquals(runPatch.owner_id, undefined);
      assertEquals(runPatch.status, "succeeded");
      const resultJson = runPatch.result_json as Record<string, unknown>;
      assertEquals(resultJson.candidates_found, 1);
      assertEquals((resultJson.datasets as unknown[]).length >= 3, true);

      const serializedResult = JSON.stringify(result);
      assertEquals(serializedResult.includes(SERVICE_ROLE_KEY), false);
      assertEquals(serializedResult.includes(PUBLISHABLE_KEY), false);

      // A public-provider 429 must cancel its untrusted body and use the
      // independent keyless GeckoTerminal fallback without fabricating values.
      calls.length = 0;
      dexPaprikaStatus = 429;
      providerErrorBodyCancelled = false;
      const fallbackResponse = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(fallbackResponse.status, 200);
      const fallbackResult = await fallbackResponse.json();
      assertEquals(fallbackResult.ok, true);
      assertEquals(fallbackResult.status, "partial");
      assertEquals(fallbackResult.candidates_found, 1);
      assertEquals(providerErrorBodyCancelled, true);

      const fallbackProviderCalls = calls.filter((call) => call.url.hostname.startsWith("api."));
      assertEquals(fallbackProviderCalls.some((call) => call.url.hostname === "api.dexpaprika.com"), true);
      assertEquals(fallbackProviderCalls.some((call) =>
        call.url.hostname === "api.geckoterminal.com" &&
        call.url.pathname === "/api/v2/networks/solana/tokens/" + MINT
      ), true);
      for (const call of fallbackProviderCalls) {
        assertEquals(call.headers.has("apikey"), false);
        assertEquals(call.headers.has("authorization"), false);
      }

      const fallbackDatasets = fallbackResult.datasets as Array<Record<string, unknown>>;
      const primaryValidation = fallbackDatasets.find((item) => item.dataset === "market_validation");
      assertEquals(primaryValidation?.provider, "dexpaprika");
      assertEquals(primaryValidation?.ok, false);
      assertEquals(primaryValidation?.status, "fallback_used");
      assertEquals(primaryValidation?.failed_primary, 1);
      const fallbackDataset = fallbackDatasets.find((item) => item.dataset === "market_validation_fallback");
      assertEquals(fallbackDataset?.provider, "geckoterminal");
      assertEquals(fallbackDataset?.ok, true);
      assertEquals(fallbackDataset?.rows, 1);

      const fallbackSnapshotCalls = calls.filter((call) =>
        call.url.pathname === "/rest/v1/izi_onchain_snapshots" && call.method === "POST"
      );
      const fallbackSnapshotRows = fallbackSnapshotCalls.flatMap((call) =>
        JSON.parse(call.body ?? "[]") as Array<Record<string, unknown>>
      );
      const geckoValidation = fallbackSnapshotRows.find((row) =>
        row.provider === "geckoterminal" && row.dataset === "market_validation"
      );
      const geckoRecord = (geckoValidation?.record_json as Record<string, unknown>)?.record as Record<string, unknown>;
      assertEquals(geckoRecord.provider, "geckoterminal");
      assertEquals(geckoRecord.verification_status, "INDEPENDENT_MARKET_DATA");
      assertEquals(geckoRecord.fallback_reason, "UPSTREAM_HTTP_429");
      assertEquals(geckoRecord.price_usd, 1.01);
      assertEquals(JSON.stringify(fallbackResult).includes("sensitive provider error diagnostic"), false);
      assertEquals(JSON.stringify(fallbackSnapshotRows).includes("sensitive provider error diagnostic"), false);

      const fallbackRunUpdate = calls.find((call) =>
        call.url.pathname === "/rest/v1/izi_ingestion_runs" && call.method === "PATCH"
      );
      const fallbackRunPatch = JSON.parse(fallbackRunUpdate?.body ?? "{}") as Record<string, unknown>;
      assertEquals(fallbackRunPatch.status, "partial");
      assertEquals((fallbackResult.datasets as unknown[]).length >= 4, true);

      // When an optional Helius key is present, test the real handler's wallet
      // enrichment path and verify owner/run-scoped holder and wallet snapshots.
      calls.length = 0;
      dexPaprikaStatus = 200;
      heliusApiKey = HELIUS_API_KEY;
      heliusHttpStatus = 200;
      heliusErrorBodyCancelled = false;
      const heliusSuccessResponse = await handleIziFreeIngestRequest(makeRequest());
      assertEquals(heliusSuccessResponse.status, 200);
      const heliusSuccess = await heliusSuccessResponse.json();
      assertEquals(heliusSuccess.ok, true);
      assertEquals(heliusSuccess.status, "succeeded");
      assertEquals(heliusSuccess.data_mode, "dexscreener_plus_dexpaprika_plus_geckoterminal_plus_helius");

      const heliusVaultRead = calls.find((call) =>
        call.url.pathname === "/rest/v1/rpc/izi_get_helius_api_key"
      );
      assertEquals(heliusVaultRead?.headers.get("apikey"), SERVICE_ROLE_KEY);
      assertEquals(heliusVaultRead?.headers.has("authorization"), false);
      assertEquals(JSON.parse(heliusVaultRead?.body ?? "{}").p_owner_id, OWNER_ID);

      const heliusCalls = calls.filter((call) => call.url.hostname === "mainnet.helius-rpc.com");
      assertEquals(heliusCalls.map((call) => JSON.parse(call.body ?? "{}").method), [
        "getTokenLargestAccounts",
        "getMultipleAccounts",
        "getTokenSupply",
        "getTransactionsForAddress",
      ]);
      assertEquals(heliusCalls.length, 4);
      for (const call of heliusCalls) {
        assertEquals(call.method, "POST");
        assertEquals(call.url.searchParams.get("api-key"), HELIUS_API_KEY);
        assertEquals(call.headers.get("content-type"), "application/json");
        assertEquals(call.headers.has("apikey"), false);
        assertEquals(call.headers.has("authorization"), false);
      }
      const historyRequest = JSON.parse(heliusCalls[3].body ?? "{}") as Record<string, unknown>;
      const historyParams = historyRequest.params as unknown[];
      assertEquals(historyParams[0], WALLET_OWNER);
      assertEquals((historyParams[1] as Record<string, unknown>).sortOrder, "asc");
      assertEquals(
        (((historyParams[1] as Record<string, unknown>).filters as Record<string, unknown>)
          .tokenTransfer as Record<string, unknown>).mint,
        MINT,
      );

      const heliusWriteCalls = calls.filter((call) =>
        call.url.pathname === "/rest/v1/izi_onchain_snapshots" && call.method === "POST"
      );
      const heliusPersistedRows = heliusWriteCalls.flatMap((call) =>
        JSON.parse(call.body ?? "[]") as Array<Record<string, unknown>>
      );
      const holderSnapshot = heliusPersistedRows.find((row) =>
        row.provider === "helius" && row.dataset === "largest_holders"
      );
      const walletSnapshot = heliusPersistedRows.find((row) =>
        row.provider === "helius" && row.dataset === "wallet_activity"
      );
      const walletSignalSnapshot = heliusPersistedRows.find((row) =>
        row.provider === "izi" && row.dataset === "wallet_signals"
      );
      assertEquals(holderSnapshot !== undefined, true);
      assertEquals(walletSnapshot !== undefined, true);
      assertEquals(walletSignalSnapshot !== undefined, true);
      for (const row of [holderSnapshot!, walletSnapshot!, walletSignalSnapshot!]) {
        assertEquals(row.owner_id, OWNER_ID);
        assertEquals(row.run_id, heliusSuccess.run_id);
        assertEquals(row.chain, "solana");
        assertEquals(typeof row.event_key, "string");
        assertEquals((row.event_key as string).length, 64);
      }
      const holderRecord = (holderSnapshot?.record_json as Record<string, unknown>).record as Record<string, unknown>;
      assertEquals(holderRecord.token_address, MINT);
      assertEquals(holderRecord.owner, WALLET_OWNER);
      assertEquals(holderRecord.raw_amount, "600");
      assertEquals(holderRecord.mint_decimals, 2);
      assertEquals(holderRecord.percentage_of_supply_in_largest_account_sample, 60);

      const walletRecord = (walletSnapshot?.record_json as Record<string, unknown>).record as Record<string, unknown>;
      assertEquals(walletRecord.token_address, MINT);
      assertEquals(walletRecord.wallet, WALLET_OWNER);
      assertEquals(walletRecord.analysis_completeness, "complete_sample");
      assertEquals(walletRecord.analysis_completeness_scope, "bounded_sample_only_not_lifetime_history");
      assertEquals(walletRecord.positive_token_balance_changes_in_recent_sample, 2);
      assertEquals(walletRecord.net_raw_token_delta_in_recent_sample, "20");
      assertEquals(walletRecord.historical_window_has_more, false);
      assertEquals(walletRecord.recent_window_has_more, false);
      assertEquals(walletRecord.candidate_tags, [
        "early_entry_candidate",
        "repeat_positive_balance_inflow_candidate",
      ]);
      assertEquals((walletRecord.evidence_signatures as string[]).length, 2);

      const walletSignalRecord = (walletSignalSnapshot?.record_json as Record<string, unknown>).record as Record<string, unknown>;
      assertEquals(walletSignalRecord.token_address, MINT);
      assertEquals(walletSignalRecord.distinct_owners_in_largest_account_sample, 1);
      assertEquals(walletSignalRecord.holder_wallets_profiled, 1);
      const heliusSuccessDatasets = heliusSuccess.datasets as Array<Record<string, unknown>>;
      assertEquals(heliusSuccessDatasets.some((item) =>
        item.dataset === "wallet_analysis" && item.ok === true &&
        item.holders === 1 && item.wallets === 1 && item.summaries === 1
      ), true);

      const heliusRunUpdate = calls.find((call) =>
        call.url.pathname === "/rest/v1/izi_ingestion_runs" && call.method === "PATCH"
      );
      const heliusRunPatch = JSON.parse(heliusRunUpdate?.body ?? "{}") as Record<string, unknown>;
      const heliusRunResult = heliusRunPatch.result_json as Record<string, unknown>;
      assertEquals(heliusRunPatch.status, "succeeded");
      assertEquals(heliusRunResult.wallet_layer, "enabled");
      assertEquals((heliusRunResult.providers as string[]).includes("helius"), true);
      assertEquals(JSON.stringify(heliusSuccess).includes(HELIUS_API_KEY), false);
      assertEquals(JSON.stringify(heliusPersistedRows).includes(HELIUS_API_KEY), false);
      assertEquals(JSON.stringify(heliusPersistedRows).includes(SERVICE_ROLE_KEY), false);

      // HTTP 401/402/403/429 must cancel untrusted bodies, stop wallet requests
      // immediately, persist only safe failure metadata and finalize the run partial.
      for (const statusCode of [401, 402, 403, 429]) {
        calls.length = 0;
        heliusHttpStatus = statusCode;
        heliusErrorBodyCancelled = false;
        const rejectedResponse = await handleIziFreeIngestRequest(makeRequest());
        assertEquals(rejectedResponse.status, 200);
        const rejectedResult = await rejectedResponse.json();
        assertEquals(rejectedResult.status, "partial");
        assertEquals(heliusErrorBodyCancelled, true);

        const rejectedHeliusCalls = calls.filter((call) => call.url.hostname === "mainnet.helius-rpc.com");
        assertEquals(rejectedHeliusCalls.length, 1);
        assertEquals(JSON.parse(rejectedHeliusCalls[0].body ?? "{}").method, "getTokenLargestAccounts");
        const rejectedDatasets = rejectedResult.datasets as Array<Record<string, unknown>>;
        assertEquals(rejectedDatasets.some((item) =>
          item.dataset === "wallet_analysis" && item.ok === false &&
          item.error_code === "HELIUS_HTTP_" + statusCode + "_RPC_unknown"
        ), true);
        assertEquals(rejectedDatasets.some((item) =>
          item.dataset === "wallet_analysis" && item.status === "STOPPED_AFTER_PROVIDER_REJECTION"
        ), true);

        const rejectedSnapshotRows = calls.filter((call) =>
          call.url.pathname === "/rest/v1/izi_onchain_snapshots" && call.method === "POST"
        ).flatMap((call) => JSON.parse(call.body ?? "[]") as Array<Record<string, unknown>>);
        assertEquals(rejectedSnapshotRows.some((row) => row.provider === "helius"), false);
        assertEquals(JSON.stringify(rejectedResult).includes("sensitive Helius provider diagnostic"), false);
        assertEquals(JSON.stringify(rejectedSnapshotRows).includes("sensitive Helius provider diagnostic"), false);
        const rejectedRunUpdate = calls.find((call) =>
          call.url.pathname === "/rest/v1/izi_ingestion_runs" && call.method === "PATCH"
        );
        const rejectedRunPatch = JSON.parse(rejectedRunUpdate?.body ?? "{}") as Record<string, unknown>;
        assertEquals(rejectedRunPatch.status, "partial");
        assertEquals(JSON.stringify(rejectedRunPatch).includes(HELIUS_API_KEY), false);
      }
    } finally {
      globalThis.fetch = originalFetch;
      for (const [name, value] of priorEnv) {
        if (value === undefined) Deno.env.delete(name);
        else Deno.env.set(name, value);
      }
    }
  },
});
