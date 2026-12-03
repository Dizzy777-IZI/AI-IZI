# PROJECT IZI — zero-cost deployment and staged runtime

## Objective and cost policy

The operating target is **Rp0 additional infrastructure cost**. Do not add a paid VPS, paid database, paid market-data provider, paid model API, GPU rental, paid Cloudflare plan, Oracle Pay-As-You-Go upgrade, or billing-enabled resource. If a free quota is unavailable or exhausted, stop the affected workload and use the local-PC fallback; never silently upgrade.

Free-tier availability, signup eligibility, card verification, regional capacity, and usage quotas are controlled by each provider. "Always Free" is not a guarantee that a VM is available in every region. Do not provision resources until the Console clearly labels them Always Free and the projected cost is zero.

## The three workstreams

### 1. Server / runtime

**Primary Rp0 option:** run the collector and future paper-trading loop on the user's existing Windows PC. It requires no new cloud account, but it runs only while the PC and process are on and connected to the internet.

**Optional cloud fallback:** Oracle OCI Ampere A1 Always Free, only if the existing tenancy can create an Always Free eligible instance in its home region. The published allowance is up to 1,500 OCPU-hours and 9,000 GB-hours monthly (equivalent to 2 OCPUs and 12 GB RAM), subject to capacity and eligibility. Never change the account to Pay-As-You-Go to solve capacity issues. If provisioning is blocked or billing is unclear, stop and remain local.

**Lightweight public status endpoint:** Cloudflare Workers Free can be considered for small status/health endpoints only. Current documented limits include 100,000 requests/day, 10 ms CPU per request and 128 MB memory. It is not a substitute for a persistent Python process or a heavy ML inference server. Keep paid usage disabled and do not place Bybit API secrets in browser code.

Official references:
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- https://developers.cloudflare.com/workers/platform/limits/

### 2. Bybit connection

- Public market data is collected without API credentials.
- The local collector in `src/izi_runtime/free_collector.py` saves public USDT perpetual ticker snapshots to SQLite.
- For private account inspection, use a dedicated Bybit API key with read-only permissions only. Create it manually in Bybit; do not send the key or secret in chat.
- Never grant trade, transfer, withdrawal, or account-management permissions in the read-only stage.
- Confirm the exact REST hostname for the user's Bybit account region before configuring the private client. The repository's blueprint identifies Indonesia's `api.bybit.id`; verify against the account's official API documentation.
- Do not activate order placement in this phase.

Official API permission reference: https://bybit-exchange.github.io/docs/v5/user/apikey-info

### 3. AI research and paper trading

- Keep the first model stage CPU/local and use open-source libraries already available through free Python packages.
- Begin with reproducible baseline models and rule-based candidate ranking, not a costly LLM API.
- Train and evaluate on historical data with strict chronological splits and walk-forward validation.
- Include realistic spread, fees, slippage, funding and missed fills in backtests.
- Run forward dry-run/paper trading only. Record proposals and risk rejections; do not submit orders.
- If the existing PC cannot train a model efficiently, use a simpler CPU baseline rather than paying for GPU compute.
- No model may override the deterministic risk engine.

## Local PC quick start (Windows PowerShell)

Python 3.11+ is required. In the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[bybit-market-data]"
$env:BYBIT_DOMAIN = "bybit"
$env:BYBIT_TLD = "id"
python -m izi_runtime.free_collector --once
```

The collector makes unauthenticated public market-data requests and writes `data/izi-market.sqlite3`. It does not read balances, place orders, or require API credentials.

For continuous collection:

```powershell
python -m izi_runtime.free_collector --interval-seconds 300
```

Stop with Ctrl+C. The minimum interval is 60 seconds; the default is 300 seconds to reduce unnecessary requests. This is a best-effort local process, not 24/7 hosted service.

For an account read-only audit, follow `docs/PROJECT-IZI-BYBIT-READONLY.md` only after creating a dedicated read-only key yourself. Store secrets in a local protected environment file; never commit it.

## Free-tier safeguards

1. No billing upgrade, paid plan, paid resource, or paid API.
2. No GPU rentals or paid AI inference.
3. No credentials in source, commits, browser code, or chat.
4. No automatic live order execution.
5. Stop collection on API errors, malformed data, stale timestamps, or rate-limit responses.
6. If cloud quota/capacity is unavailable, use the local PC. Do not attempt a paid fallback.
7. Keep database backups local and monitor disk usage; rotate/archive snapshots if disk use grows.

## Current stage and limitations

The local public ticker collector is an initial operational component, not a complete 24/7 trading service. Private Bybit read-only account audit remains a separate manually configured step. The strategy/model, walk-forward validation, paper-trading ledger, WebSocket reliability, reconciliation and kill-switch remain further work. No live trading is enabled or authorized by this document.
