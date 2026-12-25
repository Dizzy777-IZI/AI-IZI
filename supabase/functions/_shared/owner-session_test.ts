import { assertEquals } from "jsr:@std/assert@1";
import { isProjectIziOwnerUser, resolveSupabaseUserFromBearer } from "./owner-session.ts";

Deno.test("trusted app_metadata role authorizes the unique PROJECT IZI owner", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "11111111-1111-4111-8111-111111111111",
    app_metadata: { project_role: "izi_owner_console" },
    user_metadata: {},
  }), true);
});

Deno.test("user-editable metadata cannot grant PROJECT IZI owner privileges", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "22222222-2222-4222-8222-222222222222",
    app_metadata: {},
    user_metadata: { project_role: "izi_owner_console", workspace: "PROJECT-IZI" },
  }), false);
});

Deno.test("workspace in user_metadata is not an authorization input", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "33333333-3333-4333-8333-333333333333",
    app_metadata: { project_role: "izi_owner_console" },
    user_metadata: { workspace: "OTHER-WORKSPACE" },
  }), true);
});

Deno.test("missing, malformed, and anonymous user objects are rejected", () => {
  for (const value of [null, undefined, {}, { id: "owner", app_metadata: null }, { app_metadata: { project_role: "izi_owner_console" } }]) {
    assertEquals(isProjectIziOwnerUser(value), false);
  }
});


Deno.test("resolves bearer identity through the project Auth API", async () => {
  let capturedUrl = "";
  let capturedHeaders = new Headers();
  const user = {
    id: "11111111-1111-4111-8111-111111111111",
    app_metadata: { project_role: "izi_owner_console" },
    user_metadata: {},
  };
  const resolved = await resolveSupabaseUserFromBearer(
    "Bearer signed.header.signature",
    "https://projectref.supabase.co/",
    "sb_publishable_test-key",
    async (input, init) => {
      capturedUrl = String(input);
      capturedHeaders = new Headers(init?.headers);
      return new Response(JSON.stringify(user), { status: 200 });
    },
  );
  assertEquals(resolved, user);
  assertEquals(capturedUrl, "https://projectref.supabase.co/auth/v1/user");
  assertEquals(capturedHeaders.get("apikey"), "sb_publishable_test-key");
  assertEquals(capturedHeaders.get("authorization"), "Bearer signed.header.signature");
});

Deno.test("does not call Auth for missing or malformed bearer headers", async () => {
  let called = false;
  const fetcher = async () => {
    called = true;
    return new Response("{}", { status: 200 });
  };
  assertEquals(await resolveSupabaseUserFromBearer(null, "https://projectref.supabase.co", "key", fetcher), null);
  assertEquals(await resolveSupabaseUserFromBearer("Basic abc", "https://projectref.supabase.co", "key", fetcher), null);
  assertEquals(await resolveSupabaseUserFromBearer("Bearer", "https://projectref.supabase.co", "key", fetcher), null);
  assertEquals(called, false);
});

Deno.test("rejects Auth 401, 403, and 429 responses", async () => {
  for (const status of [401, 403, 429]) {
    const user = await resolveSupabaseUserFromBearer(
      "Bearer forged.header.signature",
      "https://projectref.supabase.co",
      "key",
      async () => new Response('{"id":"11111111-1111-4111-8111-111111111111"}', { status }),
    );
    assertEquals(user, null);
  }
});

Deno.test("rejects malformed, oversized, and stalled Auth user responses", async () => {
  const malformed = await resolveSupabaseUserFromBearer(
    "Bearer signed.header.signature",
    "https://projectref.supabase.co",
    "key",
    async () => new Response("not-json", { status: 200 }),
  );
  assertEquals(malformed, null);

  const oversized = await resolveSupabaseUserFromBearer(
    "Bearer signed.header.signature",
    "https://projectref.supabase.co",
    "key",
    async () => new Response("x".repeat(32_769), { status: 200 }),
  );
  assertEquals(oversized, null);

  let aborted = false;
  const stalled = await resolveSupabaseUserFromBearer(
    "Bearer signed.header.signature",
    "https://projectref.supabase.co",
    "key",
    async (_input, init) => {
      const signal = init?.signal;
      const body = new ReadableStream<Uint8Array>({
        pull(controller) {
          return new Promise<void>((resolve) => {
            signal?.addEventListener("abort", () => {
              aborted = true;
              controller.error(new DOMException("Aborted", "AbortError"));
              resolve();
            }, { once: true });
          });
        },
      });
      return new Response(body, { status: 200 });
    },
  );
  assertEquals(stalled, null);
  assertEquals(aborted, true);
});
