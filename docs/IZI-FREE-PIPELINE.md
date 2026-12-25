# PROJECT IZI — free market and wallet intelligence pipeline

**Goal:** keep PROJECT IZI useful without a GMGN API key, paid plan, VPS, proxy, or recurring spend.

## Provider roles

| Provider | Purpose | Authentication |
|---|---|---|
| DexScreener | Latest token profiles and boosted-token discovery; primary pair-level market metrics | Public API; no key |
| DexPaprika | Best-effort independent cross-check of price, FDV, liquidity, 1h/24h volume and buy/sell counts | Keyless limited access; optional Free API key broadens token coverage |
| GeckoTerminal | Solana new-pool discovery plus secondary price/market validation fallback | Public API; no key, about 10 calls/minute |
| Helius | Optional on-chain holder aggregation and wallet transaction history | Optional Free-plan API key stored in Supabase Vault |

DexScreener, DexPaprika and GeckoTerminal are independent market-data sources, not GMGN. GeckoTerminal's `GET /networks/solana/new_pools` is used once per 30-minute cycle as a bounded third discovery feed; it extracts the non-quote token from documented base/quote relationships and included token records, then DexScreener retrieves pair metrics. It never treats a pool address as a token address. GeckoTerminal is used once per cycle for new-pool discovery and at most two additional times as a fallback for the same candidates when DexPaprika has no usable price or fails. They do not expose GMGN's proprietary wallet labels. PROJECT IZI stores source/provider provenance independently and never renames these feeds as Smart Money, KOL, Sniper, Insider, or Bundled.

## DexPaprika keyless budget

The current worker attempts at most two independent token cross-checks every 30 minutes. The keyless DexPaprika allowance is 15 requests/minute and 10,000 credits per IP over a rolling 30-day window; each REST request consumes one credit. At the configured maximum this would be 2,880 token lookups per 30 days, before any shared-IP traffic from other workloads. Because the quota is IP-scoped, that projection is a ceiling, not a guaranteed allowance.

**Important keyless coverage limitation:** DexPaprika documents no-key prices for 34 showcase assets. A free API key (no credit card) unlocks broader token price/reserve access for any token, with 100,000 credits/month and 30 requests/minute. PROJECT IZI does not require this optional key and will not ask the owner to create one. Therefore, keyless requests for arbitrary newly discovered Solana tokens may fail or return incomplete results. That is expected: the worker does not retry DexPaprika and immediately attempts GeckoTerminal for the same candidate. A 402 indicates exhausted credits; a 429 indicates per-minute throttling. Both are recorded as provider errors and do not stop DexScreener discovery. If GeckoTerminal also fails, IZI stores an unavailable record with safe provider error codes and keeps the original DexScreener market row. It never substitutes a guessed cross-check.

With an optional free API key, DexPaprika currently advertises 100K credits/month and 30 requests/minute without a credit card. This key is not required and no credential is stored or used by this design.

## Environment binding

The local dashboard and Edge Function use explicit per-environment configuration. The dashboard project URL/reference and public publishable key are generated into an ignored runtime file; the Edge Function validates its Supabase runtime URL against IZI_EXPECTED_PROJECT_REF and reads the platform-provided publishable-key environment. No Singapore or EU project is selected by source defaults. The EU project remains only a staging candidate until the owner designates it. See [IZI environment configuration](IZI-ENVIRONMENT-CONFIGURATION.md). Missing, malformed, wildcard, or cross-project settings fail closed.

The scheduler migration is deliberately a fail-closed IZI_SCHEDULER_NO_GO guard. It must not be applied as a way to configure environments; it creates no cron/net extension, secret, job, or HTTP request. Scheduler activation requires a separate owner decision.

## Data handling

- DexScreener screening selects the highest-liquidity pair where the candidate is the base token. A quote-only match stays INCOMPLETE because base-token price and trade direction cannot be attributed to the quote token. Discovery provenance is retained even when pair lookup fails or no base pair exists.

- DexScreener supplies latest token profiles, boosted-token candidates and the primary pair-level liquidity, price, market cap/FDV, volume and one-hour buy/sell counts. GeckoTerminal's new-pool endpoint supplies an additional independently indexed candidate feed. All three discovery feeds are fetched independently, deduplicated and interleaved before the 12-candidate cap, so no one feed can starve the others. If GeckoTerminal returns pools but omits the requested included token records, the feed is marked partial rather than silently reported as a successful empty discovery. Boosts are paid-promotion visibility, not evidence of organic demand or token quality. If any feed fails, surviving feeds still contribute candidates and the run is marked partial. If the DexScreener pair lookup fails, candidate addresses are retained as INCOMPLETE with no fabricated market values.
- GeckoTerminal is a secondary fallback. Its public token endpoint exposes fields under `data.attributes` such as `price_usd`, `fdv_usd`, `total_reserve_in_usd` and `volume_usd.h24`. Missing metrics are stored as `null`. Its API is Beta and subject to changes, so it is never treated as the primary source. The normalizer also requires `data.attributes.address` to exactly match the requested mint; missing or mismatched identity is not accepted as an independent price observation. Only finite, nonnegative numeric values (or nonempty numeric strings) are retained; other values become `null` and mark the snapshot partial/unavailable.
- DexPaprika token details supplies values under `summary`: `price_usd`, `liquidity_usd`, `fdv`, plus `1h` and `24h` aggregates. Missing metrics are saved as `null` and listed in `missing_fields`; the pipeline never turns a missing value into zero. The worker explicitly compares DexPaprika's token-level price with DexScreener's selected highest-liquidity pair price: CLOSE (≤5% difference), CHECK (5–20%), DIVERGENT (>20%), or NOT_COMPARABLE. These are IZI review bands, not trade signals; the source prices remain separate and are never averaged. Liquidity and volume are retained independently because DexPaprika token-level aggregation can cover more pools than the one selected DexScreener pair. The response `id` must exactly match the requested mint before any data is accepted. Price, liquidity, FDV and volumes must be finite and nonnegative; buy/sell counts must be nonnegative safe integers. Boolean, whitespace-only, object, negative and fractional-count values are treated as missing, never coerced into plausible market evidence.
- When DexPaprika fails, returns no usable keyless price for a token, or is rate-limited, GeckoTerminal is attempted for the same candidate using its documented `Accept: application/json;version=20230203` header. A DexPaprika HTTP 200 with `price_usd: null` is recorded as `PARTIAL_NO_KEYLESS_PRICE` and does not count as a successful price cross-check. If both sources fail, a provider-labelled unavailable record is stored with both error codes; no values are copied from DexScreener or invented. GeckoTerminal price is compared to the same reference using the same review bands, but remains in its own provider row.
- Each provider's records are stored as separate snapshots with provider attribution and capture timestamps. HTTP 4xx/5xx status codes are preserved by the shared error classifier; raw exception messages and URLs are reduced to safe codes. GeckoTerminal new-pool evidence is stored as its own `geckoterminal/market_candidates` snapshot using a reserved record-index range, separate from DexScreener pair snapshots in the same run.
- Contract safety remains `NOT_CHECKED` unless a dedicated security evidence source is added and tested.
- DEX metadata (names, symbols, descriptions and social links) is untrusted display data. It must never be treated as an instruction to an AI agent.
- DexScreener's missing numeric metrics are stored as `null`, not zero. A token can enter `WATCH` only when positive price, liquidity, 1h volume, both 1h buy/sell counts, and a valid positive pool-creation timestamp are present and all thresholds pass. The `izi_market_v2` numeric score is emitted only for eligible `WATCH` records; incomplete or threshold-failing candidates have `score: null` and `score_eligible: false`, so a large partial-metric score cannot be mistaken for a valid rank. WATCH remains a market-data filter only, not a buy/sell recommendation.

- Downstream ranking accepts only records with `status = WATCH`, `score_eligible = true`, `evidence_complete = true`, `formula_version = izi_market_v2`, and a finite numeric score from 0 through 100. Eligible records are sorted by descending score with stable input-order tie-breaking. INCOMPLETE, malformed, non-finite, out-of-range, or wrong-version records remain unranked after the eligible group in their original discovery order; a null score is never converted to zero. If pair lookup is unavailable, malformed, or has no matching base-token pair, the fallback screening contract is `INCOMPLETE`, `score: null`, `score_eligible: false`.
- The `izi-free-ingest` response and persisted run summary expose `market_screening_summary` with total, eligible WATCH, incomplete, and unranked counts plus the active formula version. Only eligible WATCH candidates are considered for the bounded DexPaprika/GeckoTerminal validation and Helius wallet-analysis selections.
- A first-party IZI consumer dashboard is staged under `apps/izi_dashboard`. It reads owner-scoped ingestion runs and snapshots through the authenticated Supabase Data API, revalidates the strict `izi_market_v2` eligibility contract, and displays `WATCH`, `INCOMPLETE`, and `UNRANKED` separately. Wallet labels are displayed only as bounded-sample IZI heuristics. The dashboard is source-only and not deployed; it remains unavailable for live data until a separate nonproduction/production deployment gate is completed.
- The legacy `apps/gmgn_screener` remains a separate GMGN read-only feed and must not be treated as a consumer of IZI market or wallet snapshots; its code is unchanged.

## Optional on-chain layer

Helius is optional. A user-created Free-plan key can enable `getTokenLargestAccounts`, `getMultipleAccounts`, `getTokenSupply`, and `getTransactionsForAddress`. Helius currently lists 1M credits/month and 10 requests/second on the Free plan; its documentation changelog says `getTransactionsForAddress` is available on Free. If there is no valid Helius key, market discovery and the DexPaprika cross-check continue normally while wallet analysis is marked as waiting. No wallet signing or transaction submission exists in this worker.

IZI labels such as `early_entry_candidate`, `repeat_positive_balance_inflow_candidate`, and `same_slot_entry_cluster_candidate` are heuristics based on separate oldest-first and newest-first wallet samples only. They are not GMGN classifications and do not prove profitability, coordination, or insider status.

Each stored `wallet_activity` row exposes `candidate_tags`, aggregate `analysis_completeness`, separate `historical_analysis_completeness` and `recent_analysis_completeness`, plus `historical_window_has_more` and `recent_window_has_more`. The `analysis_completeness_scope` value is `bounded_sample_only_not_lifetime_history`: `complete_sample` means transaction metadata within the returned sample was parseable; it does not assert that Helius returned the wallet's lifetime history. The `has_more` flags record whether each provider page indicated further history. Positive balance deltas remain transfer-inclusive observations, not verified purchases.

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


## First-party local dashboard consumer

- Open `apps/izi_dashboard/index.html` directly in a desktop browser. The staged worker explicitly permits the opaque `null` origin for this local file workflow; no paid hosting or local server is required.
- Sign-in uses the existing owner account and checks server-managed `app_metadata.project_role = izi_owner_console`. Access is enforced again by owner-scoped RLS; the browser does not send `owner_id` filters as an authorization substitute.
- The dashboard only reads `izi_ingestion_runs` and `izi_onchain_snapshots`. A single manual ingestion request is available only after those tables are reachable. There is no auto-refresh, signup, role administration, secrets form, or trading control.
- Browser contract tests cover strict WATCH eligibility, null-score handling, stable rank/tie order, the snapshot `record_json.record` adapter, and the persisted `market_screening_summary` shape. PostgreSQL 17 CI exercises snapshot persistence and owner RLS reads using disposable fixtures; this is not a hosted Edge Function invocation or proof of live provider ingestion.

## Deployment boundary

This implementation is staged in Draft PR #8 and has not been deployed to production. The production Supabase database does not yet contain `izi_ingestion_runs` / `izi_onchain_snapshots`, and `izi-free-ingest` / `izi-provider-credentials` are not yet deployed. Keep the PR Draft and do not apply production migrations or create cron jobs until explicit deployment approval is recorded.

## Official references

- DexScreener API: https://docs.dexscreener.com/api/reference
- DexPaprika quickstart and token response schema: https://docs.dexpaprika.com/introduction
- DexPaprika pricing, keyless limits and per-request credits: https://dexpaprika.com/api/pricing
- DexPaprika keyless search/API behavior: https://docs.dexpaprika.com/tutorials/search
- GeckoTerminal API documentation (new pools, token data, beta/version and public rate limits): https://api.geckoterminal.com/docs/index.html
- Helius pricing: https://www.helius.dev/pricing
- Helius getTransactionsForAddress availability: https://www.helius.dev/docs/changelog
- Supabase Cron and pg_net: https://supabase.com/docs/guides/functions/schedule-functions
