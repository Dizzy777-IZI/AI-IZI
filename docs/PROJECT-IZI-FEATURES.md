# PROJECT IZI — causal feature pipeline

This milestone creates causal technical features from OHLCV candles: returns, rolling volatility, EMA gaps/spread, RSI, ATR percentage, volume ratio, and candle range. Every feature at a candle timestamp uses only that candle and earlier candles.

The supervised dataset builder creates future close-to-close return labels separately and drops rows without a complete future horizon. The forward label is never copied into the feature dictionary.

The feature pipeline is a research input contract, not an AI model. No model has been trained and no signal or profitability claim is made. Training, calibration, walk-forward validation, and regime-separated evaluation remain required.

Offline validation: PYTHONPATH=src python -m unittest discover -s tests -p 'test_izi_features.py' -v
