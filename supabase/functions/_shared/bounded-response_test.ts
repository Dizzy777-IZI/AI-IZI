import { assertEquals, assertRejects } from "jsr:@std/assert@1";
import { fetchBoundedText, readBoundedText } from "./bounded-response.ts";

Deno.test("reads a response below the UTF-8 byte limit", async () => {
  const response = new Response("IZI market snapshot");
  assertEquals(await readBoundedText(response, 64), "IZI market snapshot");
});

Deno.test("enforces byte count rather than JavaScript character count", async () => {
  const response = new Response("é"); // two bytes in UTF-8
  assertEquals(await readBoundedText(response, 2), "é");
  await assertRejects(
    () => readBoundedText(new Response("é"), 1),
    Error,
    "UPSTREAM_RESPONSE_TOO_LARGE",
  );
});

Deno.test("cancels the response stream as soon as its byte budget is exceeded", async () => {
  let cancelled = false;
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      controller.enqueue(new TextEncoder().encode("1234"));
    },
    cancel() { cancelled = true; },
  });
  await assertRejects(
    () => readBoundedText(new Response(body), 3),
    Error,
    "UPSTREAM_RESPONSE_TOO_LARGE",
  );
  assertEquals(cancelled, true);
});

Deno.test("handles an empty response body and validates the limit", async () => {
  assertEquals(await readBoundedText(new Response(null), 0), "");
  await assertRejects(
    () => readBoundedText(new Response("x"), -1),
    RangeError,
    "MAX_RESPONSE_BYTES_INVALID",
  );
});


Deno.test("reads a successful response body while the request timeout remains active", async () => {
  const result = await fetchBoundedText(
    "https://example.test/rpc",
    { method: "POST" },
    64,
    "INTERNAL_BODY_TOO_LARGE",
    100,
    async () => new Response("bounded RPC result", { status: 200 }),
  );
  assertEquals(result.response.status, 200);
  assertEquals(result.text, "bounded RPC result");
});

Deno.test("cancels non-success response bodies without parsing upstream details", async () => {
  let cancelled = false;
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      controller.enqueue(new TextEncoder().encode("provider error detail"));
    },
    cancel() { cancelled = true; },
  });
  const result = await fetchBoundedText(
    "https://example.test/auth",
    { method: "GET" },
    32,
    "AUTH_BODY_TOO_LARGE",
    100,
    async () => new Response(body, { status: 429 }),
  );
  assertEquals(result.response.status, 429);
  assertEquals(result.text, "");
  assertEquals(cancelled, true);
});

Deno.test("aborts a stalled response body before the bounded-fetch timeout expires", async () => {
  let aborted = false;
  const fetcher = async (_input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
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
  };
  await assertRejects(
    () => fetchBoundedText(
      "https://example.test/rpc",
      { method: "POST" },
      64,
      "INTERNAL_BODY_TOO_LARGE",
      20,
      fetcher,
    ),
    Error,
    "UPSTREAM_TIMEOUT",
  );
  assertEquals(aborted, true);
});

Deno.test("rejects invalid timeout values before making a request", async () => {
  let called = false;
  await assertRejects(
    () => fetchBoundedText(
      "https://example.test/rpc",
      { method: "POST" },
      64,
      "INTERNAL_BODY_TOO_LARGE",
      0,
      async () => {
        called = true;
        return new Response("unused");
      },
    ),
    RangeError,
    "TIMEOUT_MS_INVALID",
  );
  assertEquals(called, false);
});
