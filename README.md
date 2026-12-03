# AI-IZI

AI-IZI is the standalone research and engineering repository for PROJECT IZI. It is intentionally separate from ZERO Creative Studio, which remains the photo/video creative product.

## Scope

This repository contains the trading-system foundation: Bybit public market data, strict OHLCV validation, inference contracts, deterministic risk checks, feature engineering, backtest foundations, and a read-only account audit.

## Safety boundaries

- Public market-data access does not require API credentials.
- Private account audit is read-only and must verify readOnly=1 before requesting account data.
- API credentials and secrets must stay in server-side environment variables; never commit them or paste them into chat.
- No live order creation, amendment, cancellation, leverage changes, margin changes, transfers, or withdrawals are implemented by these foundations.
- The risk engine is a paper-sizing gate. It enforces isolated margin, 1–2x leverage, at most 0.25% equity risk per trade, at most 0.75% daily loss, and one active position.
- NO_TRADE is a valid inference outcome. Confidence thresholds are validation gates, not calibrated probabilities.
- No profitability, production-readiness, or live-account connection is claimed.

Live trading remains disabled until separate security, reconciliation, testnet, operational, and explicit activation gates have been designed and reviewed.

## Local setup

Python 3.11 or newer:

~~~bash
python -m pip install -e ".[bybit]"
PYTHONPATH=src python -m unittest discover -s tests -v
~~~

The tests are designed to run offline with fake exchange sessions. Do not point the test suite at a live account.

## Zero-cost local runtime

A local Windows-PC collector is the default Rp0 runtime for unauthenticated Bybit public USDT perpetual market data. It stores snapshots in SQLite and does not need API credentials or place orders. Development costs are strictly Rp0; trading capital is separate and considered only after safety gates. See `docs/PROJECT-IZI-ZERO-COST-DEPLOYMENT.md`.

## Engineering notes

See docs/ for the architecture, read-only account audit, market/inference contracts, risk engine, Bybit public market data, and feature pipeline. GitHub Actions runs the milestone-specific checks plus the repository-wide Python test suite.

## Project separation

Only AI-IZI code and documentation belong here. ZERO Creative Studio source, Cloudflare assets, and creative-editing workflows must remain in the ZERO repository.
