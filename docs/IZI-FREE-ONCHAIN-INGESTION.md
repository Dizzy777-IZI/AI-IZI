# PROJECT IZI — Zero-cost Solana market and wallet intelligence

**Status:** implementation staged in Draft PR #8; not applied to Supabase production.
**Cost target:** US$0/month. No GMGN balance/deposit, VPS, proxy, paid plan, or paid API is required for the market layer.

## Decision

The user's GMGN account displayed: Insufficient balance. Free API Key requires >=$100 balance. PROJECT IZI will not ask the owner to deposit funds. GMGN API access is removed as a prerequisite and retained only as an optional future provider.

## Provider layout

| Capability | Provider | Requirement |
|---|---|---|
| Candidate discovery | DEX Screener latest token profiles and boosted tokens | Public API; no key |
| Pair price, liquidity, volume and trade counts | DEX Screener token-pairs endpoint | Public API; no key |
| Largest token accounts and balances | Helius RPC | Optional Helius Free API key |
| Wallet token-transfer history | Helius getTransactionsForAddress | Optional Helius Free API key |
| Screening indicators | PROJECT IZI | Deterministic, evidence-backed heuristics |

DEX Screener lists separate rate limits: profile/boost feeds at 60 requests/minute and pair/token data endpoints at 300 requests/minute. This worker makes two discovery requests and one batched token-pair request every 30 minutes. The candidate source is explicitly limited to latest profile and boost surfaces; it is not a complete new-pair feed and boost exposure can reflect paid promotion.

Helius currently lists its Free tier at $0/month with 1 million credits and 10 RPC requests/second. Helius documents getTransactionsForAddress as available on every plan, including Free. The worker never invokes sendTransaction or sendBundle. A Helius 401, 402, 403 or 429 stops the remaining wallet checks for that cycle; HTTP status is checked before reading the error body and no retry loop is used. A 402/credit-exhaustion response is treated as a stop condition, not permission to retry or purchase credits.

## Workflow

1. Fetch latest DEX Screener profiles and boosted-token candidates for Solana independently. If one feed is unavailable, continue with the other and record a partial discovery run.
2. Deduplicate addresses, cap the set at 12, and retrieve pair data in one batched request.
3. Calculate the deterministic `izi_market_v2` score using liquidity, one-hour volume, buy/sell counts and pool age. Missing values remain null. A candidate can be WATCH only when a positive price, liquidity, 1h volume, and both 1h buy/sell counts are present and thresholds pass. Results are WATCH or INCOMPLETE, not buy/sell signals. Every result also states contract_security = NOT_CHECKED; this worker does not conduct honeypot, mint/freeze authority, tax or rug-pull security checks.
4. If no Helius Free API key is configured, save the market snapshots and mark wallet analysis as awaiting the optional key. Market collection does not stop.
5. If a key exists, inspect the two highest-scoring WATCH candidates using getTokenLargestAccounts, getMultipleAccounts and getTokenSupply. Preserve the mint's decimals only when Helius returns a valid unsigned 8-bit integer (0–255); missing or malformed decimals remain null, while a legitimate zero remains zero.
6. For up to three largest holder wallets per token, request an oldest-first window of up to 50 full token-filtered transactions for launch timing. If Helius returns a non-null pagination cursor, request a separate newest-first window of up to 50 for recent repeated balance inflows. When the first page is the complete history, reuse it and avoid the extra provider call. Neither path claims lifetime coverage.
7. Store owner-scoped raw market, holder and concise wallet-activity snapshots. Keep the source and method metadata on every row.

## IZI indicators and limitations

The pipeline can identify IZI-derived candidates such as `early_entry_candidate`, `repeat_positive_balance_inflow_candidate` and `same_slot_entry_cluster_candidate`. These mean:

- The earliest positive token-balance change in the oldest-first sample was observed within 120 seconds after the DEX pool creation timestamp.
- At least two positive token-balance changes and a positive net token delta were observed in the newest-first sample. This is a repeated balance-inflow heuristic, not proof of a DEX swap or accumulation by purchase.
- At least two sampled wallets show their earliest observed positive token-balance change in the same Solana slot, based on their oldest-first samples.

These are not proof of profitability, coordinated bundling, identity, or past trading skill. Each wallet-history window is capped at 50 transactions; the oldest-first and newest-first windows are separate samples, not a complete lifetime record. Largest accounts returns at most 20 largest token accounts; the resulting owner list is a sample, not a full holder census. The pipeline does not produce GMGN's Smart Money, KOL, Sniper, Insider or Bundled classifications. IZI-derived indicators are never named or presented as official GMGN labels.

Each `wallet_activity` snapshot now records `candidate_tags`, aggregate and per-window completeness fields, `historical_window_has_more`, `recent_window_has_more`, and `analysis_completeness_scope = bounded_sample_only_not_lifetime_history`. A `complete_sample` value describes valid transaction metadata inside that returned bounded sample only; it does not mean complete lifetime history. The `has_more` flags preserve pagination-continuation evidence independently for the oldest-first and newest-first requests. A positive token-balance delta can still represent a transfer and must not be shown as a confirmed buy, Smart Money label, coordinated group, or profitable trade.

Positive and negative token-balance changes can also be transfers. IZI deliberately names these as balance changes rather than buys or sells. The `repeat_positive_balance_inflow_candidate` label is not swap detection and does not establish that the wallet purchased tokens. Missing or malformed metadata suppresses labels derived from the affected window; same-slot clustering additionally requires a complete historical sample and valid slots. Helius transaction `blockTime` and `slot` are accepted for early-entry and same-slot evidence only when they are positive safe-integer JSON numbers; strings, fractional values, nonpositive values and unsafe integers are unavailable.

## Free-tier usage budget

Configured maximum with two eligible tokens: per token, three standard RPC reads (largest accounts, account details, supply) and up to six wallet-history calls (three wallets × two windows, with the newest-first call skipped when the oldest-first page has no continuation cursor). Standard RPC calls cost one credit each; full getTransactionsForAddress responses cost 10 credits per 100 returned transactions, rounded up with a 10-credit minimum. At up to 50 returned transactions per window, the estimated maximum is 63 credits per token or 126 credits per full run. At one run every 30 minutes (48/day; 1,440 per 30 days), this is approximately 181,440 credits, about 18.1% of the published 1-million-credit Free allowance.

This is a configured usage estimate, not a guarantee. The worker is capped at two tokens, three holder wallets per token, up to two 50-transaction windows per wallet (newest-first only when a continuation cursor exists), 550 ms spacing between Helius calls, eight-second timeouts, bounded response sizes, and no automatic retry loops. No paid autoscaling or overage is enabled in the application. Actual usage remains visible in the provider dashboard and should be checked after the first live run.

Snapshot retention is 14 days; run summaries are retained for 90 days. Cleanup is owner-scoped and runs before external provider calls. Each stored record is capped at 4 KiB. The Free Supabase project's database size should still be monitored because PostgreSQL indexes/row overhead are additional to the JSON payload estimate.

## Security

- The Helius API key is supplied as a query parameter to Helius RPC. Non-2xx HTTP status is classified before reading the response body; error bodies (including HTML or untrusted diagnostics) are cancelled and never stored. HTTP/RPC codes and bounded transport categories are retained, while raw fetch exceptions (which may include the request URL) are never propagated. HTTP 401/402/403/429 stop remaining wallet calls for that run. Credential verification applies the same sanitization rule. Internal Supabase RPC and Auth user responses are read with explicit byte limits while the AbortController timeout remains active through complete body consumption; non-success response bodies are cancelled without parsing or logging them.
- DexPaprika/GeckoTerminal fallback reasons are reduced to safe provider codes; raw exception messages are not stored.


- Helius API key is validated with a read-only getHealth call before being saved to Supabase Vault.
- Vault RPC functions can be called only by service_role. The browser receives only a boolean key-configured status.
- The source retains a conditional internal cron-token validation path, but no scheduler token/job is created by the current migration. Until a separately approved scheduler exists, the manual worker path requires a verified PROJECT IZI owner session. Owner identity is resolved server-side; a browser-supplied owner ID is never trusted.
- Public/anon/authenticated roles receive SELECT-only access to their own snapshots through RLS. Only service_role can write or perform retention cleanup.
- Scheduler remains NO-GO. The scheduler migration is an unconditional IZI_SCHEDULER_NO_GO guard and creates no extension, Vault token, cron job, or HTTP request. pg_cron/pg_net are not installed in production; no schedule is active. Do not apply this migration as a deployment or environment-configuration step.
- The pg_net request queue briefly contains in-flight request headers. Schema/table/sequence/function permissions are revoked from application roles; database-owner access remains an explicit trust boundary.
- No GMGN key, Helius key, service-role key, password, JWT, wallet secret or owner bootstrap token is included in source control.

## Current implementation status

- DEX Screener market layer: code staged, not deployed or live-tested from Supabase.
- Helius wallet layer: code staged, not deployed; no Helius API key is configured.
- GMGN API: no longer blocks market screening. There is no GMGN API key in Vault and no official GMGN data is claimed.
- Production database and Edge Functions have not been changed by this Draft PR.

## Official references

- DEX Screener API reference: https://docs.dexscreener.com/api/reference
- Helius Free pricing and usage credits: https://www.helius.dev/pricing
- Helius getTransactionsForAddress: https://www.helius.dev/docs/rpc/gettransactionsforaddress
- Helius token largest accounts and DAS token-account data: https://www.helius.dev/docs/das/get-tokens
- Helius changelog confirming getTransactionsForAddress is available on Free: https://www.helius.dev/docs/changelog
- Supabase pg_net extension and request-queue behavior: https://supabase.com/docs/guides/database/extensions/pg_net
