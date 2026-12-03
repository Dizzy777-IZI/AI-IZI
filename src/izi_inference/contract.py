"""Model-output contract; validates proposals but never generates or executes trades."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

Direction = Literal["LONG", "SHORT", "NO_TRADE"]
MAX_INFERENCE_AGE_MS = 15_000
MIN_CONFIDENCE_FLOOR = Decimal("0.65")


@dataclass(frozen=True)
class SignalProposal:
    symbol: str
    direction: Direction
    confidence: Decimal
    generated_at_ms: int
    model_id: str
    entry: Decimal | None = None
    stop: Decimal | None = None
    take_profit: Decimal | None = None


@dataclass(frozen=True)
class SignalValidation:
    accepted: bool
    reason: str
    proposal: SignalProposal


def _decimal(value: object, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not number.is_finite():
        raise ValueError(f"{field} must be finite")
    return number


def validate_signal(
    proposal: SignalProposal,
    *,
    now_ms: int,
    max_age_ms: int = MAX_INFERENCE_AGE_MS,
    min_confidence: Decimal = MIN_CONFIDENCE_FLOOR,
) -> SignalValidation:
    """Validate model output while preventing callers from loosening freshness or confidence gates."""
    def reject(reason: str) -> SignalValidation:
        return SignalValidation(False, reason, proposal)

    if not isinstance(proposal.symbol, str) or not proposal.symbol.strip():
        return reject("symbol is required")
    if not isinstance(proposal.model_id, str) or not proposal.model_id.strip():
        return reject("model_id is required")
    if proposal.direction not in ("LONG", "SHORT", "NO_TRADE"):
        return reject("unsupported direction")
    if type(now_ms) is not int or now_ms <= 0:
        return reject("now_ms must be a positive integer")
    if (
        type(proposal.generated_at_ms) is not int
        or proposal.generated_at_ms <= 0
    ):
        return reject("generated_at_ms must be a positive integer")
    if type(max_age_ms) is not int or not 1 <= max_age_ms <= MAX_INFERENCE_AGE_MS:
        return reject("max_age_ms cannot exceed the 15-second safety ceiling")

    try:
        confidence = _decimal(proposal.confidence, "confidence")
        confidence_floor = _decimal(min_confidence, "min_confidence")
    except ValueError as exc:
        return reject(str(exc))
    if not Decimal("0") <= confidence <= Decimal("1"):
        return reject("confidence must be between 0 and 1")
    if not MIN_CONFIDENCE_FLOOR <= confidence_floor <= Decimal("1"):
        return reject("min_confidence cannot be lower than the 0.65 safety floor")

    age = now_ms - proposal.generated_at_ms
    if age < 0 or age > max_age_ms:
        return reject("inference result is stale or from the future")
    if proposal.direction == "NO_TRADE":
        return SignalValidation(
            True, "NO_TRADE accepted; no order may be proposed", proposal
        )
    if confidence < confidence_floor:
        return reject("confidence below configured research threshold")

    try:
        entry = _decimal(proposal.entry, "entry")
        stop = _decimal(proposal.stop, "stop")
        take_profit = _decimal(proposal.take_profit, "take_profit")
    except ValueError as exc:
        return reject(str(exc))
    if min(entry, stop, take_profit) <= 0:
        return reject("entry, stop, and take-profit must be positive")
    if proposal.direction == "LONG" and not stop < entry < take_profit:
        return reject("LONG requires stop < entry < take-profit")
    if proposal.direction == "SHORT" and not take_profit < entry < stop:
        return reject("SHORT requires take-profit < entry < stop")

    return SignalValidation(
        True,
        "proposal schema accepted; risk engine must still approve",
        proposal,
    )
