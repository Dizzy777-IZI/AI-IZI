"""Fail-closed, paper-only Solana swap intent validation.

This module deliberately has no RPC, wallet, private-key, signing, or submit path.
Only PAPER mode can approve an intent, and every approved result remains
non-executable (can_sign=False, can_submit=False).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

ExecutionMode = Literal[
    "DISABLED",
    "READ_ONLY",
    "PAPER",
    "DEVNET",
    "PHANTOM_APPROVAL",
    "AUTONOMOUS",
]

_SUPPORTED_NETWORKS = frozenset({"mainnet-beta", "devnet"})
_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_INTENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MAX_QUOTE_AGE_MS = 15_000
MAX_SOURCE_EVENT_AGE_MS = 30_000
MAX_SUPPORTED_TIMESTAMP_MS = 253_402_300_799_999


def _bps(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _base58_decoded_length(value: object) -> int | None:
    """Return decoded byte length for a Base58 string, or None if malformed."""
    if not isinstance(value, str) or not value or len(value) > 88:
        return None
    number = 0
    for char in value:
        digit = _BASE58_ALPHABET.find(char)
        if digit < 0:
            return None
        number = number * 58 + digit
    leading_zero_bytes = len(value) - len(value.lstrip("1"))
    significant_bytes = (number.bit_length() + 7) // 8
    return leading_zero_bytes + significant_bytes


def _is_base58_address(value: object) -> bool:
    return _base58_decoded_length(value) == 32


def _is_base58_signature(value: object) -> bool:
    return _base58_decoded_length(value) == 64


@dataclass(frozen=True)
class SwapIntent:
    """A quote-derived swap proposal; it is not a signed transaction."""

    intent_id: str
    network: str
    input_mint: str
    output_mint: str
    input_amount_raw: int
    minimum_output_raw: int
    quote_timestamp_ms: int
    slippage_bps: int
    price_impact_bps: Decimal
    copy_trade: bool = False
    source_wallet: str | None = None
    source_signature: str | None = None
    source_timestamp_ms: int | None = None


@dataclass(frozen=True)
class SwapPolicy:
    """Operator-supplied research thresholds; these are not live-trading defaults."""

    mode: ExecutionMode = "DISABLED"
    max_slippage_bps: int | None = None
    max_price_impact_bps: Decimal | None = None
    max_quote_age_ms: int = MAX_QUOTE_AGE_MS
    allowed_source_wallets: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.mode not in {
            "DISABLED",
            "READ_ONLY",
            "PAPER",
            "DEVNET",
            "PHANTOM_APPROVAL",
            "AUTONOMOUS",
        }:
            raise ValueError("unsupported execution mode")
        if self.max_slippage_bps is not None and (
            type(self.max_slippage_bps) is not int
            or not 0 <= self.max_slippage_bps <= 10_000
        ):
            raise ValueError("max_slippage_bps must be an integer from 0 to 10000")
        if self.max_price_impact_bps is not None:
            impact = _bps(self.max_price_impact_bps, "max_price_impact_bps")
            if not Decimal("0") <= impact <= Decimal("10000"):
                raise ValueError("max_price_impact_bps must be between 0 and 10000")
            object.__setattr__(self, "max_price_impact_bps", impact)
        if (
            type(self.max_quote_age_ms) is not int
            or not 1 <= self.max_quote_age_ms <= MAX_QUOTE_AGE_MS
        ):
            raise ValueError("max_quote_age_ms must be between 1 and 15000")
        if any(not _is_base58_address(address) for address in self.allowed_source_wallets):
            raise ValueError("allowed source wallet entries must be valid Base58 addresses")


@dataclass(frozen=True)
class ExecutionDecision:
    approved: bool
    reason: str
    intent_id: str
    mode: str
    can_sign: bool = False
    can_submit: bool = False
    simulated_only: bool = True


def evaluate_swap_intent(
    intent: SwapIntent,
    policy: SwapPolicy = SwapPolicy(),
    *,
    now_ms: int,
) -> ExecutionDecision:
    """Validate a swap proposal for paper simulation only.

    No execution mode other than PAPER can approve an intent. Even an approved
    PAPER decision cannot sign or submit a transaction.
    """
    def reject(reason: str) -> ExecutionDecision:
        return ExecutionDecision(False, reason, str(intent.intent_id), policy.mode)

    if policy.mode != "PAPER":
        return reject("only PAPER mode is implemented; signing and submission are disabled")
    if policy.max_slippage_bps is None or policy.max_price_impact_bps is None:
        return reject("paper policy requires explicit slippage and price-impact thresholds")

    if not isinstance(intent.intent_id, str) or not _INTENT_ID_RE.fullmatch(intent.intent_id):
        return reject("intent_id is missing or invalid")
    if intent.network not in _SUPPORTED_NETWORKS:
        return reject("unsupported Solana network")
    if not _is_base58_address(intent.input_mint) or not _is_base58_address(intent.output_mint):
        return reject("input and output mints must be valid Base58 addresses")
    if intent.input_mint == intent.output_mint:
        return reject("input and output mints must be different")
    if type(intent.input_amount_raw) is not int or intent.input_amount_raw <= 0:
        return reject("input_amount_raw must be a positive integer")
    if type(intent.minimum_output_raw) is not int or intent.minimum_output_raw <= 0:
        return reject("minimum_output_raw must be a positive integer")
    if type(now_ms) is not int or not 0 < now_ms <= MAX_SUPPORTED_TIMESTAMP_MS:
        return reject("now_ms must be a supported positive Unix-millisecond timestamp")
    if (
        type(intent.quote_timestamp_ms) is not int
        or not 0 < intent.quote_timestamp_ms <= MAX_SUPPORTED_TIMESTAMP_MS
    ):
        return reject("quote timestamp must be a supported positive Unix-millisecond timestamp")
    quote_age = now_ms - intent.quote_timestamp_ms
    if quote_age < 0 or quote_age > policy.max_quote_age_ms:
        return reject("quote is stale or timestamp is in the future")
    if type(intent.slippage_bps) is not int or not 0 <= intent.slippage_bps <= policy.max_slippage_bps:
        return reject("slippage exceeds the configured paper threshold")
    try:
        price_impact = _bps(intent.price_impact_bps, "price_impact_bps")
    except ValueError as exc:
        return reject(str(exc))
    if not Decimal("0") <= price_impact <= policy.max_price_impact_bps:
        return reject("price impact exceeds the configured paper threshold")

    if intent.copy_trade:
        if not _is_base58_address(intent.source_wallet):
            return reject("copy-trade source wallet is missing or invalid")
        if intent.source_wallet not in policy.allowed_source_wallets:
            return reject("copy-trade source wallet is not allowlisted")
        if not _is_base58_signature(intent.source_signature):
            return reject("copy-trade source transaction signature must decode to 64 bytes")
        if (
            type(intent.source_timestamp_ms) is not int
            or not 0 < intent.source_timestamp_ms <= MAX_SUPPORTED_TIMESTAMP_MS
        ):
            return reject("copy-trade source timestamp is missing or invalid")
        source_age = now_ms - intent.source_timestamp_ms
        if source_age < 0 or source_age > MAX_SOURCE_EVENT_AGE_MS:
            return reject("copy-trade source event is stale or from the future")
    elif (
        intent.source_wallet is not None
        or intent.source_signature is not None
        or intent.source_timestamp_ms is not None
    ):
        return reject("source metadata may only be supplied for an explicit copy-trade")

    return ExecutionDecision(
        True,
        "paper policy passed; no wallet signing or transaction submission is possible",
        intent.intent_id,
        policy.mode,
        can_sign=False,
        can_submit=False,
        simulated_only=True,
    )
