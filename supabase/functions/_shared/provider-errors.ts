export function providerErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (/^UPSTREAM_HTTP_\d{3}$/.test(message)) return message;
  if (message === "UPSTREAM_TIMEOUT" || message === "UPSTREAM_RESPONSE_TOO_LARGE") return message;
  return "UPSTREAM_REQUEST_FAILED";
}
