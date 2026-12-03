# PROJECT IZI — deterministic risk engine (phase 2)

## Status

This phase adds a pure-Python risk decision module for offline tests and future paper trading. It is not connected to Bybit execution and cannot submit orders. The Bybit integration remains read-only. No live credentials or server resources are used.

## Hard limits

- Per-trade risk budget capped at 0.25% of supplied equity.
- The remaining daily loss headroom also caps the next trade's risk budget; new risk is blocked once the daily loss reaches 0.75%.
- Daily loss must include realized and unrealized PnL from a separately verified account/data layer.
- Only 1x–2x leverage; ISOLATED margin only.
- At most one active position and no conflicting pending entry order.
- Market data older than the risk configuration's freshness threshold is rejected; callers cannot increase it through an individual trade input, and the configured ceiling is 15 seconds.
- LONG/SHORT stop and target geometry must be valid.
- Quantity is bounded by stop-distance risk and leverage notional.

## Limitations

This is deterministic sizing, not an AI signal model. Equity and daily loss must come from a separately verified account/data layer. Fees, funding, slippage, liquidation distance, tick/lot sizes, minimum order value, contract multipliers, and exchange risk tiers are not yet modelled; output is not an executable order quantity. The module always sets execution_enabled=false and has no order path. An AI model cannot override these controls.

## Offline validation

Run: PYTHONPATH=src python -m unittest discover -s tests -p 'test_izi_risk_engine.py' -v

Passing synthetic tests do not prove profitability, exchange connectivity, or production readiness.
