# PROJECT IZI — Bybit public market data adapter

## Safety boundary

This adapter uses only public Bybit V5 market endpoints. It accepts no API key or secret and does not expose private account or order methods. The client defaults to testnet host configuration. Confirm the account official API domain and jurisdictional endpoint before using it outside testnet.

## Data collected

- Linear USDT perpetual tickers: last price, 24h turnover/volume/change, funding rate, open-interest value, bid/ask, and next funding time.
- Closed OHLCV candles only; the forming candle is excluded. Candles are sorted chronologically and validated for freshness, duplicate timestamps, OHLC consistency, and positive prices.
- Open-interest history.
- Historical funding rates.

Liquidity ranking is candidate discovery only. It does not create buy/sell signals and should be followed by spread, volatility, data-quality, and risk checks.

## Install and test

Install the public adapter extra with: python -m pip install -e '.[bybit-market-data]'.
Run offline tests with: PYTHONPATH=src python -m unittest discover -s tests -p 'test_izi_bybit_market_data.py' -v.

All tests use an in-memory fake session; no Bybit network request or credentials are used by CI.

## Known limitations

- This milestone is an adapter, not a continuous market data service. WebSocket reconnect/heartbeat and rate-limit management are not included.
- It does not yet collect order-book depth, trade prints, liquidations, or exchange instrument tick/lot size metadata.
- It does not establish profitability and does not submit orders.
