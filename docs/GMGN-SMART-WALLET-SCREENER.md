# IZI Smart Wallet Radar — GMGN Research Notes

Status: MVP under development. This is an independent read-only screener inspired by publicly observable GMGN workflows. It is not affiliated with GMGN and does not copy GMGN source code, private assets, or internal APIs.

## 1. Source inspection

Inspected the supplied public URL:

- `https://gmgn.ai/monitor?chain=sol&ref=emkfmN0S&tab=smartdegen`
- Page title: `Monitor SOL | GMGN.AI`
- Observed page labels in the fetched public content: `Track`, `Smart`, `KOL`, `SkyEye`, `P1`, `P2`, `P3`, `Smart Degen`, and `Smart Net Inflow`.
- The visible table text exposed token rows with an `Age / TXs` heading and an `S-Flow / %` heading.
- A dynamic browser session could not be used during this inspection because the browser-automation wallet had a negative balance. Sorting, hover states, tooltips, menu behavior, and live filter interactions are therefore **not verified**.

We intentionally use descriptive labels and transparent formulas in IZI rather than claiming to reproduce the exact GMGN calculation behind `S-Flow / %`.

## 2. GMGN concepts confirmed from first-party material

Official GMGN documentation and the GMGNAI public `gmgn-skills` repository distinguish:

- `follow-wallet`: wallets the API owner's GMGN account personally follows; user-specific and signed-auth.
- `kol`: platform-tagged KOL / renowned wallets.
- `smartmoney`: platform-tagged public smart-money / whale wallets. GMGN's skill describes Smart Money / `smart_degen` as wallets selected by GMGN's performance algorithm.

The first MVP uses `track smartmoney` and `portfolio stats`. The `Smart Degen` tab filters the returned public Smart Money feed to records whose `maker_info.tags` explicitly include `smart_degen`; untagged and other wallet classes are excluded instead of being guessed. The `KOL / Renowned` tab uses `track kol`. These are read-only query operations and require the GMGN API Key, not a private key. We do not use `follow-wallet`, wallet signing, swap, copy-trade, or trade execution endpoints.

## 3. First-party data access path

The MVP uses the official GMGN CLI, not scraped private endpoints:

- `gmgn-cli track smartmoney --chain sol --limit 200 --raw`
- `gmgn-cli track kol --chain sol --limit 200 --raw`
- `gmgn-cli portfolio stats --chain sol --wallet <address> ... --period 7d --raw`
- `gmgn-cli portfolio stats --chain sol --wallet <address> ... --period 30d --raw`

Documented route weights:

- `GET /v1/user/smartmoney`: weight 1
- `GET /v1/user/kol`: weight 1
- `GET /v1/user/wallet_stats`: weight 3

GMGN documents plan-based rate limits (Free: 5 rate / 5 capacity; Plus: 20 / 20; Pro: 50 / 50). The local server caches results and batches wallet stats for up to 40 addresses per refresh. Do not spam refreshes after a 429 response.

GMGN CLI configuration must be performed on the user's local machine using `gmgn-cli config --apply`; never paste the API Key into this repository or chat. The app does not request or use `GMGN_PRIVATE_KEY`.

### Local security boundary

The local dashboard is not a hosted service. Its server is restricted to an IPv4 loopback bind; startup refuses public/network interfaces. API requests validate the loopback Host header and reject mismatched Origin and cross-site Fetch Metadata. POST API requests require same-origin Origin and `application/json`. Wallet/token addresses are checked against the selected chain format before CLI invocation (Solana Base58 or EVM `0x` plus 40 hex characters); format validation does not prove address existence. The CLI is invoked without a shell, and the app strips private-key environment variables from query subprocesses. The observation database and SQLCipher WAL data pages are encrypted at rest; on POSIX, the main database and local sidecars are also restricted to owner-only permissions (`0600`). The browser policy remains restrictive and dynamic UI values are rendered as text.

The API Key stays in the official CLI's local configuration. It must not be copied into Git, browser storage, chat, screenshots, issue comments or logs. Do not relax the loopback, origin, content-type, CSP or address-validation checks to make remote access easier. A remote deployment requires separate authentication, TLS, CSRF protection and security review; it is not supported by this MVP.

The local observation store uses SQLCipher full-database encryption. A passphrase of at least 20 characters is entered through a hidden interactive terminal prompt at startup and retained in process memory only; it is never persisted by the application. The passphrase is not recoverable by the project if lost. Existing plaintext SQLite databases are exported into a temporary encrypted database, verified for integrity and schema, then atomically replaced; failures leave the original database in place. No plaintext backup is intentionally created, but secure forensic erasure of prior filesystem blocks cannot be guaranteed. Use full-disk encryption and do not keep unmanaged plaintext copies/backups.

## 4. What IZI computes

### Smart Net Inflow

For the selected chain, category and time window:

- Buy flow = sum of returned `amount_usd` for `side=buy`.
- Sell flow = sum of returned `amount_usd` for `side=sell`.
- Net flow = buy flow minus sell flow.
- Unique wallets = count of distinct maker addresses.
- Buy / sell TX = count of returned buy / sell trade records.

This is an IZI-derived metric over the latest GMGN records returned by the API and the selected time window. If any included trade is missing its USD amount, the affected side's flow and net flow are marked unavailable rather than treating the missing value as zero. It is **not** asserted to be GMGN's proprietary `S-Flow` calculation or a complete chain-wide ledger.

### Wallet ranking

Wallet rows show the GMGN first-funding timestamp as an age proxy when `common.created_at`
is returned, plus observed trade count and GMGN `portfolio stats` fields:
`realized_profit`, `unrealized_profit`, `winrate`, `total_cost`, `buy_count`,
`sell_count`, and `pnl`. GMGN describes `common.created_at` as wallet creation time
but specifies that it records when the first funding transaction arrived; IZI labels the
field "First funded" rather than claiming it is an on-chain account creation timestamp.
- Missing values stay unavailable (`—`); they are never silently converted to zero.
- The MVP does not claim an official GMGN ranking score. A future IZI score must be separately defined and labeled as our own heuristic.

### Cluster and flow-accumulation signals

A strong cluster is defined as at least 3 distinct smart-money maker addresses trading the same token in the same direction within 30 minutes. This criterion follows the public GMGN skill's convergence-signal guidance. It is a screening signal, not proof that the wallets are independent or coordinated.

The token table marks an **IZI flow-accumulation candidate** only when at least 3 distinct
buyers have explicit `is_open_or_close=0` (open/add) status, net USD flow is positive,
buy-side share is at least 70%, and every included record has a USD amount. Closing/reducing
positions and unknown position state do not qualify as opening accumulation. Buyer/seller,
opening-buyer, closing-seller and unknown-state counts are shown separately.

This is deliberately called a *flow candidate*, not a pre-pump signal. The current extended MVP can store token info/security/pool snapshots, top-holder samples
when the route budget allows, and creator launch-history summaries. Current market cap is
derived as `price.price × circulating_supply`; `migration_market_cap` is kept separate.
Holder concentration is limited to the returned top-100 sample, with LP/exchange addresses
excluded from regular-wallet concentration. `locked_ratio` is not treated as LP lock status.
The system still lacks a complete on-chain transfer graph and proof that several addresses
share one controller. A token may already have moved sharply before the sampled buys, and one entity may control multiple wallets.

## 5. IZI wallet-quality heuristic v1

The wallet table now includes an independently defined 0–100 heuristic. It is not a GMGN score and must not be interpreted as a prediction of future returns.

Weighted components when present:
- PnL/cost ratio: 30 points.
- Win rate: 25 points.
- Sign of realized PnL: 15 points.
- GMGN period trade sample: 10 points.
- Trades observed in the current feed sample: 10 points.
- Wallet age: 10 points.

Missing components are excluded from the denominator and reported as coverage. If less than 50% of the weighted inputs are available, the score is withheld as INSUFFICIENT. The score is a ranking aid only; it does not establish wallet independence, strategy persistence, or future profitability.

The selected 7d / 30d GMGN profile is a rolling period summary. It is not a complete transaction history or a historical equity curve. IZI must not call the difference between two rolling snapshots realized profit over the intervening interval. A proper profit-history view requires verified dated GMGN history records or a separately maintained daily snapshot series.

## 6. Important interpretation limits

- The first MVP reads at most 200 recent trade records per refresh.
- Wallet statistics are enriched for at most 40 distinct addresses per refresh.
- A trade feed sample is not the complete history of every wallet.
- GMGN's `is_open_or_close` field has command-specific semantics; do not assume the same meaning for `follow-wallet` and `smartmoney`.
- Wallet labels are GMGN classifications, not guarantees of future profitability.
- Realized P&L, win rate, and unrealized P&L are different measures and must remain separate.
- Token flow can be affected by a partial result set, token transfers, wallet clustering, and changing prices.
- No buy/sell recommendation is generated from a single wallet trade.

## 6. MVP scope and safety

Included:
- SOL, BSC, Base and Ethereum chain selector (where GMGN supports the queried route).
- Smart Degen / KOL public trade feed.
- Derived token net-flow table.
- Wallet performance table using returned stats.
- 30-minute wallet convergence clusters.
- Read-only local API and browser dashboard.

Not included:
- Private wallet import.
- Seed phrase, private key or signing.
- Swap, copy trade, order submission, or transaction execution.
- Bypassing GMGN login, anti-bot, rate limits, or access controls.
- Claiming real-time zero-latency data.

## References

- GMGN Agent API: https://docs.gmgn.ai/index/gmgn-agent-api
- GMGN Smart Money tracking tutorial: https://docs.gmgn.ai/index/track-smart-money
- GMGN Wallet Radar: https://docs.gmgn.ai/index/wallet-radar
- GMGN Wallet detail page: https://docs.gmgn.ai/index/wallet-detail-page
- GMGN Monitor Square / Follow: https://docs.gmgn.ai/index/follow-monitor-square-follow-watchlist
- Official GMGN skills: https://github.com/GMGNAI/gmgn-skills
- GMGN track skill: https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-track/SKILL.md
- GMGN portfolio skill: https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-portfolio/SKILL.md
- GMGN Callout OpenAPI: https://docs.gmgn.ai/index/gmgn-callout-openapi


## 7. IZI observation history and accumulation

IZI stores normalized trade observations, refresh-run metadata, point-in-time wallet statistics and
token-flow snapshots in a local SQLite database. Repeated transaction observations are deduplicated;
first-seen and last-seen timestamps are kept. The database remains local and is excluded from Git.

Wallet history is a set of observed rolling 7d/30d portfolio statistics, not a daily realized-P&L curve.
IZI does not calculate interval profit by subtracting overlapping rolling-window snapshots. Token flow
history represents only records returned by the GMGN feed and observed by IZI, not the complete chain.

For GMGN `smartmoney` and `kol` feeds, `is_open_or_close=0` denotes opening/adding a position and
`1` denotes closing/reducing it. IZI's persisted accumulation screen requires at least three distinct
opening buyers, positive net flow, at least 70% buy pressure and complete USD values within the stored
sample. It is a screening candidate, not a price prediction or guarantee.

The local endpoints `/api/history/summary`, `/api/history/wallet`, `/api/history/token` and
`/api/history/accumulation` are local-database reads and consume no GMGN route budget.


## 7. Wallet activity, P&L and token/deployer intelligence

### Activity and daily gross realized P&L

GMGN `portfolio activity` returns rows under `activities` and a `next` pagination cursor.
Its sell rows provide `cost_usd` (sell proceeds) and `buy_cost_usd` (cost basis of the
sold amount), so IZI computes gross realized P&L as `cost_usd - buy_cost_usd`.
Transfers (`transferIn` / `transferOut`) are excluded. Gas and fees remain separately
reported; IZI does not label gross P&L as net P&L. See the current official
[Portfolio Skill](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-portfolio/SKILL.md).

Activity is fetched one page at a time by an explicit button click, up to 100 rows per page
and a hard cap of three pages / 300 rows per sample. The user can start another sample
explicitly after the cap or when the prior cursor is exhausted; earlier events stay stored
and transaction identities are deduplicated across samples. Daily P&L is computed over all
stored events up to a 100,000-row safety cap. This remains only the union of fetched pages,
not the wallet's complete transaction history. Incomplete sell basis/proceeds suppress the
affected day and cumulative P&L.

### Token and creator history

The official Token Skill documents route weights:
- `token info`: 1
- `token security`: 1
- `token pool`: 1
- `token holders`: 5

The official Portfolio Skill documents `portfolio activity`: 3 and
`portfolio created-tokens`: 2. Current provider-side limits are plan-based leaky-bucket
rate/capacity rather than a public daily quota. IZI separately reserves a local
4-unit-per-UTC-day budget before each call group. Failed calls still consume the local
reservation to prevent retry storms. Token holders weight 5 is deliberately blocked by this
default local budget. See the current official
[Token Skill](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-token/SKILL.md)
and [Portfolio Skill](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-portfolio/SKILL.md).

Current market cap is derived only from `price.price × circulating_supply`; GMGN's
`migration_market_cap` is stored as a separate historical metric. Creator launch history
uses `portfolio created-tokens`: aggregate launch count is `open_count + inner_count`
when both are present. The returned token array may be capped at 100 and is not treated
as a complete launch list.

### Holder concentration and shared funders

Top-holder rows are a sample of at most 100 entries; `amount_percentage` is a share of
total token supply, not free float. `addr_type=2` exchange/LP rows are separated from
`addr_type=0` regular wallets. Empty responses are labelled `NO_DATA`, not low risk.
The displayed sample supply share and regular-wallet concentration are separate measures.
See the official [holder field reference](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-token/SKILL.md).

A matching `common.fund_from_address` across multiple GMGN wallet profiles produces a
"shared funding source pattern" signal. It is correlation only, not proof of common ownership,
coordination or a single controller. The token's `locked_ratio` describes locked supply,
not a verified liquidity-pool lock. `burn_status` is shown separately.

All these operations are explicit user actions; local history reads do not call GMGN. No
live provider request has been made during code-only development.
