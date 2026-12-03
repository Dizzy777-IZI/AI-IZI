"""Validated market-data contracts for PROJECT IZI."""
from .candles import Candle, MarketDataError, validate_candles
__all__ = ["Candle", "MarketDataError", "validate_candles"]
