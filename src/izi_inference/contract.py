"""Model-output contract; validates proposals but never generates or executes trades."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal
Direction = Literal["LONG", "SHORT", "NO_TRADE"]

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

def validate_signal(proposal: SignalProposal, *, now_ms: int, max_age_ms: int = 15000, min_confidence: Decimal = Decimal("0.65")) -> SignalValidation:
    def reject(reason): return SignalValidation(False, reason, proposal)
    if not proposal.symbol.strip() or not proposal.model_id.strip(): return reject("symbol and model_id are required")
    if proposal.direction not in ("LONG", "SHORT", "NO_TRADE"): return reject("unsupported direction")
    try: confidence = Decimal(str(proposal.confidence))
    except (InvalidOperation, ValueError, TypeError): return reject("confidence must be numeric")
    if not confidence.is_finite() or not Decimal(0) <= confidence <= Decimal(1): return reject("confidence must be between 0 and 1")
    if not isinstance(proposal.generated_at_ms, int) or proposal.generated_at_ms <= 0: return reject("generated_at_ms must be a positive integer")
    age = now_ms - proposal.generated_at_ms
    if age < 0 or age > max_age_ms: return reject("inference result is stale or from the future")
    if proposal.direction == "NO_TRADE": return SignalValidation(True, "NO_TRADE accepted; no order may be proposed", proposal)
    if confidence < min_confidence: return reject("confidence below configured research threshold")
    if any(value is None for value in (proposal.entry, proposal.stop, proposal.take_profit)): return reject("trade proposal requires entry, stop, and take-profit")
    return SignalValidation(True, "proposal schema accepted; risk engine must still approve", proposal)
