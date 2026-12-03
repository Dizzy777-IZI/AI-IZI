"""Read-only, unauthenticated Bybit V5 market data client."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from izi_market import Candle, MarketDataError, validate_candles

class MarketDataAPIError(RuntimeError):
    """Bybit public market endpoint returned an invalid response."""

def _decimal(value: Any, field: str) -> Decimal:
    try: number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc: raise MarketDataAPIError(f"{field} is not numeric") from exc
    if not number.is_finite(): raise MarketDataAPIError(f"{field} must be finite")
    return number

def _result(response: Any, endpoint: str) -> dict[str, Any]:
    if not isinstance(response, dict): raise MarketDataAPIError(f"{endpoint}: response is not an object")
    if response.get("retCode") != 0: raise MarketDataAPIError(f"{endpoint}: Bybit retCode={response.get('retCode')} retMsg={response.get('retMsg','')}")
    result=response.get("result")
    if not isinstance(result,dict): raise MarketDataAPIError(f"{endpoint}: result object missing")
    return result

@dataclass(frozen=True)
class BybitMarketConfig:
    testnet: bool = True
    domain: str = "bybit"
    tld: str = "com"
    timeout_seconds: int = 10
    def __post_init__(self):
        if not self.domain or not self.tld: raise ValueError("domain and tld must be explicitly set")
        if not 1 <= self.timeout_seconds <= 30: raise ValueError("timeout_seconds must be between 1 and 30")

@dataclass(frozen=True)
class MarketTicker:
    symbol: str
    last_price: Decimal
    turnover_24h: Decimal
    volume_24h: Decimal
    price_change_24h_pct: Decimal
    funding_rate: Decimal | None
    open_interest_value: Decimal | None
    bid_price: Decimal | None
    ask_price: Decimal | None
    next_funding_time_ms: int | None

@dataclass(frozen=True)
class OpenInterestPoint:
    timestamp_ms: int
    open_interest: Decimal

@dataclass(frozen=True)
class FundingPoint:
    timestamp_ms: int
    funding_rate: Decimal

INTERVAL_MS={"1":60000,"3":180000,"5":300000,"15":900000,"30":1800000,"60":3600000,"120":7200000,"240":14400000,"360":21600000,"720":43200000,"D":86400000,"W":604800000,"M":2592000000}

class BybitPublicMarketDataClient:
    """Public V5 market data only; no credentials or trading methods accepted."""
    def __init__(self, session: Any): self._session=session

    @classmethod
    def from_config(cls, config: BybitMarketConfig):
        try: from pybit.unified_trading import HTTP
        except ImportError as exc: raise RuntimeError("Install with: pip install '.[bybit-market-data]'") from exc
        return cls(HTTP(testnet=config.testnet,domain=config.domain,tld=config.tld,timeout=config.timeout_seconds,log_requests=False))

    def get_linear_tickers(self) -> list[MarketTicker]:
        result=_result(self._session.get_tickers(category="linear"),"GET /v5/market/tickers")
        rows=result.get("list")
        if not isinstance(rows,list): raise MarketDataAPIError("tickers: result.list is not an array")
        tickers=[]
        for row in rows:
            if not isinstance(row,dict): raise MarketDataAPIError("tickers: row is not an object")
            symbol=row.get("symbol")
            if not isinstance(symbol,str) or not symbol: raise MarketDataAPIError("tickers: row has no valid symbol")
            if not symbol.endswith("USDT"): continue
            try:
                next_time=row.get("nextFundingTime")
                tickers.append(MarketTicker(symbol,_decimal(row.get("lastPrice"),"lastPrice"),_decimal(row.get("turnover24h"),"turnover24h"),_decimal(row.get("volume24h"),"volume24h"),_decimal(row.get("price24hPcnt"),"price24hPcnt")*Decimal("100"),_decimal(row["fundingRate"],"fundingRate") if row.get("fundingRate") not in (None,"") else None,_decimal(row["openInterestValue"],"openInterestValue") if row.get("openInterestValue") not in (None,"") else None,_decimal(row["bid1Price"],"bid1Price") if row.get("bid1Price") not in (None,"") else None,_decimal(row["ask1Price"],"ask1Price") if row.get("ask1Price") not in (None,"") else None,int(next_time) if next_time not in (None,"") else None))
            except (ValueError,TypeError) as exc: raise MarketDataAPIError(f"ticker {symbol}: invalid numeric field") from exc
        return tickers

    def rank_liquid_usdt_perpetuals(self, *, min_turnover_24h: Decimal, limit: int=30) -> list[MarketTicker]:
        if not 1 <= limit <= 200: raise ValueError("limit must be between 1 and 200")
        floor=_decimal(min_turnover_24h,"min_turnover_24h")
        if floor < 0: raise ValueError("min_turnover_24h must be non-negative")
        rows=[t for t in self.get_linear_tickers() if t.turnover_24h >= floor and t.last_price > 0]
        return sorted(rows,key=lambda t:t.turnover_24h,reverse=True)[:limit]

    def get_closed_candles(self, *, symbol: str, interval: str, now_ms: int, limit: int=200, max_age_ms: int | None=None) -> list[Candle]:
        if interval not in INTERVAL_MS: raise ValueError("unsupported Bybit kline interval")
        if not symbol.endswith("USDT"): raise ValueError("only USDT linear symbols are supported")
        if not 50 <= limit <= 1000: raise ValueError("limit must be between 50 and 1000")
        result=_result(self._session.get_kline(category="linear",symbol=symbol,interval=interval,limit=limit),"GET /v5/market/kline")
        rows=result.get("list")
        if not isinstance(rows,list): raise MarketDataAPIError("kline: result.list is not an array")
        interval_ms=INTERVAL_MS[interval]
        closed=[]
        for row in rows:
            if not isinstance(row,(list,tuple)) or len(row)<7: raise MarketDataAPIError("kline row must contain at least 7 fields")
            try:
                start=int(row[0])
                if start+interval_ms > now_ms: continue
                closed.append(Candle.from_values(start,row[1],row[2],row[3],row[4],row[5]))
            except (ValueError,TypeError,MarketDataError) as exc: raise MarketDataAPIError(f"kline {symbol}: invalid candle row") from exc
        closed.sort(key=lambda c:c.timestamp_ms)
        freshness=max_age_ms if max_age_ms is not None else interval_ms*3
        try: return list(validate_candles(closed,now_ms=now_ms,max_age_ms=freshness,min_count=50))
        except MarketDataError as exc: raise MarketDataAPIError(f"kline {symbol}: {exc}") from exc

    def get_open_interest(self, *, symbol: str, interval_time: str="5min", limit: int=50) -> list[OpenInterestPoint]:
        if not symbol.endswith("USDT"): raise ValueError("only USDT linear symbols are supported")
        if interval_time not in {"5min","15min","30min","1h","4h","1d"}: raise ValueError("unsupported open-interest interval")
        if not 1 <= limit <= 200: raise ValueError("limit must be between 1 and 200")
        result=_result(self._session.get_open_interest(category="linear",symbol=symbol,intervalTime=interval_time,limit=limit),"GET /v5/market/open-interest")
        rows=result.get("list")
        if not isinstance(rows,list): raise MarketDataAPIError("open interest: result.list is not an array")
        points=[]
        for row in rows:
            try: points.append(OpenInterestPoint(int(row["timestamp"]),_decimal(row["openInterest"],"openInterest")))
            except (KeyError,ValueError,TypeError) as exc: raise MarketDataAPIError("open interest row is malformed") from exc
        return sorted(points,key=lambda p:p.timestamp_ms)

    def get_funding_history(self, *, symbol: str, limit: int=50, start_time_ms: int | None=None, end_time_ms: int | None=None) -> list[FundingPoint]:
        if not symbol.endswith("USDT"): raise ValueError("only USDT linear symbols are supported")
        if not 1 <= limit <= 200: raise ValueError("limit must be between 1 and 200")
        if start_time_ms is not None and end_time_ms is not None and start_time_ms > end_time_ms: raise ValueError("start_time_ms must not exceed end_time_ms")
        params={"category":"linear","symbol":symbol,"limit":limit}
        if start_time_ms is not None: params["startTime"]=start_time_ms
        if end_time_ms is not None: params["endTime"]=end_time_ms
        result=_result(self._session.get_funding_rate_history(**params),"GET /v5/market/funding/history")
        rows=result.get("list")
        if not isinstance(rows,list): raise MarketDataAPIError("funding history: result.list is not an array")
        points=[]
        for row in rows:
            try: points.append(FundingPoint(int(row["fundingRateTimestamp"]),_decimal(row["fundingRate"],"fundingRate")))
            except (KeyError,ValueError,TypeError) as exc: raise MarketDataAPIError("funding row is malformed") from exc
        return sorted(points,key=lambda p:p.timestamp_ms)
