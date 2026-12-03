"""Causal OHLCV features and forward-return labels; no future data in features."""
from __future__ import annotations
from dataclasses import dataclass
from math import sqrt
from izi_market import Candle

@dataclass(frozen=True)
class FeatureRow:
    timestamp_ms: int
    values: dict[str, float]

@dataclass(frozen=True)
class TrainingExample:
    timestamp_ms: int
    features: dict[str, float]
    forward_return: float

def _ema(values: list[float], period: int) -> float:
    alpha=2.0/(period+1.0)
    result=values[0]
    for value in values[1:]: result=alpha*value+(1.0-alpha)*result
    return result

def _rsi(closes: list[float], period: int=14) -> float:
    changes=[closes[i]-closes[i-1] for i in range(len(closes)-period,len(closes))]
    gains=sum(max(x,0.0) for x in changes)/period
    losses=sum(max(-x,0.0) for x in changes)/period
    if losses == 0: return 100.0 if gains > 0 else 50.0
    rs=gains/losses
    return 100.0-(100.0/(1.0+rs))

def build_feature_rows(candles: list[Candle] | tuple[Candle,...]) -> list[FeatureRow]:
    """Return features at each candle close using that candle and its past only.

    Minimum lookback is 21 candles. Feature values are finite floats for ML
    libraries; timestamp stays separate and is not treated as a numeric feature.
    """
    rows=tuple(candles)
    if len(rows)<21: return []
    closes=[float(c.close) for c in rows]
    volumes=[float(c.volume) for c in rows]
    if any(x<=0 for x in closes) or any(x<0 for x in volumes): raise ValueError("invalid close or volume in feature input")
    features=[]
    for i in range(20,len(rows)):
        hist=rows[:i+1]
        c=hist[-1]
        close=closes[i]
        previous=closes[i-1]
        returns=[closes[j]/closes[j-1]-1.0 for j in range(i-19,i+1)]
        vol_window=volumes[i-19:i+1]
        vol_mean=sum(vol_window)/len(vol_window)
        tr=[]
        for j in range(i-13,i+1):
            prev_close=closes[j-1]
            high=float(rows[j].high); low=float(rows[j].low)
            tr.append(max(high-low,abs(high-prev_close),abs(low-prev_close)))
        ema9=_ema(closes[:i+1][-max(9, min(i+1, 1000)):],9)
        ema21=_ema(closes[:i+1][-max(21, min(i+1, 1000)):],21)
        values={
            "return_1": close/previous-1.0,
            "return_3": close/closes[i-3]-1.0,
            "return_5": close/closes[i-5]-1.0,
            "volatility_20": sqrt(sum((x-sum(returns)/len(returns))**2 for x in returns)/len(returns)),
            "ema_9_gap": close/ema9-1.0,
            "ema_21_gap": close/ema21-1.0,
            "ema_9_21_spread": ema9/ema21-1.0,
            "rsi_14": _rsi(closes[:i+1],14),
            "atr_14_pct": (sum(tr)/len(tr))/close,
            "volume_ratio_20": volumes[i]/vol_mean if vol_mean>0 else 0.0,
            "candle_range_pct": (float(c.high)-float(c.low))/close,
        }
        if not all(value == value and abs(value) != float("inf") for value in values.values()): raise ValueError("feature calculation produced a non-finite value")
        features.append(FeatureRow(c.timestamp_ms,values))
    return features

def build_supervised_dataset(candles: list[Candle] | tuple[Candle,...], *, horizon_bars: int=3) -> list[TrainingExample]:
    """Pair causal features with a future close-to-close return label.

    Last horizon_bars are omitted because their future labels are not available.
    The future price is used only for the label, never the feature vector.
    """
    if horizon_bars < 1: raise ValueError("horizon_bars must be >= 1")
    rows=tuple(candles)
    feature_rows=build_feature_rows(rows)
    index_by_ts={c.timestamp_ms:i for i,c in enumerate(rows)}
    examples=[]
    for item in feature_rows:
        i=index_by_ts[item.timestamp_ms]
        future_index=i+horizon_bars
        if future_index >= len(rows): continue
        now=float(rows[i].close); future=float(rows[future_index].close)
        examples.append(TrainingExample(item.timestamp_ms,item.values,future/now-1.0))
    return examples
