import { assertEquals, assertRejects } from "jsr:@std/assert@1";
import { assertHeliusHttpOk, requestHeliusJsonRpc, verifyHeliusApiKey } from "./helius-http.ts";
import { heliusCredentialErrorCode, heliusFailureResult, isHeliusAccessBlocked } from "./provider-errors.ts";

Deno.test("HTTP status classification cancels untrusted error body", async () => {
  for (const status of [401,403,429]) {
    let cancelled=false;
    const body=new ReadableStream<Uint8Array>({
      start(c){c.enqueue(new TextEncoder().encode("private provider body"));},
      cancel(){cancelled=true;},
    });
    const error=await assertRejects(()=>assertHeliusHttpOk(new Response(body,{status})),Error);
    assertEquals(error.message,"HELIUS_HTTP_"+status+"_RPC_unknown");
    assertEquals(cancelled,true);
  }
});

Deno.test("preserves 401/402/403/429 and 5xx while never reading the provider body", async()=>{
  for(const status of [401,402,403,429,500,502,503,504]){
    const error=await assertRejects(()=>requestHeliusJsonRpc("TEST_CANARY_KEY_123456",{method:"getHealth"},{
      fetchImpl:async()=>new Response("private-provider-body",{status}),
    }),Error);
    assertEquals(error.message,"HELIUS_HTTP_"+status+"_RPC_unknown");
    assertEquals(isHeliusAccessBlocked(error),[401,402,403,429].includes(status));
  }
});

Deno.test("worker request network exception cannot leak Helius URL or canary key",async()=>{
  const canary="SECRET_CANARY";
  const error=await assertRejects(()=>requestHeliusJsonRpc(canary,{method:"getHealth"},{fetchImpl:async()=>{
    throw new TypeError("error sending request for url (https://mainnet.helius-rpc.com/?api-key="+canary+")");
  }}),Error,"HELIUS_REQUEST_FAILED");
  assertEquals(error.message,"HELIUS_REQUEST_FAILED");
  assertEquals(error.message.includes(canary),false);
  assertEquals(error.message.includes("mainnet.helius-rpc.com"),false);
});

Deno.test("credential verification network exception exposes only allowlisted code",async()=>{
  const canary="SECRET_CANARY";
  const error=await assertRejects(()=>verifyHeliusApiKey(canary,async()=>{
    throw new TypeError("fetch failed https://mainnet.helius-rpc.com/?api-key="+canary);
  }),Error,"HELIUS_VERIFY_FAILED");
  assertEquals(error.message,"HELIUS_VERIFY_FAILED");
  assertEquals(heliusCredentialErrorCode(error),"HELIUS_VERIFY_FAILED");
  assertEquals(error.message.includes(canary),false);
  assertEquals(error.message.includes("https://"),false);
});

Deno.test("credential verification bounds response body and sanitizes oversized payload",async()=>{
  const error=await assertRejects(()=>verifyHeliusApiKey("TEST_CANARY_KEY_123456",async()=>
    new Response("x".repeat(32_769))),Error,"HELIUS_VERIFY_RESPONSE_TOO_LARGE");
  assertEquals(error.message,"HELIUS_VERIFY_RESPONSE_TOO_LARGE");
  assertEquals(error.message.includes("xxxxxxxx"),false);
});

Deno.test("credential verification preserves HTTP status and numeric JSON-RPC code only",async()=>{
  for(const status of [401,402,403,429,500,502,503,504]){
    const error=await assertRejects(()=>verifyHeliusApiKey("TEST_CANARY_KEY_123456",async()=>
      new Response("do-not-read",{status})),Error);
    assertEquals(error.message,"HELIUS_KEY_VERIFICATION_FAILED_HTTP_"+status+"_CODE_unknown");
  }
  const rpc=await assertRejects(()=>verifyHeliusApiKey("TEST_CANARY_KEY_123456",async()=>
    Response.json({error:{code:-32001,message:"provider private detail"}})),Error);
  assertEquals(rpc.message,"HELIUS_KEY_VERIFICATION_FAILED_HTTP_200_CODE_-32001");
});

Deno.test("timeout, malformed JSON and successful getHealth are classified safely",async()=>{
  const timeout=await assertRejects(()=>requestHeliusJsonRpc("TEST_CANARY_KEY_123456",{method:"getHealth"},{fetchImpl:async()=>{
    throw new DOMException("runtime detail","AbortError");
  }}),Error,"HELIUS_TIMEOUT");
  assertEquals(timeout.message,"HELIUS_TIMEOUT");
  assertEquals(timeout.message.includes("TEST_CANARY"),false);
  const bad=await assertRejects(()=>verifyHeliusApiKey("TEST_CANARY_KEY_123456",async()=>new Response("not-json")),Error,"HELIUS_VERIFY_INVALID_RESPONSE");
  assertEquals(bad.message,"HELIUS_VERIFY_INVALID_RESPONSE");
  assertEquals(bad.message.includes("not-json"),false);
  await verifyHeliusApiKey("TEST_CANARY_KEY_123456",async()=>
    Response.json({jsonrpc:"2.0",id:1,result:"ok"}));
});

Deno.test("persisted run and public response objects serialize only safe Helius failure codes",()=>{
  const canary="SECRET_CANARY";
  const raw=new TypeError("fetch failed https://mainnet.helius-rpc.com/?api-key="+canary);
  const failure=heliusFailureResult("So11111111111111111111111111111111111111112",raw);
  const serialized=JSON.stringify({
    persisted:{result_json:{datasets:[failure]}},
    publicResponse:{status:"partial",datasets:[failure]},
  });
  assertEquals(serialized.includes(canary),false);
  assertEquals(serialized.includes("mainnet.helius-rpc.com"),false);
  assertEquals(serialized.includes("api-key"),false);
  assertEquals(serialized.includes("fetch failed"),false);
  assertEquals(serialized.includes("HELIUS_REQUEST_FAILED"),true);
  assertEquals(failure.error_code,"HELIUS_REQUEST_FAILED");
});
