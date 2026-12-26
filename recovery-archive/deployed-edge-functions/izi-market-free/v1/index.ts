import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const BASE = "https://api.dexscreener.com";
const CHAINS = new Set(["solana","ethereum","bsc","base","arbitrum","optimism","polygon","avalanche","sui","ton","aptos","osmosis","fantom","linea","scroll","zksync"]);
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Cache-Control": "no-store",
};
const json = (body: Record<string, unknown>, status=200) =>
  new Response(JSON.stringify(body), {status, headers:{...CORS,"Content-Type":"application/json; charset=utf-8"}});

function str(v: unknown, name: string, max=160): string {
  if (typeof v !== "string" || !v.trim() || v.length > max) throw new Error("Invalid " + name);
  return v.trim();
}
function chain(v: unknown): string {
  const c = str(v, "chain", 32).toLowerCase();
  if (!CHAINS.has(c)) throw new Error("Unsupported chain");
  return c;
}
function addressList(v: unknown): string {
  const a = Array.isArray(v) ? v : [v];
  if (a.length < 1 || a.length > 30) throw new Error("Provide 1 to 30 token addresses");
  return a.map(x => str(x, "token address", 128)).join(",");
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", {headers:CORS});
  if (req.method !== "POST") return json({ok:false,error:"POST required"},405);

  // Platform verify_jwt is enabled. Also require an authenticated user JWT explicitly.
  const auth = req.headers.get("Authorization") ?? "";
  if (!auth.startsWith("Bearer ")) return json({ok:false,error:"Authentication required"},401);

  try {
    const body = await req.json();
    if (!body || typeof body !== "object" || Array.isArray(body)) return json({ok:false,error:"Invalid JSON body"},400);
    const action = str(body.action, "action", 32);
    const p = body.params && typeof body.params === "object" && !Array.isArray(body.params) ? body.params : {};
    let path = "";

    switch (action) {
      case "search":
        path = "/latest/dex/search?q=" + encodeURIComponent(str(p.query,"query",120));
        break;
      case "token_pairs":
        path = "/token-pairs/v1/" + encodeURIComponent(chain(p.chain)) + "/" + encodeURIComponent(str(p.address,"token address",128));
        break;
      case "token_batch":
        path = "/tokens/v1/" + encodeURIComponent(chain(p.chain)) + "/" + encodeURIComponent(addressList(p.addresses));
        break;
      case "pair":
        path = "/latest/dex/pairs/" + encodeURIComponent(chain(p.chain)) + "/" + encodeURIComponent(str(p.pair_address,"pair address",128));
        break;
      case "latest_profiles":
        path = "/token-profiles/latest/v1";
        break;
      case "latest_boosts":
        path = "/token-boosts/latest/v1";
        break;
      default:
        return json({ok:false,error:"Unsupported action",allowed_actions:["search","token_pairs","token_batch","pair","latest_profiles","latest_boosts"]},400);
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    let upstream: Response;
    try {
      upstream = await fetch(BASE + path, {
        method:"GET",
        headers:{"Accept":"application/json"},
        signal:controller.signal
      });
    } finally {
      clearTimeout(timeout);
    }
    const raw = await upstream.text();
    if (!upstream.ok) {
      return json({ok:false,source:"dexscreener",upstream_status:upstream.status,error:"Market data provider returned an error"},502);
    }
    let data: unknown;
    try { data = JSON.parse(raw); } catch { return json({ok:false,error:"Invalid provider response"},502); }
    return json({
      ok:true,
      provider:"DexScreener",
      source_type:"public_market_data",
      api_key_required:false,
      action,
      fetched_at:new Date().toISOString(),
      data
    });
  } catch (e) {
    const message = e instanceof Error ? e.message : "Request failed";
    const status = /Invalid|Unsupported|Provide/.test(message) ? 400 : 500;
    return json({ok:false,error:message},status);
  }
});