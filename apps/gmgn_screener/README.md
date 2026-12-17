# IZI Smart Wallet Radar (GMGN)

Independent, read-only wallet screener for PROJECT IZI. It uses GMGN's official CLI/OpenAPI query capabilities and computes transparent token-flow and wallet-cluster summaries. It is not affiliated with GMGN and does not reproduce GMGN's proprietary source or exact scoring formulas.

## Requirements

- Python 3.11+ (install project dependencies with `python -m pip install -e .`; this includes SQLCipher)
- Node.js / npm (to install the official GMGN CLI)
- A GMGN API Key configured locally
- IPv4 outbound connectivity (GMGN documents that its API/agent integration does not support IPv6)

## Local setup

1. Install the project and its pinned SQLCipher dependency from the repository root:

   `python -m pip install -e .`

2. Install the official CLI:

   `npm install -g gmgn-cli`

3. Configure your GMGN API Key locally. Run this in your own terminal and enter it through the CLI's hidden input:

   `gmgn-cli config --apply`

4. Verify configuration:

   `gmgn-cli config --check`

5. Start the local screener from the repository root:

   `python apps/gmgn_screener/server.py`

   The first run asks you to create a 20+ character database passphrase twice. Later runs ask for that same passphrase once. Input is hidden; the application does not save it.

6. Open:

   `http://127.0.0.1:8787`

The server is hard-restricted to an IPv4 loopback address (127.0.0.1 by default); startup fails for public/network bind addresses such as 0.0.0.0. The API checks the Host header, same-origin Origin and Fetch Metadata headers to block cross-origin requests and DNS-rebinding attempts. POST API calls also require same-origin Origin and application/json. Do not remove these controls or expose the app publicly; a public deployment requires a separate authenticated, TLS-protected and independently reviewed design.


## Optional: isolated Playwright browser inspection

Use this helper only when a manual visual inspection of GMGN's web interface is needed. It is separate from the GMGN CLI data collector and does not change or bypass the CLI/API quota controls.

Install the optional, pinned browser dependency and Chromium from the repository root:

~~~powershell
python -m pip install -e ".[gmgn-browser]"
python -m playwright install chromium
~~~

Open the dedicated GMGN browser:

~~~powershell
python apps/gmgn_screener/gmgn_browser_session.py
~~~

The helper opens a visible Playwright-managed Chromium instance at the supplied GMGN profile URL. Sign in manually on the official GMGN page only when required. After the page is ready, press Enter in the terminal to print up to 12,000 characters of visible page text. Review that text and redact wallet addresses or account-specific details before sharing it. Press Enter again to close Chromium.

Security properties and limits:

- Uses a dedicated persistent profile at ~/.izi/gmgn-playwright-profile (under the current user's home directory), never the regular Chrome/Edge profile and never a browser profile shared with another project.
- Cookies and local session data remain in that local profile directory. The helper does not export cookies, storage_state, passwords, API keys, screenshots, or browser network traffic.
- The start URL must use HTTPS and the exact gmgn.ai host. The script only reads visible body text after an explicit Enter keypress.
- Authentication is manual. Do not paste passwords, OTPs, API keys, seed phrases or private keys into the terminal or chat. Never connect Phantom, sign a message, approve a transaction, or trade.
- It does not automate CAPTCHA, anti-bot challenges, rate-limit circumvention, wallet actions, or trading controls. Stop if GMGN presents a security challenge you cannot resolve normally.
- Closing the helper leaves the dedicated local profile saved for the next run. Keep that directory private; delete it locally when you no longer need the session.

This helper does not authenticate the GMGN CLI or activate a live data request. It only assists with a user-visible, read-only inspection of the GMGN website.


## Security boundary

- Wallet and token addresses are validated against the selected chain before any GMGN CLI invocation (Solana Base58; EVM `0x` plus 40 hexadecimal characters). This is format validation, not proof that an address exists.
- The unauthenticated server can bind only to an IPv4 loopback address. Requests with a non-loopback Host, mismatched Origin, or cross-site Fetch Metadata are rejected. POST API requests require a same-origin Origin and `application/json` Content-Type.
- `shell=False` is used for CLI execution. Public address inputs are passed as argument values only after strict validation; private-key environment variables are removed from the query subprocess environment.
- CSP remains restrictive (`script-src 'self'`, no `unsafe-inline`), and dynamic UI values are rendered as text rather than HTML.
- The local wallet/activity database and WAL pages are encrypted at rest with SQLCipher. On POSIX systems, the main database, WAL, SHM, rollback journal and migration temp file are also restricted to owner-only permissions (`0600`) as defense in depth.
- The GMGN API Key stays in the official CLI's local configuration. Never put it in browser storage, environment files committed to Git, issue comments, logs, screenshots, or chat. No seed phrase, private key, wallet connection, signing, swap, approval, or trading permission is needed.

- The observation database and WAL data pages are encrypted at rest with SQLCipher. On first launch, create a passphrase of at least 20 characters in the hidden terminal prompt; on later launches, enter the same passphrase. The passphrase is held in process memory only and is not saved to a file or environment variable.
- Losing the database passphrase makes the encrypted history unrecoverable. Store it independently in a trusted password manager; never share it in chat or commit it.
- Existing plaintext SQLite history is migrated in place only after the encrypted export and integrity check succeed. No plaintext backup is created. Filesystem-level forensic recovery of old plaintext blocks cannot be guaranteed, especially on SSDs; consider full-disk encryption and avoid unmanaged copies/backups.
- Wrong passphrases fail closed. The application does not fall back to plaintext SQLite.

## What the MVP does

- Reads GMGN public Smart Money (`track smartmoney`) or KOL (`track kol`) activity. The Smart Degen view requires the explicit `smart_degen` wallet tag; untagged Smart Money records are not promoted into that category.
- Enriches up to 40 distinct wallet addresses with GMGN stats for the selected 7d / 30d period.
- Computes selected-window buy flow, sell flow, net flow and unique-wallet counts from the returned trade sample. Missing required USD values make the affected flow unavailable rather than zero.
- Flags same-token / same-direction clusters with at least 3 distinct wallets within 30 minutes.
- Flags shared funding source patterns when 3+ observed wallets report the same funder address. This is correlation only, not proof of common control.
- Shows missing fields as unavailable rather than inventing zeros.
- Adds a transparent IZI wallet-quality heuristic (0–100) with explicit data coverage; this is not GMGN's score and is withheld when less than 50% of weighted inputs are available.
- Uses manual refresh only; opening the page does not consume GMGN query quota.
- Uses a conservative local daily budget of 4 estimated route-weight units (one track query + one wallet-stats query) and a 15-minute cache. This is a local safety ceiling, not a statement of GMGN's actual daily quota.

## Configuration

Optional local environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `IZI_GMGN_HOST` | `127.0.0.1` | IPv4 loopback only; public/network addresses are rejected |
| `IZI_GMGN_PORT` | `8787` | Local HTTP port |
| `GMGN_CLI_BIN` | `gmgn-cli` | CLI executable |
| `GMGN_TIMEOUT_SECONDS` | `35` | Per-command timeout |
| `GMGN_CACHE_TTL_SECONDS` | `900` | Local cache TTL (15 minutes) |
| `GMGN_DAILY_BUDGET_UNITS` | `4` | Conservative local daily route-weight ceiling; increase only after checking the active GMGN plan |

The local quota counter is stored in `apps/gmgn_screener/.gmgn_quota_state.json`, is excluded from Git, and resets at 00:00 UTC. It reserves the full estimated cost before making provider calls, so failed calls also consume the local safety budget. This guard is intentionally conservative and cannot read the provider's actual remaining quota. The page does not auto-refresh; click Apply filters only when you deliberately want a live sample.

The GMGN API Key is configured in the CLI's local config. It is not accepted by the web form, not passed as a command-line argument, and must never be committed. This screen uses query-only endpoints: no GMGN private key is needed. No wallet signing or trading endpoints are present.

## Tests

Run the offline helper tests:

`python -m unittest discover -s apps/gmgn_screener -p "test_*.py" -v`

The tests use synthetic in-memory records only; they do not contact GMGN or a blockchain.

## Known limitations

- GMGN returns a limited trade feed (MVP requests at most 200 records).
- Wallet stats enrichment is capped at 40 addresses per refresh.
- Token net flow is an IZI-derived sum over records returned by GMGN, not GMGN's exact proprietary `S-Flow` metric and not a complete on-chain index.
- Live connection, API-plan quota, market data freshness and profile field availability depend on GMGN.
- The browser-automation inspection of GMGN dynamic controls remains incomplete; see `docs/GMGN-SMART-WALLET-SCREENER.md`.


## Local observation database

The dashboard persists normalized snapshots in SQLite at
`apps/gmgn_screener/izi_observations.sqlite3`. Set `IZI_GMGN_DB_PATH` to use another local path.
The database stores deduplicated trade observations, first/last-seen timestamps, refresh-run coverage,
point-in-time wallet stats and IZI score snapshots, and token flow snapshots.

The Observation DB panel and `/api/history/*` endpoints read SQLite only; they do not call GMGN.
Wallet history is a series of point-in-time rolling-period stats, not a reconstructed realized-P&L curve.
Token flow history is limited to the provider records actually returned and persisted by IZI.

The 7-day historical accumulation screen requires at least three distinct Smart Money wallets whose
records indicate `is_open_or_close=0` (opened/added position), positive net USD flow, at least 70%
buy pressure, and complete USD values. This is a sampled research signal, not a pre-pump prediction.


## Wallet activity, daily P&L and token intelligence

These are separate, explicit user-triggered operations. Opening the page, switching tabs,
searching local history, or changing filters does not call GMGN.

| Operation | Official route | Route weight | Local guard |
|---|---|---:|---|
| Monitor refresh | Smart Money/KOL feed (1) + wallet stats (3) | 4 | One refresh consumes the full default 4-unit UTC budget |
| One activity page | `portfolio activity` | 3 | One page per click; maximum 3 pages per sample (up to 300 rows) |
| Token basic/security/pool | `token info` + `token security` + `token pool` | 3 | Reserved atomically before the three calls |
| Creator launch history | `portfolio created-tokens` | 2 | Requires an earlier token-info snapshot to identify the creator |
| Top 100 holders | `token holders --limit 100` | 5 | Rejected by the default local 4-unit ceiling before the CLI is called |

GMGN's provider-side rate limiter is a plan-based leaky bucket (not a documented daily
quota). IZI additionally uses a stricter, local 4-unit-per-UTC-day safety budget. This
local file cannot see usage from other devices or tools using the same GMGN API Key.
A provider 429 is still authoritative: stop and do not retry repeatedly. Local budget
reset is 00:00 UTC (08:00 WITA).

### Activity-based P&L

IZI stores the activity cursor and deduplicated rows locally. The screen computes per-UTC-day
**gross realized sell P&L** from returned sell rows:

`cost_usd - buy_cost_usd`

Transfers are excluded. `gas_usd` on sell records is reported separately because available
fields do not establish complete fee allocation across all buy and sell legs. This is not net
account P&L or a complete on-chain equity curve. Activity is fetched one page per explicit
click (up to 100 rows) with a maximum of three pages per sample. The user can start another
sample after the cap or after a final cursor; older events stay stored and repeated transactions
are deduplicated. Daily P&L is aggregated across all stored activity events up to a 100,000-row
safety cap. A sell missing proceeds or cost basis makes that day incomplete and suppresses the
cumulative total after the gap.

### Token and deployer intelligence

The basic inspection reads current token info, security and pool info. Current market cap is
derived only when GMGN supplies both `price.price` and `circulating_supply`. The separate
`migration_market_cap` field is historical migration context and is never substituted for
current market cap. Creator launch history uses `portfolio created-tokens`; aggregate
`open_count + inner_count` is the declared launch total, because the returned token list may
be capped at 100.

The holder route is weighted 5 and therefore remains blocked by the default 4-unit local cap.
When a compatible budget is explicitly configured outside the application and the user has
verified their plan, the top-100 sample can be fetched. It is not the full holder set:
`amount_percentage` is a ratio of total supply, `addr_type=2` is exchange/LP, and only
`addr_type=0` is counted as a regular wallet. LP lock status is not inferred from
`locked_ratio`; that field is a locked-supply ratio, while burn status is a separate field.

Shared funder patterns use `common.fund_from_address`. They may indicate wallets funded from
a common source, but do not prove that one person controls them. Missing funding information
is not treated as evidence that wallets are independent.
