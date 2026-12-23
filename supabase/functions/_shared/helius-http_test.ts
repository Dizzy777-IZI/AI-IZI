import { assertEquals, assertRejects } from "jsr:@std/assert@1";
import { assertHeliusHttpOk } from "./helius-http.ts";
import { isHeliusAccessBlocked } from "./provider-errors.ts";

Deno.test("classifies non-JSON Helius HTTP authorization and quota failures before body parsing", async () => {
  for (const status of [401, 403, 429]) {
    let cancelled = false;
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode("<html>private provider diagnostic</html>"));
      },
      cancel() { cancelled = true; },
    });
    const response = new Response(body, { status, headers: { "Content-Type": "text/html" } });
    const error = await assertRejects(() => assertHeliusHttpOk(response), Error);
    assertEquals(error.message, "HELIUS_HTTP_" + status + "_RPC_unknown");
    assertEquals(isHeliusAccessBlocked(error), true);
    assertEquals(cancelled, true);
  }
});

Deno.test("preserves non-auth Helius 4xx and 5xx status without reading bodies", async () => {
  for (const status of [400, 402, 404, 429, 500, 502, 503, 504]) {
    const response = new Response("not-json-secret-body", { status });
    const error = await assertRejects(() => assertHeliusHttpOk(response), Error);
    assertEquals(error.message, "HELIUS_HTTP_" + status + "_RPC_unknown");
    assertEquals(error.message.includes("secret"), false);
  }
});

Deno.test("allows successful Helius responses to continue to bounded JSON parsing", async () => {
  await assertHeliusHttpOk(new Response("{\"result\":\"ok\"}", { status: 200 }));
});
