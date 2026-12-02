# PROJECT IZI — deterministic risk engine (phase 2)

## Status

This phase adds a pure-Python risk decision module for offline tests and future paper trading. It is not connected to Bybit execution and cannot submit orders. The Bybit integration in PR #15 remains read-only. No live credentials or server resources are used.

## Hard limits

- Per-trade risk budget capped at 0.25% of supplied equity.
- Daily loss at or above 0.75% blocks new trades.
- Only 1x–2x leverage; ISOLATED margin only.
- At most one active position.
- Market data older than the configured freshness threshold is rejected.
- LONG/SHORT stop and target geometry must be valid.
- Quantity is bounded by stop-distance risk and leverage notional.

## Limitations

This is deterministic sizing, not an AI signal model. Equity and daily loss must come from a separately verified account/data layer. Fees, funding, slippage, liquidation distance, tick/lot sizes, minimum order value, and exchange risk tiers are not yet modelled; output is not an executable order quantity. The module always sets execution_enabled=false and has no order path. An AI model cannot override these controls.

## Offline validation

Run: PYTHONPATH=src python -m unittest discover -s tests -p 'test_izi_risk_engine.py' -v

Passing synthetic tests do not prove profitability, exchange connectivity, or production readiness.
