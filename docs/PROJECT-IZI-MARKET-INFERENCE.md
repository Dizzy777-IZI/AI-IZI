# PROJECT IZI — market data and inference contracts

## Status

This milestone validates incoming OHLCV candles and model proposal envelopes. It does not fetch exchange data, train a model, generate a trading signal, or place orders. NO_TRADE is a valid outcome. Accepted LONG/SHORT proposals must still pass the independent risk engine.

## Market-data gates

- Require a configurable minimum candle count.
- Require strictly increasing unique timestamps.
- Require finite positive OHLC values and non-negative volume.
- Validate the OHLC envelope.
- Reject stale or future-dated latest candles.

## Inference gates

- Require symbol, model ID, supported direction, finite confidence, and fresh timestamp.
- Reject confidence below the research threshold (default 0.65).
- Require entry, stop, and target for LONG/SHORT proposals.
- NO_TRADE is accepted as a safe output and does not authorize an order.
- A valid proposal is not a trade instruction: the risk engine remains mandatory.

## Not yet implemented

No exchange market-data adapter, feature pipeline, trained FreqAI model, out-of-sample backtest, paper broker, or Bybit order execution is included. The confidence threshold is a schema gate, not proof of calibrated probability or profitability.

## Offline tests

PYTHONPATH=src python -m unittest discover -s tests -p 'test_izi_market_inference.py' -v
