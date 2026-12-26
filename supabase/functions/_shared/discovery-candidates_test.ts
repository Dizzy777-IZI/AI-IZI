import { assertEquals, assertThrows } from "jsr:@std/assert@1";
import { mergeDiscoveryCandidates } from "./discovery-candidates.ts";

function candidates(prefix: string, count: number, source: string) {
  return Array.from({ length: count }, (_, index) => ({
    token_address: prefix + String(index + 1),
    discovery_sources: [source],
  }));
}

Deno.test("interleaves profile and boost feeds so neither source is starved", () => {
  const profiles = candidates("profile-", 8, "profile");
  const boosts = candidates("boost-", 8, "boost");
  const actual = mergeDiscoveryCandidates([profiles, boosts], 6);
  assertEquals(actual.map((item) => item.token_address), [
    "profile-1", "boost-1", "profile-2", "boost-2", "profile-3", "boost-3",
  ]);
  assertEquals(actual.filter((item) => (item.discovery_sources as string[]).includes("profile")).length, 3);
  assertEquals(actual.filter((item) => (item.discovery_sources as string[]).includes("boost")).length, 3);
});

Deno.test("merges source labels for duplicate tokens without consuming two candidate slots", () => {
  const actual = mergeDiscoveryCandidates([[
    { token_address: "shared", discovery_sources: ["profile"] },
    { token_address: "profile-2", discovery_sources: ["profile"] },
  ], [
    { token_address: "shared", discovery_sources: ["boost"] },
    { token_address: "boost-2", discovery_sources: ["boost"] },
  ]], 3);
  assertEquals(actual.length, 3);
  assertEquals(actual[0], {
    token_address: "shared",
    discovery_sources: ["profile", "boost"],
    discovery_evidence: [],
  });
  assertEquals(actual[1].token_address, "profile-2");
  assertEquals(actual[2].token_address, "boost-2");
});

Deno.test("handles empty feeds, duplicates, invalid addresses, and hard limits", () => {
  assertEquals(mergeDiscoveryCandidates([], 12), []);
  assertEquals(mergeDiscoveryCandidates([[{ token_address: "" }]], 12), []);
  assertEquals(mergeDiscoveryCandidates([candidates("p", 20, "profile"), []], 4).length, 4);
  assertThrows(() => mergeDiscoveryCandidates([], -1), RangeError, "DISCOVERY_CANDIDATE_LIMIT_INVALID");
});

Deno.test("preserves GeckoTerminal pool evidence when discovery feeds are merged", () => {
  const actual = mergeDiscoveryCandidates([[
    {
      token_address: "new-mint",
      discovery_sources: ["geckoterminal_new_pool"],
      discovery_pool_address: "pool-123",
      discovery_pool_created_at: "2026-12-24T00:00:00Z",
    },
  ], []], 12);
  assertEquals(actual[0].discovery_evidence, [{
    provider: "geckoterminal",
    pool_address: "pool-123",
    pool_created_at: "2026-12-24T00:00:00Z",
  }]);
});

Deno.test("merges provenance for selected tokens after the candidate cap is reached", () => {
  const actual = mergeDiscoveryCandidates([
    [{ token_address: "shared", discovery_sources: ["profile"] }],
    [{ token_address: "boost-only", discovery_sources: ["boost"] }],
    [
      {
        token_address: "shared",
        discovery_sources: ["geckoterminal_new_pool"],
        discovery_pool_address: "pool-shared",
        discovery_pool_created_at: "2026-12-25T00:00:00Z",
      },
      {
        token_address: "late-only",
        discovery_sources: ["geckoterminal_new_pool"],
        discovery_pool_address: "pool-late",
      },
    ],
  ], 2);

  assertEquals(actual.length, 2);
  assertEquals(actual[0].discovery_sources, ["profile", "geckoterminal_new_pool"]);
  assertEquals(actual[0].discovery_evidence, [{
    provider: "geckoterminal",
    pool_address: "pool-shared",
    pool_created_at: "2026-12-25T00:00:00Z",
  }]);
  assertEquals(actual.some((item) => item.token_address === "late-only"), false);
});

