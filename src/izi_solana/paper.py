"""Deterministic in-memory Solana swap simulator.

This module is intentionally offline and paper-only. It contains no RPC client,
wallet connector, signer, private-key loader, transaction builder, or submit API.
Its journal and idempotency map are process-memory only and are not suitable
for live execution or restart recovery.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal

from .policy import SwapIntent, SwapPolicy, evaluate_swap_intent, _is_base58_address


PaperStatus = Literal["FILLED", "REJECTED"]


@dataclass(frozen=True)
class PaperLimits:
    """Explicit limits for one input mint; raw token units are mint-specific."""

    input_mint: str
    max_input_per_trade_raw: int
    max_daily_input_raw: int
    max_network_fee_per_trade_lamports: int
    max_daily_network_fee_lamports: int

    def __post_init__(self) -> None:
        if not _is_base58_address(self.input_mint):
            raise ValueError("input_mint must be a valid Base58 address")
        integer_fields = (
            "max_input_per_trade_raw",
            "max_daily_input_raw",
            "max_network_fee_per_trade_lamports",
            "max_daily_network_fee_lamports",
        )
        for name in integer_fields:
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.max_input_per_trade_raw <= 0 or self.max_daily_input_raw <= 0:
            raise ValueError("input spend limits must be greater than zero")
        if self.max_daily_input_raw < self.max_input_per_trade_raw:
            raise ValueError("daily input limit cannot be lower than per-trade input limit")
        if self.max_network_fee_per_trade_lamports <= 0:
            raise ValueError("per-trade network fee limit must be greater than zero")
        if self.max_daily_network_fee_lamports < self.max_network_fee_per_trade_lamports:
            raise ValueError("daily network fee limit cannot be lower than per-trade fee limit")


@dataclass(frozen=True)
class PaperSwapResult:
    intent_id: str
    status: PaperStatus
    accepted: bool
    reason: str
    input_mint: str
    output_mint: str
    input_amount_raw: int | None
    actual_output_raw: int | None
    network_fee_lamports: int | None
    simulated_at_ms: int
    duplicate: bool = False
    can_sign: bool = False
    can_submit: bool = False


class PaperSwapEngine:
    """Thread-safe, in-memory simulator for one configured input mint.

    A successful paper fill transfers synthetic token balances and charges a
    synthetic SOL network fee. It does not model fiat valuation, PnL, pool
    execution, token taxes, or real transaction finality.
    """

    def __init__(
        self,
        *,
        policy: SwapPolicy,
        limits: PaperLimits,
        initial_token_balances: dict[str, int],
        initial_sol_balance_lamports: int,
    ) -> None:
        if policy.mode != "PAPER":
            raise ValueError("PaperSwapEngine requires explicit PAPER mode")
        if policy.max_slippage_bps is None or policy.max_price_impact_bps is None:
            raise ValueError("PaperSwapEngine requires explicit slippage and price-impact thresholds")
        if type(initial_sol_balance_lamports) is not int or initial_sol_balance_lamports < 0:
            raise ValueError("initial SOL balance must be a non-negative integer")

        balances: dict[str, int] = {}
        for mint, balance in initial_token_balances.items():
            if not _is_base58_address(mint):
                raise ValueError("initial token balance contains an invalid mint address")
            if type(balance) is not int or balance < 0:
                raise ValueError("initial token balances must be non-negative integers")
            balances[mint] = balance

        self._policy = policy
        self._limits = limits
        self._token_balances = balances
        self._sol_balance_lamports = initial_sol_balance_lamports
        self._daily_input_spend: dict[str, int] = {}
        self._daily_network_fees: dict[str, int] = {}
        self._results_by_intent: dict[str, PaperSwapResult] = {}
        self._intents_by_id: dict[str, SwapIntent] = {}
        self._source_events: set[tuple[str, str]] = set()
        self._journal: list[PaperSwapResult] = []
        self._halted = False
        self._halt_reason = ""
        self._lock = threading.RLock()

    @property
    def token_balances(self) -> dict[str, int]:
        with self._lock:
            return dict(self._token_balances)

    @property
    def sol_balance_lamports(self) -> int:
        with self._lock:
            return self._sol_balance_lamports

    @property
    def journal(self) -> tuple[PaperSwapResult, ...]:
        with self._lock:
            return tuple(self._journal)

    @property
    def kill_switch_active(self) -> bool:
        with self._lock:
            return self._halted

    @property
    def kill_switch_reason(self) -> str:
        with self._lock:
            return self._halt_reason

    def activate_kill_switch(self, reason: str) -> None:
        """Permanently halt new simulations in this engine instance."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("kill switch reason is required")
        with self._lock:
            self._halted = True
            self._halt_reason = reason.strip()

    def _utc_day(self, timestamp_ms: int) -> str:
        # Integer arithmetic avoids float rounding at UTC day boundaries.
        epoch = date(1970, 1, 1)
        utc_day = epoch + timedelta(days=timestamp_ms // 86_400_000)
        return utc_day.isoformat()

    def _result(
        self,
        intent: SwapIntent,
        *,
        accepted: bool,
        reason: str,
        status: PaperStatus,
        actual_output_raw: int | None,
        network_fee_lamports: int | None,
        simulated_at_ms: int,
    ) -> PaperSwapResult:
        return PaperSwapResult(
            intent_id=str(intent.intent_id),
            status=status,
            accepted=accepted,
            reason=reason,
            input_mint=str(intent.input_mint),
            output_mint=str(intent.output_mint),
            input_amount_raw=(
                intent.input_amount_raw if type(intent.input_amount_raw) is int else None
            ),
            actual_output_raw=actual_output_raw,
            network_fee_lamports=network_fee_lamports,
            simulated_at_ms=simulated_at_ms,
        )

    def _reject(
        self,
        intent: SwapIntent,
        reason: str,
        simulated_at_ms: int,
        actual_output_raw: int | None,
        network_fee_lamports: int | None,
    ) -> PaperSwapResult:
        result = self._result(
            intent,
            accepted=False,
            reason=reason,
            status="REJECTED",
            actual_output_raw=actual_output_raw,
            network_fee_lamports=network_fee_lamports,
            simulated_at_ms=simulated_at_ms,
        )
        if isinstance(intent.intent_id, str) and intent.intent_id:
            self._results_by_intent[intent.intent_id] = result
            self._intents_by_id[intent.intent_id] = intent
            self._journal.append(result)
        return result

    def simulate(
        self,
        intent: SwapIntent,
        *,
        actual_output_raw: int,
        network_fee_lamports: int,
        simulated_at_ms: int,
    ) -> PaperSwapResult:
        """Apply one deterministic simulated fill or rejection.

        Replaying an intent id returns its first result without applying a
        second balance change. A source-wallet/signature pair can be consumed
        only once per engine instance.
        """
        with self._lock:
            if not isinstance(intent, SwapIntent):
                raise TypeError("intent must be a SwapIntent")
            if type(simulated_at_ms) is not int or simulated_at_ms <= 0:
                raise ValueError("simulated_at_ms must be a positive integer")

            if isinstance(intent.intent_id, str) and intent.intent_id in self._results_by_intent:
                previous = self._results_by_intent[intent.intent_id]
                if self._intents_by_id[intent.intent_id] == intent:
                    return replace(previous, duplicate=True)
                conflict = self._result(
                    intent,
                    accepted=False,
                    reason="intent_id was already used for a different swap intent",
                    status="REJECTED",
                    actual_output_raw=actual_output_raw if type(actual_output_raw) is int else None,
                    network_fee_lamports=network_fee_lamports if type(network_fee_lamports) is int else None,
                    simulated_at_ms=simulated_at_ms,
                )
                self._journal.append(conflict)
                return conflict

            if self._halted:
                return self._reject(
                    intent, f"paper kill switch active: {self._halt_reason}",
                    simulated_at_ms,
                    actual_output_raw if type(actual_output_raw) is int else None,
                    network_fee_lamports if type(network_fee_lamports) is int else None,
                )

            if type(actual_output_raw) is not int or actual_output_raw <= 0:
                return self._reject(
                    intent, "actual_output_raw must be a positive integer", simulated_at_ms,
                    None, network_fee_lamports if type(network_fee_lamports) is int else None,
                )
            if type(network_fee_lamports) is not int or network_fee_lamports < 0:
                return self._reject(
                    intent, "network_fee_lamports must be a non-negative integer", simulated_at_ms,
                    actual_output_raw, None,
                )

            decision = evaluate_swap_intent(intent, self._policy, now_ms=simulated_at_ms)
            if not decision.approved:
                return self._reject(
                    intent, decision.reason, simulated_at_ms, actual_output_raw, network_fee_lamports
                )

            if intent.copy_trade:
                source_event = (intent.source_wallet, intent.source_signature)
                if source_event in self._source_events:
                    return self._reject(
                        intent, "copy-trade source event was already simulated",
                        simulated_at_ms, actual_output_raw, network_fee_lamports,
                    )
                # Consume a validated source event before any spend/balance checks,
                # so repeated signals cannot be retried later with a new intent ID.
                self._source_events.add(source_event)

            if intent.input_mint != self._limits.input_mint:
                return self._reject(
                    intent, "input mint is outside this simulator's configured scope",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )
            if intent.input_amount_raw > self._limits.max_input_per_trade_raw:
                return self._reject(
                    intent, "per-trade input limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )
            if network_fee_lamports > self._limits.max_network_fee_per_trade_lamports:
                return self._reject(
                    intent, "per-trade network fee limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )
            if actual_output_raw < intent.minimum_output_raw:
                return self._reject(
                    intent, "simulated output is below the quote's minimum output",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )

            utc_day = self._utc_day(simulated_at_ms)
            daily_input = self._daily_input_spend.get(utc_day, 0)
            daily_fee = self._daily_network_fees.get(utc_day, 0)
            if daily_input + intent.input_amount_raw > self._limits.max_daily_input_raw:
                return self._reject(
                    intent, "daily input spend limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )
            if daily_fee + network_fee_lamports > self._limits.max_daily_network_fee_lamports:
                return self._reject(
                    intent, "daily network fee limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )

            input_balance = self._token_balances.get(intent.input_mint, 0)
            if input_balance < intent.input_amount_raw:
                return self._reject(
                    intent, "insufficient simulated input-token balance",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )
            if self._sol_balance_lamports < network_fee_lamports:
                return self._reject(
                    intent, "insufficient simulated SOL balance for network fee",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                )

            # All validations pass. Apply the simulated state transition atomically.
            self._token_balances[intent.input_mint] = input_balance - intent.input_amount_raw
            self._token_balances[intent.output_mint] = (
                self._token_balances.get(intent.output_mint, 0) + actual_output_raw
            )
            self._sol_balance_lamports -= network_fee_lamports
            self._daily_input_spend[utc_day] = daily_input + intent.input_amount_raw
            self._daily_network_fees[utc_day] = daily_fee + network_fee_lamports

            result = self._result(
                intent,
                accepted=True,
                reason="paper fill recorded; no wallet signing or transaction submission occurred",
                status="FILLED",
                actual_output_raw=actual_output_raw,
                network_fee_lamports=network_fee_lamports,
                simulated_at_ms=simulated_at_ms,
            )
            self._results_by_intent[intent.intent_id] = result
            self._intents_by_id[intent.intent_id] = intent
            self._journal.append(result)
            return result
