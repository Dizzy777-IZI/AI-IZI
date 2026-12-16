# IZI Smart Wallet Radar (GMGN)

Independent, read-only wallet screener for PROJECT IZI. It uses GMGN's official CLI/OpenAPI query capabilities and computes transparent token-flow and wallet-cluster summaries. It is not affiliated with GMGN and does not reproduce GMGN's proprietary source or exact scoring formulas.

## Requirements

- Python 3.11+
- Node.js / npm (to install the official GMGN CLI)
- A GMGN API Key configured locally
- IPv4 outbound connectivity (GMGN documents that its API/agent integration does not support IPv6)

## Local setup

1. Install the official CLI:

   `npm install -g gmgn-cli`

2. Configure your GMGN API Key locally. Run this in your own terminal and enter it through the CLI's hidden input:

   `gmgn-cli config --apply`

3. Verify configuration:

   `gmgn-cli config --check`

4. Start the local screener from the repository root:

   `python apps/gmgn_screener/server.py`

5. Open:

   `http://127.0.0.1:8787`

The server binds to loopback (127.0.0.1) by default. Do not expose it publicly without adding authentication, TLS, rate-limits and a reviewed deployment design.

## What the MVP does

- Reads GMGN public Smart Money (`track smartmoney`) or KOL (`track kol`) activity. The Smart Degen view requires the explicit `smart_degen` wallet tag; untagged Smart Money records are not promoted into that category.
- Enriches up to 40 distinct wallet addresses with GMGN stats for the selected 7d / 30d period.
- Computes selected-window buy flow, sell flow, net flow and unique-wallet counts from the returned trade sample. Missing required USD values make the affected flow unavailable rather than zero.
- Flags same-token / same-direction clusters with at least 3 distinct wallets within 30 minutes.
- Shows missing fields as unavailable rather than inventing zeros.
- Adds a transparent IZI wallet-quality heuristic (0–100) with explicit data coverage; this is not GMGN's score and is withheld when less than 50% of weighted inputs are available.
- Uses manual refresh only; opening the page does not consume GMGN query quota.
- Uses a conservative local daily budget of 4 estimated route-weight units (one track query + one wallet-stats query) and a 15-minute cache. This is a local safety ceiling, not a statement of GMGN's actual daily quota.

## Configuration

Optional local environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `IZI_GMGN_HOST` | `127.0.0.1` | Bind address; keep loopback for local use |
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
