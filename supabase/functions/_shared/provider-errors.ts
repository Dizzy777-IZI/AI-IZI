export function providerErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (/^UPSTREAM_HTTP_\d{3}$/.test(message)) return message;
  if (message === "UPSTREAM_TIMEOUT" || message === "UPSTREAM_RESPONSE_TOO_LARGE") return message;
  if (message === "UPSTREAM_INVALID_JSON") return message;
  if (message === "DEXPAPRIKA_RESPONSE_NOT_OBJECT" || message === "DEXPAPRIKA_SUMMARY_MISSING" || message === "DEXPAPRIKA_PRICE_NOT_AVAILABLE_KEYLESS" || message === "DEXPAPRIKA_TOKEN_ID_MISMATCH") return message;
  if (message === "GECKOTERMINAL_RESPONSE_NOT_OBJECT" || message === "GECKOTERMINAL_ATTRIBUTES_MISSING" || message === "GECKOTERMINAL_NEW_POOLS_SCHEMA_INVALID" || message === "GECKOTERMINAL_NEW_POOLS_TOKENS_MISSING" || message === "GECKOTERMINAL_TOKEN_ADDRESS_MISMATCH") return message;
  return "UPSTREAM_REQUEST_FAILED";
}

export function heliusErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (/^HELIUS_HTTP_[1-5]\d{2}_RPC_(?:-?\d{1,8}|unknown)$/.test(message)) return message;
  const known = new Set([
    "HELIUS_TIMEOUT",
    "HELIUS_RESPONSE_TOO_LARGE",
    "HELIUS_RESULT_MISSING",
    "HELIUS_INVALID_JSON",
    "HELIUS_ACCOUNT_RESPONSE_COUNT_MISMATCH",
  ]);
  if (known.has(message)) return message;
  return "HELIUS_REQUEST_FAILED";
}

export function heliusCredentialErrorCode(error: unknown): string {
  const message = error instanceof Error ? error.message : "";
  if (/^HELIUS_KEY_VERIFICATION_FAILED_HTTP_[1-5]\d{2}_CODE_(?:-?\d{1,8}|unknown)$/.test(message)) return message;
  const safe = new Set(["HELIUS_VERIFY_TIMEOUT","HELIUS_VERIFY_RESPONSE_TOO_LARGE","HELIUS_VERIFY_INVALID_RESPONSE"]);
  return safe.has(message) ? message : "HELIUS_VERIFY_FAILED";
}

export function heliusFailureResult(tokenAddress: string, error: unknown): Record<string, unknown> {
  return {
    dataset: "wallet_analysis",
    provider: "helius",
    token_address: tokenAddress,
    ok: false,
    error_code: heliusErrorCode(error),
  };
}

export function isHeliusAccessBlocked(error: unknown): boolean {
  return /^HELIUS_HTTP_(401|402|403|429)_RPC_/.test(heliusErrorCode(error));
}
