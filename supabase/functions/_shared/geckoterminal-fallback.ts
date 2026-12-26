import { normalizeGeckoTerminalToken } from "./geckoterminal.ts";
import { providerErrorCode } from "./provider-errors.ts";

type JsonObject = Record<string, unknown>;

export function normalizeGeckoFallback(
  payload: unknown,
  requestedAddress: string,
  fallbackReason: string,
): JsonObject {
  try {
    return {
      ...normalizeGeckoTerminalToken(payload, requestedAddress),
      fallback_reason: fallbackReason,
    };
  } catch (error) {
    return {
      token_address: requestedAddress,
      provider: "geckoterminal",
      verification_status: "UNAVAILABLE",
      price_usd: null,
      fdv_usd: null,
      total_reserve_usd: null,
      volume_24h_usd: null,
      data_completeness: "unavailable",
      missing_fields: ["price_usd", "fdv_usd", "total_reserve_usd", "volume_24h_usd"],
      fallback_reason: fallbackReason,
      fallback_error: providerErrorCode(error),
      evidence_policy: "GeckoTerminal returned a response that could not be normalized; no independent values were inferred.",
    };
  }
}
