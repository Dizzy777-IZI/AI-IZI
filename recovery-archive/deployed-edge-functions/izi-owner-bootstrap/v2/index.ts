import "jsr:@supabase/functions-js/edge-runtime.d.ts";

const PROJECT_URL = Deno.env.get("SUPABASE_URL") ?? "";
const CONSOLE_ORIGIN = "https://uwbcujjekbxtieockjyd.supabase.co";

function getSecretKey(): string | null {
  const raw = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (raw) {
    try {
      const parsed = JSON.parse(raw) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy fallback */ }
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? null;
}
function getPublishableKey(): string | null {
  const raw = Deno.env.get("SUPABASE_PUBLISHABLE_KEYS");
  if (raw) {
    try {
      const parsed = JSON.parse(raw) as Record<string, string>;
      if (typeof parsed.default === "string" && parsed.default.length > 0) return parsed.default;
    } catch { /* legacy fallback */ }
  }
  return Deno.env.get("SUPABASE_ANON_KEY") ?? null;
}
function reply(body: Record<string, unknown>, status = 200, requestOrigin: string | null = CONSOLE_ORIGIN): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "Access-Control-Allow-Origin": requestOrigin === "null" ? "null" : CONSOLE_ORIGIN,
      "Access-Control-Allow-Headers": "authorization, apikey, content-type",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Vary": "Origin",
    },
  });
}
function hex(bytes: Uint8Array): string {
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function sha256(value: string): Promise<string> {
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value))));
}
async function rpc(name: string, body: Record<string, unknown>, secretKey: string): Promise<unknown> {
  const response = await fetch(PROJECT_URL + "/rest/v1/rpc/" + name, {
    method: "POST",
    headers: {
      apikey: secretKey,
      Authorization: "Bearer " + secretKey,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = (await response.text()).slice(0, 500);
    throw new Error("Bootstrap authorization failed (" + response.status + "): " + detail);
  }
  return await response.json();
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    const origin = req.headers.get("Origin");
    if (origin !== CONSOLE_ORIGIN && origin !== "null") return new Response(null, {status:403});
    return new Response(null, {
      status: 204,
      headers: {
        "Access-Control-Allow-Origin": origin === "null" ? "null" : CONSOLE_ORIGIN,
        "Access-Control-Allow-Headers": "authorization, apikey, content-type",
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Vary": "Origin",
      },
    });
  }
  if (req.method !== "POST") return reply({ok:false,error:"POST required."},405);
  const requestOrigin = req.headers.get("Origin");
  if (requestOrigin !== CONSOLE_ORIGIN && requestOrigin !== "null") return reply({ok:false,error:"Origin not allowed."},403,requestOrigin);
  const replyForRequest = (body: Record<string, unknown>, status = 200) => reply(body,status,requestOrigin);

  const secretKey = getSecretKey();
  const publishableKey = getPublishableKey();
  if (!PROJECT_URL || !secretKey || !publishableKey) {
    return replyForRequest({ok:false,error:"Supabase server configuration is unavailable."},503);
  }

  let input: Record<string, unknown>;
  try {
    const raw = await req.text();
    if (raw.length > 4096) return replyForRequest({ok:false,error:"Request too large."},413);
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return replyForRequest({ok:false,error:"JSON object required."},400);
    input = parsed as Record<string, unknown>;
  } catch {
    return replyForRequest({ok:false,error:"Invalid JSON body."},400);
  }

  const token = typeof input.setup_token === "string" ? input.setup_token : "";
  const password = typeof input.password === "string" ? input.password : "";
  if (!/^[0-9a-f]{64}$/.test(token)) return replyForRequest({ok:false,error:"Invalid or expired owner setup link."},401);
  if (password.length < 32 || password.length > 128) return replyForRequest({ok:false,error:"Invalid locally generated session password."},400);

  const tokenHash = await sha256(token);
  let claimed = false;
  try {
    claimed = (await rpc("izi_claim_owner_bootstrap",{p_token_hash:tokenHash},secretKey)) === true;
  } catch (error) {
    return replyForRequest({ok:false,error:error instanceof Error ? error.message : "Unable to validate owner setup token."},503);
  }
  if (!claimed) return replyForRequest({ok:false,error:"Owner setup link is invalid, expired, or already used."},409);

  const accountTag = crypto.randomUUID();
  const email = "izi-owner-" + accountTag + "@project-izi.invalid";
  let userId: string | null = null;
  try {
    const create = await fetch(PROJECT_URL + "/auth/v1/admin/users", {
      method:"POST",
      headers:{
        apikey:secretKey,
        Authorization:"Bearer "+secretKey,
        "Content-Type":"application/json",
      },
      body:JSON.stringify({
        email,
        password,
        email_confirm:true,
        app_metadata:{project_role:"izi_owner_console"},
        user_metadata:{workspace:"PROJECT-IZI",identity_type:"private_owner_console"},
      }),
    });
    const createdRaw = await create.text();
    let created: Record<string, unknown> = {};
    try { created = JSON.parse(createdRaw) as Record<string,unknown>; } catch { /* keep empty */ }
    if (!create.ok || typeof created.id !== "string") {
      await rpc("izi_release_owner_bootstrap",{p_token_hash:tokenHash},secretKey).catch(()=>null);
      return replyForRequest({
        ok:false,
        code:"OWNER_IDENTITY_CREATE_FAILED",
        message:String(created.msg ?? created.message ?? created.error_description ?? "Supabase Auth could not create the internal owner identity."),
        status:create.status,
      },502);
    }
    userId = created.id;

    const signIn = await fetch(PROJECT_URL + "/auth/v1/token?grant_type=password",{
      method:"POST",
      headers:{
        apikey:publishableKey,
        "Content-Type":"application/json",
      },
      body:JSON.stringify({email,password}),
    });
    const sessionRaw=await signIn.text();
    let session: Record<string,unknown>={};
    try { session=JSON.parse(sessionRaw) as Record<string,unknown>; } catch { /* keep empty */ }
    if(!signIn.ok || typeof session.access_token!=="string" || typeof session.refresh_token!=="string"){
      await fetch(PROJECT_URL+"/auth/v1/admin/users/"+encodeURIComponent(userId),{
        method:"DELETE",
        headers:{apikey:secretKey,Authorization:"Bearer "+secretKey},
      }).catch(()=>null);
      await rpc("izi_release_owner_bootstrap",{p_token_hash:tokenHash},secretKey).catch(()=>null);
      return replyForRequest({
        ok:false,
        code:"OWNER_IDENTITY_SESSION_FAILED",
        message:String(session.msg ?? session.message ?? session.error_description ?? "Unable to establish the project owner session."),
        status:signIn.status,
      },502);
    }

    return replyForRequest({
      ok:true,
      identity_type:"private_project_owner_console",
      user_id:userId,
      session:{
        access_token:session.access_token,
        refresh_token:session.refresh_token,
        token_type:session.token_type ?? "bearer",
        expires_in:session.expires_in,
        expires_at:session.expires_at,
        user:session.user,
      },
      message:"Private PROJECT IZI owner-console session created. The session is stored by the browser auth client.",
    });
  } catch (error) {
    if(userId){
      await fetch(PROJECT_URL+"/auth/v1/admin/users/"+encodeURIComponent(userId),{
        method:"DELETE",
        headers:{apikey:secretKey,Authorization:"Bearer "+secretKey},
      }).catch(()=>null);
    }
    await rpc("izi_release_owner_bootstrap",{p_token_hash:tokenHash},secretKey).catch(()=>null);
    return replyForRequest({ok:false,error:error instanceof Error ? error.message : "Owner bootstrap failed."},502);
  }
});
