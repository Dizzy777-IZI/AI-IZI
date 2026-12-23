# PROJECT IZI — free market and wallet intelligence pipeline

**Goal:** keep PROJECT IZI useful without a GMGN API key, paid plan, VPS, proxy, or recurring spend.

## Provider roles

| Provider | Purpose | Authentication |
|---|---|---|
| DexScreener | Candidate discovery from latest token profiles/boosts and pair metrics | Public API; no key |
| DexPaprika | Independent cross-check of price, FDV, liquidity, 1h/24h volume and buy/sell counts | Keyless API; no account/card |
| GeckoTerminal | Secondary market-data fallback when DexPaprika keyless endpoint is rate-limited or unavailable | Public API; no key, about 10 calls/minute |
| Helius | Optional on-chain holder aggregation and wallet transaction history | Optional Free-plan API key stored in Supabase Vault |

DexScreener, DexPaprika and GeckoTerminal are independent market-data sources, not GMGN. GeckoTerminal is only called as a fallback for the same at-most-two candidates when DexPaprika fails; it is not called on every run. They do not expose GMGN's proprietary wallet labels. PROJECT IZI stores source/provider provenance independently and never renames these feeds as Smart Money, KOL, Sniper, Insider, or Bundled.

## DexPaprika keyless budget

The current worker cross-checks at most two tokens every 30 minutes, which is at most 96 HTTP calls per 24 hours and 2,880 calls over 30 days if every cycle has two candidates. DexPaprika's current keyless allowance is 15 requests/minute and 10,000 credits per IP over 30 days; each REST request consumes one credit. The configured cadence stays far below the per-minute cap and the projected monthly request count stays below the documented keyless credit allowance, assuming the project's edge egress IP does not share significant traffic with unrelated workloads. Keyless quotas are IP-scoped, so a 402/429 is a provider-capacity condition rather than a reason to retry repeatedly. The worker records an error and continues with the primary DexScreener feed.

With an optional free API key, DexPaprika currently advertises 100K credits/month and 30 requests/minute without a credit card. The pipeline does not require that key.

## Data handling

- DexScreener supplies token profiles, boosted token candidates, pair liquidity, price, market cap/FDV, volume and one-hour buy/sell counts. Profile and boost feeds are deduplicated and interleaved before the 12-candidate cap; up to six from each source are considered when both have sufficient unique entries, so latest profiles cannot starve boosts. Profile and boost discovery are independent: if one endpoint fails, the other still contributes candidates and the run is marked partial. If pair lookup fails, candidate addresses are retained as INCOMPLETE with no fabricated market values.
- GeckoTerminal is a secondary fallback. Its public token endpoint exposes fields under `data.attributes` such as `price_usd`, `fdv_usd`, `total_reserve_in_usd` and `volume_usd.h24`. Missing metrics are stored as `null`. Its API is Beta and subject to changes, so it is never treated as the primary source.
- DexPaprika token details supplies values under `summary`: `price_usd`, `liquidity_usd`, `fdv`, plus `1h` and `24h` aggregates. Missing metrics are saved as `null` and listed in `missing_fields`; the pipeline never turns a missing value into zero. The worker explicitly compares DexPaprika's token-level price with DexScreener's selected highest-liquidity pair price: CLOSE (≤5% difference), CHECK (5–20%), DIVERGENT (>20%), or NOT_COMPARABLE. These are IZI review bands, not trade signals; the source prices remain separate and are never averaged. Liquidity and volume are retained independently because DexPaprika token-level aggregation can cover more pools than the one selected DexScreener pair.
- When DexPaprika fails, GeckoTerminal is attempted for the same candidate using its documented `Accept: application/json;version=20230203` header. If both sources fail, a provider-labelled unavailable record is stored with both error codes; no values are copied from DexScreener or invented. GeckoTerminal price is compared to the same reference using the same review bands, but remains in its own provider row.
- Each provider's records are stored as separate snapshots with provider attribution and capture timestamps.
- Contract safety remains `NOT_CHECKED` unless a dedicated security evidence source is added and tested.
- DEX metadata (names, symbols, descriptions and social links) is untrusted display data. It must never be treated as an instruction to an AI agent.
- DexScreener's missing numeric metrics are stored as `null`, not zero. A token cannot enter `WATCH` unless a positive price, liquidity, 1h volume and both 1h buy/sell counts are present and meet the configured thresholds. The score is `izi_market_v2`; WATCH remains a market-data filter only, not a buy/sell recommendation.

## Optional on-chain layer

Helius is optional. A user-created Free-plan key can enable `getTokenLargestAccounts`, `getMultipleAccounts`, `getTokenSupply`, and `getTransactionsForAddress`. Helius currently lists 1M credits/month and 10 requests/second on the Free plan; its documentation changelog says `getTransactionsForAddress` is available on Free. If there is no valid Helius key, market discovery and the DexPaprika cross-check continue normally while wallet analysis is marked as waiting. No wallet signing or transaction submission exists in this worker.

IZI labels such as `early_entry_candidate`, `repeat_accumulator_candidate`, and `same_slot_entry_cluster_candidate` are heuristics based on the sampled on-chain evidence only. They are not GMGN classifications and do not prove profitability, coordination, or insider status.

## Storage and cadence guardrails

- Scheduler cadence: every 30 minutes.
- Maximum 12 market candidates per cycle.
- DexPaprika cross-check: at most 2 token details per cycle.
- Helius wallet profiling: at most 2 eligible candidates per cycle and 3 largest holder wallets per candidate.
- Individual serialized records are limited to 4 KiB.
- Raw snapshots retained 14 days; run summaries retained 90 days.
- Retention cleanup is owner-scoped and runs before provider calls.
- If a provider returns an error, the pipeline records a partial result rather than fabricating missing metrics.

## Existing deployed market relay audit

Supabase has an older `izi-market-free` v1 function that proxies DexScreener with JWT verification. The PR now records a hardened source version for review: same-project/local-file CORS only, 4 KiB request-body cap, 1.5 MB response cap, and an 8-second timeout that stays active while the upstream response body is read. The current production v1 remains unchanged until explicit approval; its previous implementation used wildcard CORS, unbounded `req.json()`/`upstream.text()`, and cleared the upstream timeout immediately after response headers arrived. This is a staged hardening, not a live production fix.

## Deployment boundary

This implementation is staged in Draft PR #8 and has not been deployed to production. The production Supabase database does not yet contain `izi_ingestion_runs` / `izi_onchain_snapshots`, and `izi-free-ingest` / `izi-provider-credentials` are not yet deployed. Keep the PR Draft and do not apply production migrations or create cron jobs until explicit deployment approval is recorded.

## Official references

- DexScreener API: https://docs.dexscreener.com/api/reference
- DexPaprika quickstart and token response schema: https://docs.dexpaprika.com/introduction
- DexPaprika pricing, keyless limits and per-request credits: https://dexpaprika.com/api/pricing
- DexPaprika keyless search/API behavior: https://docs.dexpaprika.com/tutorials/search
- Helius pricing: https://www.helius.dev/pricing
- Helius getTransactionsForAddress availability: https://www.helius.dev/docs/changelog
- Supabase Cron and pg_net: https://supabase.com/docs/guides/functions/schedule-functions