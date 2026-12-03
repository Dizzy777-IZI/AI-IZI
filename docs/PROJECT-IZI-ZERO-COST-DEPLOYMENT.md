# PROJECT IZI — strict Rp0 build and deployment plan

## Binding cost rule

Development, testing, deployment and maintenance budget: Rp0. The user will provide trading capital separately only after the system passes release gates. Trading capital must never pay for development infrastructure, subscriptions, AI APIs, databases or cloud upgrades.

Prohibited without a new explicit decision:
- Paid VPS, cloud upgrade, reserved instance, GPU rental or paid database.
- Paid AI/LLM API, paid market-data subscription, paid monitoring or paid domain.
- Cloudflare paid plan, Oracle Pay-As-You-Go, or any resource whose cost is not clearly zero.
- Automatic upgrade, billing activation, paid fallback, or use of trading funds for infrastructure.

If a free quota is exhausted, unavailable or unclear, stop that workload safely. Never switch to a paid tier. No deployment script may enable billing or create paid resources.

## Three workstreams and their zero-cost implementation

### 1. Compute/runtime — existing Windows PC first

Default runtime: the user's existing Windows PC. This requires no new VPS account, credit card, cloud resource or monthly subscription. Python 3.11+, SQLite and open-source Python packages are sufficient for the initial public market-data collector, research, backtests and paper-trading process.

Limitations:
- It runs only while the PC, internet connection and collector process are available.
- Sleep, shutdown, Windows updates, power or internet outages stop collection.
- It is not a 24/7 production server and cannot guarantee scalping-grade latency or uninterrupted order management.
- Do not run live execution until recovery, reconciliation, stop protection, monitoring and emergency shutdown are independently validated.

Optional cloud experiment only if separately available at Rp0: Oracle OCI Always Free Ampere A1 in the tenancy home region. Oracle documents up to 1,500 OCPU-hours and 9,000 GB-hours monthly (equivalent to 2 OCPUs and 12 GB RAM), subject to capacity and eligibility. Oracle signup normally requires a credit/debit card for identity verification; temporary authorization holds may occur. Therefore Oracle is not the default zero-card path. Do not sign up, add a card, upgrade, or provision anything on the user's behalf. Use Oracle only if the user already has an account and the Console clearly labels every selected resource Always Free with projected cost zero. If capacity is unavailable, remain local; never upgrade to Pay-As-You-Go.

Cloudflare Workers Free is optional for a small public status endpoint only, not the trading runtime. Current documented limits include 100,000 requests/day, 10 ms CPU per request and 128 MB memory. It is unsuitable as a persistent Python process or heavy ML inference host. Keep paid usage disabled and never put exchange secrets in browser JavaScript.

Official references:
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- https://www.oracle.com/apac/cloud/free/faq/
- https://developers.cloudflare.com/workers/platform/limits/

### 2. Bybit data/account connection — no paid API required

- Public Bybit V5 market data is accessible without API credentials; the local collector uses the public linear ticker endpoint and stores snapshots in SQLite.
- Private account inspection uses a manually created dedicated read-only API key. It does not require a paid API subscription, but the key exposes sensitive account data and must be protected.
- The adapter verifies readOnly=1 before requesting account, wallet, position or order data.
- Do not grant Contract Trade, Spot Trade, transfer, withdrawal or other write permissions in the read-only stage.
- Bybit's official integration guide says Indonesia mainnet accounts use https://api.bybit.id; testnet uses https://api-testnet.bybit.com. Verify the account registration site before connecting.
- Never paste API key or secret in chat, GitHub, browser code, issue comments or committed files. Enter credentials only into a protected local/server environment file.

Official references:
- https://bybit-exchange.github.io/docs/v5/guide
- https://bybit-exchange.github.io/docs/v5/user/apikey-info

### 3. AI research and paper trading — local CPU/open source

- Start with deterministic baselines and transparent rule-based ranking; do not depend on a paid LLM API.
- Use free Python packages and CPU-first libraries; do not rent a GPU.
- Build timestamped historical datasets, strict chronological train/test splits and walk-forward evaluation.
- Include fees, spread, slippage, funding, latency and missed fills in every backtest.
- Keep inference separate from execution. AI cannot call order endpoints or override the deterministic risk engine.
- Run forward paper trading locally and record every proposal, rejection, hypothetical fill, fee and outcome.
- If the local PC is too slow, simplify the model or reduce the research universe; do not purchase compute.

## Windows quick start

In the repository root, run PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\start-izi-collector.ps1
```

The script creates a local virtual environment if needed, installs only the optional Bybit public market-data dependency, and starts the collector at a conservative five-minute interval. It uses no API key or secret and has no order functionality. Stop with Ctrl+C.

Manual alternative:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[bybit-market-data]"
$env:BYBIT_DOMAIN = "bybit"
$env:BYBIT_TLD = "id"
python -m izi_runtime.free_collector --once
```

The local database is stored under data/, which is excluded from Git. For continuous public collection, use `python -m izi_runtime.free_collector --interval-seconds 300`.

## Zero-cost safeguards

1. No billing upgrade, paid plan, paid resource or paid API.
2. No GPU rentals or paid AI inference.
3. No credentials in source, commits, browser code, logs or chat.
4. No live order execution in this phase.
5. Stop on API errors, malformed data, stale timestamps or rate-limit responses.
6. If a cloud quota/capacity is unavailable, remain on the local PC. Never attempt a paid fallback.
7. Keep local database backups and monitor disk usage.
8. Trading funds remain separate from the Rp0 development budget.

## Delivery order

1. Verify public Bybit data collection on the local PC; confirm database writes and safe shutdown.
2. Complete a dedicated read-only Bybit account audit, only after the user creates the key and configures it locally. No secrets are requested in chat.
3. Build the historical dataset and CPU baseline features/models with chronological leakage checks.
4. Build a paper-trading ledger and forward simulation using the fixed risk policy: Isolated only, leverage 1–2x, max 0.25% risk per trade, max 0.75% daily loss, one position at a time.
5. Test restart recovery, stale data, rate limits, duplicate signals, simulated fills, stops, kill switch and daily loss halt.
6. Only after all evidence is reviewed, discuss a separately approved live-trading implementation. The user supplies trading capital separately; it is never charged for building the project.

## Current stage and limitations

The public market-data collector and initial research/risk modules exist in the migration PR. This does not yet establish a working always-on server, private Bybit account connection, validated profitable strategy, or production-ready paper-trading service. No live trading is enabled. A local-PC process is the only confirmed zero-new-infrastructure-cost runtime path. Oracle Always Free is optional and subject to signup verification and regional capacity.