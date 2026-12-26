export async function readBoundedText(
  response: Response,
  maxBytes: number,
  errorCode = "UPSTREAM_RESPONSE_TOO_LARGE",
): Promise<string> {
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) {
    throw new RangeError("MAX_RESPONSE_BYTES_INVALID");
  }
  if (!response.body) return "";

  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  try {
    while (true) {
      const result = await reader.read();
      if (result.done) break;
      const chunk = result.value;
      totalBytes += chunk.byteLength;
      if (totalBytes > maxBytes) {
        try { await reader.cancel(); } catch { /* cancellation is best-effort */ }
        throw new Error(errorCode);
      }
      chunks.push(chunk);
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
  return new TextDecoder().decode(combined);
}


export type BoundedTextFetcher = (
  input: RequestInfo | URL,
  init?: RequestInit,
) => Promise<Response>;

export interface BoundedTextFetchResult {
  response: Response;
  text: string;
}

/**
 * Fetch and consume a bounded successful response body under one timeout.
 * Non-2xx bodies are cancelled without reading or retaining provider details.
 */
export async function fetchBoundedText(
  input: RequestInfo | URL,
  init: RequestInit,
  maxBytes: number,
  errorCode = "UPSTREAM_RESPONSE_TOO_LARGE",
  timeoutMs = 8_000,
  fetcher: BoundedTextFetcher = fetch,
): Promise<BoundedTextFetchResult> {
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1) {
    throw new RangeError("TIMEOUT_MS_INVALID");
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetcher(input, { ...init, signal: controller.signal });
    if (!response.ok || response.status === 204) {
      try { await response.body?.cancel(); } catch { /* cancellation is best-effort */ }
      return { response, text: "" };
    }
    const text = await readBoundedText(response, maxBytes, errorCode);
    return { response, text };
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw new Error("UPSTREAM_TIMEOUT");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
