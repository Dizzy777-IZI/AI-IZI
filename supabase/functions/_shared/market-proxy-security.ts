const ALLOWED_MARKET_PROXY_ORIGINS = new Set([
  "null",
  "https://uwbcujjekbxtieockjyd.supabase.co",
]);

export function isMarketProxyOriginAllowed(origin: string | null): boolean {
  return origin === null || ALLOWED_MARKET_PROXY_ORIGINS.has(origin);
}

export function marketProxyCorsHeaders(origin: string | null): Record<string, string> {
  const headers: Record<string, string> = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Vary": "Origin",
  };
  if (origin !== null && ALLOWED_MARKET_PROXY_ORIGINS.has(origin)) {
    headers["Access-Control-Allow-Origin"] = origin;
    headers["Access-Control-Allow-Headers"] = "authorization, apikey, content-type";
    headers["Access-Control-Allow-Methods"] = "POST, OPTIONS";
  }
  return headers;
}

export async function readBoundedRequestText(request: Request, maxBytes: number): Promise<string> {
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) {
    throw new RangeError("MAX_REQUEST_BYTES_INVALID");
  }
  const lengthHeader = request.headers.get("content-length");
  if (lengthHeader !== null) {
    const declaredLength = Number(lengthHeader);
    if (Number.isFinite(declaredLength) && declaredLength > maxBytes) {
      throw new Error("REQUEST_BODY_TOO_LARGE");
    }
  }
  if (!request.body) return "";
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  try {
    while (true) {
      const result = await reader.read();
      if (result.done) break;
      totalBytes += result.value.byteLength;
      if (totalBytes > maxBytes) {
        try { await reader.cancel(); } catch { /* best-effort cancellation */ }
        throw new Error("REQUEST_BODY_TOO_LARGE");
      }
      chunks.push(result.value);
    }
  } finally {
    try { reader.releaseLock(); } catch { /* stream may already be cancelled */ }
  }
  const combined = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    combined.set(chunk, offset);
    offset += chunk.byteLength;
  }
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(combined);
  } catch {
    throw new Error("REQUEST_BODY_INVALID_UTF8");
  }
}

export function hasWellFormedBearerAuthorization(value: string): boolean {
  return /^Bearer\s+[A-Za-z0-9._-]+$/i.test(value);
}
