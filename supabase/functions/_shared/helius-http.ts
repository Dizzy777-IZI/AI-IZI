import { readBoundedText } from "./bounded-response.ts";

type Obj = Record<string, unknown>;
type FetchLike = typeof fetch;
export interface HeliusRequestOptions {
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  maxResponseBytes?: number;
}
function asObject(value: unknown): Obj | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Obj : null;
}
function safeRpcCode(value: unknown): string {
  return typeof value === "number" && Number.isInteger(value) && Math.abs(value) <= 99_999_999
    ? String(value) : "unknown";
}
export async function assertHeliusHttpOk(response: Response): Promise<void> {
  if (response.ok) return;
  try { await response.body?.cancel(); } catch { /* safe status remains available */ }
  throw new Error("HELIUS_HTTP_" + response.status + "_RPC_unknown");
}
export async function requestHeliusJsonRpc(
  apiKey: string,
  requestBody: Obj,
  options: HeliusRequestOptions = {},
): Promise<unknown> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? 8_000);
  try {
    const response = await (options.fetchImpl ?? fetch)(
      "https://mainnet.helius-rpc.com/?api-key=" + encodeURIComponent(apiKey),
      { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(requestBody), signal:controller.signal },
    );
    await assertHeliusHttpOk(response);
    let raw: string;
    try {
      raw = await readBoundedText(response, options.maxResponseBytes ?? 1_500_000, "HELIUS_RESPONSE_TOO_LARGE");
    } catch (error) {
      if (error instanceof Error && error.message === "HELIUS_RESPONSE_TOO_LARGE") throw error;
      throw new Error("HELIUS_REQUEST_FAILED");
    }
    let payload: Obj | null;
    try { payload = asObject(JSON.parse(raw)); } catch { throw new Error("HELIUS_INVALID_JSON"); }
    if (!payload) throw new Error("HELIUS_INVALID_JSON");
    if (payload.error) {
      const rpcError = asObject(payload.error);
      throw new Error("HELIUS_HTTP_" + response.status + "_RPC_" + safeRpcCode(rpcError?.code));
    }
    if (!Object.prototype.hasOwnProperty.call(payload, "result")) throw new Error("HELIUS_RESULT_MISSING");
    return payload.result;
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw new Error("HELIUS_TIMEOUT");
    const message = error instanceof Error ? error.message : "";
    if (/^HELIUS_HTTP_[1-5]\d{2}_RPC_(?:-?\d{1,8}|unknown)$/.test(message) ||
      ["HELIUS_RESPONSE_TOO_LARGE","HELIUS_INVALID_JSON","HELIUS_RESULT_MISSING","HELIUS_TIMEOUT"].includes(message)) throw error;
    // Fetch TypeErrors may contain the complete credential-bearing request URL.
    throw new Error("HELIUS_REQUEST_FAILED");
  } finally { clearTimeout(timeout); }
}
export async function verifyHeliusApiKey(apiKey: string, fetchImpl: FetchLike = fetch): Promise<void> {
  try {
    const result = await requestHeliusJsonRpc(
      apiKey, {jsonrpc:"2.0",id:1,method:"getHealth"},
      {fetchImpl,timeoutMs:8_000,maxResponseBytes:32_768},
    );
    if (result !== "ok") throw new Error("HELIUS_VERIFY_INVALID_RESPONSE");
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    const http = message.match(/^HELIUS_HTTP_([1-5]\d{2})_RPC_(-?\d{1,8}|unknown)$/);
    if (http) throw new Error("HELIUS_KEY_VERIFICATION_FAILED_HTTP_"+http[1]+"_CODE_"+http[2]);
    if (message === "HELIUS_TIMEOUT") throw new Error("HELIUS_VERIFY_TIMEOUT");
    if (message === "HELIUS_RESPONSE_TOO_LARGE") throw new Error("HELIUS_VERIFY_RESPONSE_TOO_LARGE");
    if (["HELIUS_INVALID_JSON","HELIUS_RESULT_MISSING","HELIUS_VERIFY_INVALID_RESPONSE"].includes(message)) {
      throw new Error("HELIUS_VERIFY_INVALID_RESPONSE");
    }
    throw new Error("HELIUS_VERIFY_FAILED");
  }
}
