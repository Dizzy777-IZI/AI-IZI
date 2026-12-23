export type JsonObject = Record<string, unknown>;

function asStringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item.length > 0)
    : [];
}

export function mergeDiscoveryCandidates(
  sources: JsonObject[][],
  limit: number,
): JsonObject[] {
  if (!Number.isSafeInteger(limit) || limit < 0) {
    throw new RangeError("DISCOVERY_CANDIDATE_LIMIT_INVALID");
  }
  if (limit === 0) return [];

  const merged = new Map<string, JsonObject>();
  const maxLength = Math.max(0, ...sources.map((source) => source.length));
  for (let index = 0; index < maxLength && merged.size < limit; index += 1) {
    for (const source of sources) {
      const candidate = source[index];
      if (!candidate || merged.size >= limit) continue;
      const address = typeof candidate.token_address === "string"
        ? candidate.token_address.trim()
        : "";
      if (!address || address.length > 128) continue;

      const current = merged.get(address) ?? {
        token_address: address,
        discovery_sources: [],
      };
      const sources = asStringArray(current.discovery_sources);
      for (const source of asStringArray(candidate.discovery_sources)) {
        if (!sources.includes(source)) sources.push(source);
      }
      const evidence = Array.isArray(current.discovery_evidence)
        ? current.discovery_evidence as JsonObject[]
        : [];
      const poolAddress = typeof candidate.discovery_pool_address === "string"
        ? candidate.discovery_pool_address
        : null;
      const poolCreatedAt = typeof candidate.discovery_pool_created_at === "string"
        ? candidate.discovery_pool_created_at
        : null;
      if (poolAddress && !evidence.some((item) => item.pool_address === poolAddress)) {
        evidence.push({
          provider: "geckoterminal",
          pool_address: poolAddress,
          pool_created_at: poolCreatedAt,
        });
      }
      merged.set(address, {
        token_address: address,
        discovery_sources: sources,
        discovery_evidence: evidence,
      });
    }
  }
  return Array.from(merged.values());
}
