import "jsr:@supabase/functions-js/edge-runtime.d.ts";

Deno.serve((req: Request) => {
  const body = JSON.stringify({
    ok: false,
    code: "CONSOLE_DELIVERY_RETIRED",
    message: "This browser delivery route is retired because Supabase Storage serves HTML files as plain text. Use the PROJECT IZI local console file provided in the current ChatGPT conversation."
  });
  return new Response(req.method === "HEAD" ? null : body, {
    status: 410,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff"
    }
  });
});