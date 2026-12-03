"""Fail-closed position sizing; deliberately has no exchange execution path."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

Direction = Literal["LONG", "SHORT"]


def _d(value: object, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be a valid decimal number") from exc
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


@dataclass(frozen=True)
class RiskConfig:
    max_risk_fraction: Decimal = Decimal("0.0025")
    max_daily_loss_fraction: Decimal = Decimal("0.0075")
    max_leverage: Decimal = Decimal("2")
    min_leverage: Decimal = Decimal("1")
    max_open_positions: int = 1
    max_market_data_age_seconds: int = 15

    def __post_init__(self) -> None:
        # Normalize configuration values once, so string/float inputs cannot
        # pass validation and later fail during arithmetic.
        for name in (
            "max_risk_fraction",
            "max_daily_loss_fraction",
            "max_leverage",
            "min_leverage",
        ):
            object.__setattr__(self, name, _d(getattr(self, name), name))

        if not (Decimal("0") < self.max_risk_fraction <= Decimal("0.0025")):
            raise ValueError("risk cap must be in (0, 0.25%]")
        if not (
            Decimal("0") < self.max_daily_loss_fraction <= Decimal("0.0075")
        ):
            raise ValueError("daily loss cap must be in (0, 0.75%]")
        if (
            self.min_leverage < Decimal("1")
            or self.max_leverage > Decimal("2")
            or self.min_leverage > self.max_leverage
        ):
            raise ValueError("leverage bounds must remain within 1x–2x")
        if type(self.max_open_positions) is not int or self.max_open_positions != 1:
            raise ValueError("PROJECT IZI permits at most one active position")
        if (
            type(self.max_market_data_age_seconds) is not int
            or not 1 <= self.max_market_data_age_seconds <= 15
        ):
            raise ValueError("market-data age limit must be an integer from 1 to 15 seconds")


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
    pending_entry_orders: int = 0
    daily_loss_fraction: Decimal = Decimal("0")
    market_data_age_seconds: int = 0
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
        equity, entry, stop, target = (
            _d(data.equity, "equity"),
            _d(data.entry_price, "entry_price"),
            _d(data.stop_price, "stop_price"),
            _d(data.take_profit_price, "take_profit_price"),
        )
        leverage = _d(data.leverage, "leverage")
        daily_loss = _d(data.daily_loss_fraction, "daily_loss_fraction")
    except ValueError as exc:
        return RiskDecision(
            False,
            str(exc),
            str(data.symbol),
            str(data.direction),
            Decimal(0),
            Decimal(0),
            Decimal(0),
            Decimal(0),
        )

    def reject(reason: str, budget: Decimal = Decimal(0)) -> RiskDecision:
        return RiskDecision(
            False,
            reason,
            str(data.symbol),
            str(data.direction),
            budget,
            Decimal(0),
            Decimal(0),
            leverage,
        )

    if not isinstance(data.symbol, str) or not data.symbol.strip():
        return reject("symbol is required")
    if data.direction not in ("LONG", "SHORT"):
        return reject("direction must be LONG or SHORT")
    if min(equity, entry, stop, target) <= 0:
        return reject("equity and prices must be positive")
    if not isinstance(data.margin_mode, str) or data.margin_mode.upper() != "ISOLATED":
        return reject("only ISOLATED margin is permitted")
    if type(data.open_positions) is not int or data.open_positions != 0:
        return reject("active-position limit reached or position count invalid")
    if type(data.pending_entry_orders) is not int or data.pending_entry_orders != 0:
        return reject("pending-entry limit reached or order count invalid")
    if not config.min_leverage <= leverage <= config.max_leverage:
        return reject("leverage is outside the permitted 1x–2x range")
    if daily_loss < 0:
        return reject("daily loss fraction must be non-negative")
    if daily_loss >= config.max_daily_loss_fraction:
        return reject("daily loss limit reached; trading halted")
    if (
        type(data.market_data_age_seconds) is not int
        or not 0 <= data.market_data_age_seconds <= config.max_market_data_age_seconds
    ):
        return reject("market data is stale or timestamp is invalid")
    if data.direction == "LONG" and not stop < entry < target:
        return reject("LONG requires stop < entry < take-profit")
    if data.direction == "SHORT" and not target < entry < stop:
        return reject("SHORT requires take-profit < entry < stop")

    distance = abs(entry - stop)
    if distance <= 0:
        return reject("stop distance must be positive")

    # A trade may use only the smaller of the per-trade cap and the remaining
    # daily-loss headroom. This prevents a nearly exhausted daily limit from
    # receiving a fresh full-size risk allocation.
    remaining_daily_risk = config.max_daily_loss_fraction - daily_loss
    allowed_risk_fraction = min(config.max_risk_fraction, remaining_daily_risk)
    budget = equity * allowed_risk_fraction
    if budget <= 0:
        return reject("no daily risk budget remains")

    qty_by_risk = budget / distance
    qty_by_leverage = (equity * leverage) / entry
    quantity = min(qty_by_risk, qty_by_leverage)
    if quantity <= 0 or not quantity.is_finite():
        return reject("calculated quantity is invalid", budget)

    return RiskDecision(
        True,
        "risk checks passed; PAPER sizing only",
        data.symbol,
        data.direction,
        budget,
        quantity,
        quantity * entry,
        leverage,
        "ISOLATED",
        False,
    )
