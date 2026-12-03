# PROJECT IZI — Autonomous Trading Blueprint

**Status:** design specification only. This document does not enable live trading, create exchange credentials, provision a server, or place orders.

## Product objective

PROJECT IZI is intended to autonomously:

1. Discover and rank eligible USDT-settled perpetual markets.
2. Choose LONG, SHORT, or NO TRADE for each candidate.
3. Produce an entry plan, invalidation/stop-loss, take-profit, time horizon, and confidence/quality metadata.
4. Size the position from the account's current equity and the fixed risk budget.
5. Submit, verify, manage, and close orders without asking for confirmation on every trade once live mode has separately been enabled.
6. Record every input snapshot, model version, decision, risk check, exchange response, and realized outcome for audit and retraining.

**NO TRADE is a valid and expected decision.** The system must not manufacture a position when the model is uncertain or market/data quality is poor.

## Non-negotiable risk policy

These limits are hard-coded/configured outside the AI model. A model output can never override them.

- Margin mode: **Isolated only**.
- Leverage: **1x–2x maximum**.
- Risk budget: **0.25% of current account equity maximum per trade**, calculated to the stop-loss (including a conservative allowance for fees/slippage).
- Daily loss circuit breaker: **0.75% of start-of-day equity maximum**, including realized and unrealized PnL. Once reached, block new entries until the next configured trading day and require a health check.
- Maximum simultaneous positions: **one**.
- Every position must have a verified protective stop-loss. If a stop cannot be confirmed, trigger the emergency close procedure and block new entries.
- No Cross margin, leverage above 2x, martingale, unbounded averaging-down, or automatic loss-recovery sizing.
- No withdrawal, transfer, account-management, or permission-changing API capability in the trading service.

Risk sizing must use the stop distance and contract specifications, not a fixed coin quantity. Reject a trade if minimum order size, tick size, lot size, available margin, or exchange limits make the risk budget impossible to respect.

## Architecture

### 1. Market data and universe service

- Start with Bybit USDT-settled linear perpetuals.
- Filter out inactive, illiquid, newly listed, abnormal-spread, and otherwise ineligible contracts before scoring.
- Collect timestamped OHLCV, trades/order-book data where available, funding, open interest, instrument metadata, and account state.
- Validate timestamps, gaps, duplicates, schema, symbol status, and stale feeds. Record source and receive times.
- Never substitute missing data with guessed values.

### 2. AI inference and candidate ranking

The inference layer may use FreqAI or a lightweight, reproducible model after a benchmark. It must not be allowed to call exchange order endpoints directly.

Each candidate output must be a typed signal containing:

- symbol and market category;
- LONG / SHORT / NO TRADE;
- model/version and feature timestamp;
- expected holding horizon;
- entry type and entry range/price condition;
- stop-loss and invalidation condition;
- take-profit plan;
- estimated confidence and calibrated quality score;
- reasons/features and explicit data-quality flags.

Predictions must be calibrated and evaluated on unseen data. A confidence score is not a probability unless calibration has been demonstrated.

### 3. Deterministic risk engine

The risk engine independently validates every signal and computes position size. It must reject signals when:

- market data or account state is stale/incomplete;
- there is already an open position or conflicting pending entry;
- stop-loss is absent or cannot be placed/verified;
- position sizing exceeds the 0.25% risk budget;
- daily loss limit has been reached;
- margin is not Isolated or leverage exceeds 2x;
- spread, slippage, volatility, funding, liquidity, or API health exceeds configured limits;
- model health, drift, or out-of-sample performance is below the release threshold.

The risk engine is the final authority. AI cannot bypass it.

### 4. Execution and position manager

Execution is a separate service with narrowly scoped trade permissions, enabled only in a later release.

- Use exchange-supported client order identifiers and idempotent request handling.
- Before retrying a timed-out request, reconcile open orders and fills to prevent duplicate orders.
- Verify order acknowledgement, actual fills, average price, fees, and protective stop placement.
- Reconcile local state with Bybit positions and orders continuously while the process is online.
- Manage partial fills, reduce-only exits, stop/target updates, cancel/replace races, reconnects, and unexpected position changes.
- On uncertain state, disable new entries and reconcile; never assume an order failed simply because the client timed out.

### 5. Audit, monitoring, and kill switch

- Append-only decision and execution journal with UTC timestamps.
- Health checks for market feed, model, database/state, clock drift, API latency, rate limits, and exchange reconciliation.
- Global kill switch blocks new entries immediately; a separately defined emergency procedure manages any open position.
- Alert on daily loss stop, unprotected position, duplicate-order prevention, data staleness, model drift, and service restart.
- Secrets only in a server-side secret store or protected environment file; never in Git, browser code, logs, or chat.

## Delivery gates

### Gate 0 — Safe foundation
Review and preserve the read-only Bybit adapter now imported into the standalone AI-IZI repository in PR #1 (https://github.com/Dizzy777-IZI/AI-IZI/pull/1). Confirm its tests and security properties before merging. Provision an eligible no-cost server only after checking current Always Free availability and the account's actual home region. No billing upgrade or paid resource.

### Gate 1 — Read-only account and market data
Connect with a dedicated read-only API key, verify reported permissions, account type, region/host, IP allowlist, account mode, wallet, positions, and active orders. Do not enable trade permissions.

### Gate 2 — Research and inference
Build timestamped market-data ingestion, feature generation, walk-forward backtests, and candidate scoring. Prevent look-ahead leakage, survivorship bias, and training/test contamination. Include realistic fees, spread, slippage, funding, and latency assumptions.

### Gate 3 — Risk and execution tests
Implement the deterministic risk engine and an exchange adapter tested with mocks and Bybit testnet. Test duplicate requests, partial fills, reconnects, rate limits, stale data, unprotected positions, and emergency-stop behavior.

### Gate 4 — Forward dry-run
Run the whole decision loop without real orders. Compare proposed fills with realistic executable prices; track net expectancy, drawdown, profit factor, turnover, missed fills, funding, and model drift. Require positive net expectancy on multiple unseen periods and stable performance across trend and range regimes before considering release. A backtest or a high win rate alone is not sufficient.

### Gate 5 — Controlled live release
Requires a separately reviewed change, a verified server, verified account/API host, a trade-only API key with withdrawals/transfers disabled and IP restrictions where supported, and explicit one-time operator enablement of live mode. No per-trade confirmation is required after activation, but all hard limits and the kill switch remain mandatory. Start with the smallest feasible risk and review execution quality before any increase.

## Bybit endpoint and account-region check

Bybit's current V5 integration guide lists `https://api.bybit.id` for Indonesia mainnet, alongside other regional endpoints. The actual endpoint must still be confirmed against the account's registration/site region and the account's API documentation before connecting. Never assume the global `bybit.com` host is correct for every account.

Official reference: https://bybit-exchange.github.io/docs/v5/guide

## Current verified status

- PR #1 in the standalone AI-IZI repository contains the fail-closed read-only Bybit adapter and remains a draft; it is not merged into `main`.
- The current `main` branch does not yet contain a live IZI execution engine.
- No verified Oracle VM/public IP/server-side secret store or live Bybit connection is established by this blueprint.
- No live order capability is enabled by this document.
- FreqAI is a possible research component, not a guaranteed profitable strategy. Its own documentation labels the example strategy as not production-ready: https://www.freqtrade.io/en/latest/freqai/

## Definition of done

The autonomous system is not considered ready merely because it can send an order. It is ready for a controlled live release only when all gates above have evidence, the risk engine cannot be bypassed by the model, order/position reconciliation is reliable, and the forward dry-run has met the pre-agreed performance and safety criteria. Profit is never guaranteed.
