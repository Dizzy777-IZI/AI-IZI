"""Strict OHLCV validation. No network calls or trading actions live here."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

class MarketDataError(ValueError):
    pass

def _number(value, field):
    try: result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc: raise MarketDataError(f"{field} is not numeric") from exc
    if not result.is_finite(): raise MarketDataError(f"{field} must be finite")
    return result

@dataclass(frozen=True)
class Candle:
    timestamp_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    @classmethod
    def from_values(cls, timestamp_ms, open_, high, low, close, volume):
        if not isinstance(timestamp_ms, int) or timestamp_ms <= 0: raise MarketDataError("timestamp_ms must be a positive integer")
        return cls(timestamp_ms, _number(open_,"open"), _number(high,"high"), _number(low,"low"), _number(close,"close"), _number(volume,"volume"))

def validate_candles(candles, *, now_ms: int, max_age_ms: int, min_count: int = 50):
    """Validate order, uniqueness, OHLC envelope, volume, and newest-candle age."""
    rows = tuple(candles)
    if len(rows) < min_count: raise MarketDataError(f"need at least {min_count} candles")
    previous = 0
    for candle in rows:
        if not isinstance(candle, Candle): raise MarketDataError("all rows must be Candle instances")
        if candle.timestamp_ms <= previous: raise MarketDataError("candles must be strictly chronological and unique")
        previous = candle.timestamp_ms
        if min(candle.open, candle.high, candle.low, candle.close) <= 0: raise MarketDataError("OHLC prices must be positive")
        if candle.volume < 0: raise MarketDataError("volume must be non-negative")
        if candle.high < max(candle.open, candle.close, candle.low): raise MarketDataError("high violates OHLC envelope")
        if candle.low > min(candle.open, candle.close, candle.high): raise MarketDataError("low violates OHLC envelope")
    age = now_ms - rows[-1].timestamp_ms
    if age < 0 or age > max_age_ms: raise MarketDataError("latest candle is stale or timestamp is in the future")
    return rows
