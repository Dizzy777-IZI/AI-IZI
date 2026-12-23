import { assertEquals, assertRejects } from "jsr:@std/assert@1";
import { readBoundedText } from "./bounded-response.ts";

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
