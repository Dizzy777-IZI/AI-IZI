"""Fail-closed position sizing; deliberately has no exchange execution path."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal
Direction = Literal["LONG", "SHORT"]

def _d(value: object, name: str) -> Decimal:
    try: result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc: raise ValueError(f"{name} must be a valid decimal number") from exc
    if not result.is_finite(): raise ValueError(f"{name} must be finite")
    return result

@dataclass(frozen=True)
class RiskConfig:
    max_risk_fraction: Decimal = Decimal("0.0025")
    max_daily_loss_fraction: Decimal = Decimal("0.0075")
    max_leverage: Decimal = Decimal("2")
    min_leverage: Decimal = Decimal("1")
    max_open_positions: int = 1
    def __post_init__(self):
        if not (Decimal("0") < self.max_risk_fraction <= Decimal("0.0025")): raise ValueError("risk cap must be in (0, 0.25%]")
        if not (Decimal("0") < self.max_daily_loss_fraction <= Decimal("0.0075")): raise ValueError("daily loss cap must be in (0, 0.75%]")
        if self.min_leverage < 1 or self.max_leverage > 2 or self.min_leverage > self.max_leverage: raise ValueError("leverage bounds must remain within 1x–2x")
        if self.max_open_positions != 1: raise ValueError("PROJECT IZI permits at most one active position")

@dataclass(frozen=True)
class RiskInput:
    equity: Decimal
    entry_price: Decimal
    stop_price: Decimal
    take_profit_price: Decimal
    leverage: Decimal = Decimal("1")
    direction: Direction = "LONG"
    margin_mode: str = "ISOLATED"
    open_positions: int = 0
    daily_loss_fraction: Decimal = Decimal("0")
    market_data_age_seconds: int = 0
    max_market_data_age_seconds: int = 15
    symbol: str = ""

@dataclass(frozen=True)
class RiskDecision:
    allowed: bool
    reason: str
    symbol: str
    direction: str
    risk_budget: Decimal
    quantity: Decimal
    notional: Decimal
    leverage: Decimal
    margin_mode: str = "ISOLATED"
    execution_enabled: bool = False

def evaluate_trade(data: RiskInput, config: RiskConfig = RiskConfig()) -> RiskDecision:
    """Calculate a paper-only size or reject the proposal; never submits orders."""
    try:
        equity, entry, stop, target = (_d(data.equity,"equity"), _d(data.entry_price,"entry_price"), _d(data.stop_price,"stop_price"), _d(data.take_profit_price,"take_profit_price"))
        leverage, daily_loss = _d(data.leverage,"leverage"), _d(data.daily_loss_fraction,"daily_loss_fraction")
    except ValueError as exc:
        return RiskDecision(False, str(exc), data.symbol, data.direction, Decimal(0), Decimal(0), Decimal(0), Decimal(0))
    def reject(reason, budget=Decimal(0)):
        return RiskDecision(False, reason, data.symbol, data.direction, budget, Decimal(0), Decimal(0), leverage)
    if not data.symbol.strip(): return reject("symbol is required")
    if data.direction not in ("LONG","SHORT"): return reject("direction must be LONG or SHORT")
    if min(equity,entry,stop,target) <= 0: return reject("equity and prices must be positive")
    if data.margin_mode.upper() != "ISOLATED": return reject("only ISOLATED margin is permitted")
    if data.open_positions != 0: return reject("active-position limit reached or position count invalid")
    if not config.min_leverage <= leverage <= config.max_leverage: return reject("leverage is outside the permitted 1x–2x range")
    if daily_loss < 0: return reject("daily loss fraction must be non-negative")
    if daily_loss >= config.max_daily_loss_fraction: return reject("daily loss limit reached; trading halted")
    if data.market_data_age_seconds < 0 or data.market_data_age_seconds > data.max_market_data_age_seconds: return reject("market data is stale or timestamp is invalid")
    if data.direction == "LONG" and not stop < entry < target: return reject("LONG requires stop < entry < take-profit")
    if data.direction == "SHORT" and not target < entry < stop: return reject("SHORT requires take-profit < entry < stop")
    distance = abs(entry-stop)
    if distance <= 0: return reject("stop distance must be positive")
    budget = equity * config.max_risk_fraction
    qty_by_risk = budget / distance
    qty_by_leverage = (equity * leverage) / entry
    quantity = min(qty_by_risk, qty_by_leverage)
    if quantity <= 0 or not quantity.is_finite(): return reject("calculated quantity is invalid", budget)
    return RiskDecision(True, "risk checks passed; PAPER sizing only", data.symbol, data.direction, budget, quantity, quantity*entry, leverage, "ISOLATED", False)
