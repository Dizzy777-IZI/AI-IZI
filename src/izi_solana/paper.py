"""Deterministic Solana swap simulator.

The simulator is paper-only and has no RPC, wallet, private-key, signing,
transaction-building, or submit path. State may remain in memory or be backed
by the optional SQLCipher journal.
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from .policy import SwapIntent, SwapPolicy, evaluate_swap_intent, _is_base58_address
from .storage import EncryptedPaperJournal, PaperJournalConflictError, PaperJournalError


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
    """Thread-safe simulator for one configured input mint.

    Successful simulated fills adjust synthetic balances and synthetic SOL
    fees. The model does not calculate fiat valuation/PnL or simulate actual
    pool execution, token taxes, or transaction finality.

    Supplying both journal_path and journal_passphrase enables an encrypted,
    append-only SQLCipher journal. The passphrase is kept in process memory
    only. Omitting both uses a volatile in-memory simulator.
    """

    def __init__(
        self,
        *,
        policy: SwapPolicy,
        limits: PaperLimits,
        initial_token_balances: dict[str, int],
        initial_sol_balance_lamports: int,
        journal_path: str | Path | None = None,
        journal_passphrase: str | None = None,
    ) -> None:
        if policy.mode != "PAPER":
            raise ValueError("PaperSwapEngine requires explicit PAPER mode")
        if policy.max_slippage_bps is None or policy.max_price_impact_bps is None:
            raise ValueError("PaperSwapEngine requires explicit slippage and price-impact thresholds")
        if type(initial_sol_balance_lamports) is not int or initial_sol_balance_lamports < 0:
            raise ValueError("initial SOL balance must be a non-negative integer")
        if (journal_path is None) != (journal_passphrase is None):
            raise ValueError("journal_path and journal_passphrase must be supplied together")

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
        self._store: EncryptedPaperJournal | None = None
        self._journal_version = 0

        if journal_path is not None and journal_passphrase is not None:
            fingerprint = self._configuration_fingerprint(
                policy, limits, balances, initial_sol_balance_lamports
            )
            self._store = EncryptedPaperJournal(
                journal_path,
                journal_passphrase,
                config_fingerprint=fingerprint,
                initial_token_balances=balances,
                initial_sol_balance_lamports=initial_sol_balance_lamports,
            )
            self._restore_from_store(self._store.snapshot())

    @staticmethod
    def _configuration_fingerprint(
        policy: SwapPolicy,
        limits: PaperLimits,
        balances: dict[str, int],
        sol_balance: int,
    ) -> str:
        payload = {
            "policy": {
                "mode": policy.mode,
                "max_slippage_bps": policy.max_slippage_bps,
                "max_price_impact_bps": (
                    None if policy.max_price_impact_bps is None else str(policy.max_price_impact_bps)
                ),
                "max_quote_age_ms": policy.max_quote_age_ms,
                "allowed_source_wallets": sorted(policy.allowed_source_wallets),
            },
            "limits": {
                "input_mint": limits.input_mint,
                "max_input_per_trade_raw": limits.max_input_per_trade_raw,
                "max_daily_input_raw": limits.max_daily_input_raw,
                "max_network_fee_per_trade_lamports": limits.max_network_fee_per_trade_lamports,
                "max_daily_network_fee_lamports": limits.max_daily_network_fee_lamports,
            },
            "initial_token_balances": dict(sorted(balances.items())),
            "initial_sol_balance_lamports": sol_balance,
        }
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _intent_to_dict(intent: SwapIntent) -> dict:
        return {
            "intent_id": intent.intent_id,
            "network": intent.network,
            "input_mint": intent.input_mint,
            "output_mint": intent.output_mint,
            "input_amount_raw": intent.input_amount_raw,
            "minimum_output_raw": intent.minimum_output_raw,
            "quote_timestamp_ms": intent.quote_timestamp_ms,
            "slippage_bps": intent.slippage_bps,
            "price_impact_bps": str(intent.price_impact_bps),
            "copy_trade": intent.copy_trade,
            "source_wallet": intent.source_wallet,
            "source_signature": intent.source_signature,
            "source_timestamp_ms": intent.source_timestamp_ms,
        }

    @staticmethod
    def _intent_from_json(raw: str) -> SwapIntent:
        data = json.loads(raw)
        data["price_impact_bps"] = Decimal(str(data["price_impact_bps"]))
        return SwapIntent(**data)

    @staticmethod
    def _result_to_json(result: PaperSwapResult) -> str:
        return json.dumps(
            {
                "intent_id": result.intent_id,
                "status": result.status,
                "accepted": result.accepted,
                "reason": result.reason,
                "input_mint": result.input_mint,
                "output_mint": result.output_mint,
                "input_amount_raw": result.input_amount_raw,
                "actual_output_raw": result.actual_output_raw,
                "network_fee_lamports": result.network_fee_lamports,
                "simulated_at_ms": result.simulated_at_ms,
                "duplicate": result.duplicate,
                "can_sign": result.can_sign,
                "can_submit": result.can_submit,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    @staticmethod
    def _result_from_json(raw: str) -> PaperSwapResult:
        return PaperSwapResult(**json.loads(raw))

    def _restore_from_store(self, snapshot: dict) -> None:
        self._journal_version = int(snapshot["version"])
        self._token_balances = dict(snapshot["initial_token_balances"])
        self._sol_balance_lamports = int(snapshot["initial_sol_balance_lamports"])
        self._halted = bool(snapshot["kill_switch_active"])
        self._halt_reason = str(snapshot["kill_switch_reason"])
        self._source_events = set(snapshot["source_events"])

        for row in snapshot["events"]:
            intent = self._intent_from_json(row["intent_json"])
            result = self._result_from_json(row["result_json"])
            if result.intent_id != str(intent.intent_id) or result.status not in ("FILLED", "REJECTED"):
                raise PaperJournalError("paper journal contains an inconsistent event record")
            if intent.intent_id in self._results_by_intent:
                raise PaperJournalError("paper journal contains a duplicate intent ID")
            self._results_by_intent[intent.intent_id] = result
            self._intents_by_id[intent.intent_id] = intent
            self._journal.append(result)

            if result.accepted:
                if (
                    result.status != "FILLED"
                    or type(result.input_amount_raw) is not int
                    or type(result.actual_output_raw) is not int
                    or type(result.network_fee_lamports) is not int
                    or result.input_amount_raw <= 0
                    or result.actual_output_raw <= 0
                    or result.network_fee_lamports < 0
                ):
                    raise PaperJournalError("paper journal contains invalid simulated fill values")
                current_input = self._token_balances.get(result.input_mint, 0)
                if current_input < result.input_amount_raw:
                    raise PaperJournalError("paper journal replay would produce a negative token balance")
                if self._sol_balance_lamports < result.network_fee_lamports:
                    raise PaperJournalError("paper journal replay would produce a negative SOL balance")
                self._token_balances[result.input_mint] = current_input - result.input_amount_raw
                self._token_balances[result.output_mint] = (
                    self._token_balances.get(result.output_mint, 0) + result.actual_output_raw
                )
                self._sol_balance_lamports -= result.network_fee_lamports
                day = self._utc_day(result.simulated_at_ms)
                self._daily_input_spend[day] = (
                    self._daily_input_spend.get(day, 0) + result.input_amount_raw
                )
                self._daily_network_fees[day] = (
                    self._daily_network_fees.get(day, 0) + result.network_fee_lamports
                )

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

    @property
    def persistent_journal_enabled(self) -> bool:
        return self._store is not None

    def activate_kill_switch(self, reason: str) -> None:
        """Permanently halt new simulations for this journal state."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("kill switch reason is required")
        with self._lock:
            if self._halted:
                return
            if self._store is not None:
                try:
                    self._journal_version = self._store.activate_kill_switch(
                        expected_version=self._journal_version, reason=reason.strip()
                    )
                except PaperJournalError:
                    self._halted = True
                    self._halt_reason = "encrypted journal conflict; reopen and reconcile"
                    raise PaperJournalError(self._halt_reason) from None
            self._halted = True
            self._halt_reason = reason.strip()

    def _utc_day(self, timestamp_ms: int) -> str:
        # Integer arithmetic avoids float rounding at UTC day boundaries.
        epoch = date(1970, 1, 1)
        utc_day = epoch + timedelta(days=timestamp_ms // 86_400_000)
        return utc_day.isoformat()

    def _persist_result(
        self,
        intent: SwapIntent,
        result: PaperSwapResult,
        source_event: tuple[str, str] | None = None,
    ) -> None:
        if self._store is None or not isinstance(intent.intent_id, str) or not intent.intent_id:
            return
        try:
            self._journal_version = self._store.append_event(
                expected_version=self._journal_version,
                intent_id=intent.intent_id,
                intent_json=json.dumps(
                    self._intent_to_dict(intent),
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                result_json=self._result_to_json(result),
                created_at_ms=result.simulated_at_ms,
                source_event=source_event,
            )
        except PaperJournalConflictError:
            self._halted = True
            self._halt_reason = "encrypted journal conflict; stop and reopen the simulator"
            raise PaperJournalError(self._halt_reason) from None
        except PaperJournalError:
            self._halted = True
            self._halt_reason = "encrypted paper journal write failed; stop the simulator"
            raise PaperJournalError(self._halt_reason) from None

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
        source_event: tuple[str, str] | None = None,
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
            self._persist_result(intent, result, source_event)
            self._results_by_intent[intent.intent_id] = result
            self._intents_by_id[intent.intent_id] = intent
            self._journal.append(result)
            if source_event is not None:
                self._source_events.add(source_event)
        return result

    def simulate(
        self,
        intent: SwapIntent,
        *,
        actual_output_raw: int,
        network_fee_lamports: int,
        simulated_at_ms: int,
    ) -> PaperSwapResult:
        """Apply one deterministic simulated fill or rejection."""
        with self._lock:
            if not isinstance(intent, SwapIntent):
                raise TypeError("intent must be a SwapIntent")
            if type(simulated_at_ms) is not int or simulated_at_ms <= 0:
                raise ValueError("simulated_at_ms must be a positive integer")

            if isinstance(intent.intent_id, str) and intent.intent_id in self._results_by_intent:
                previous = self._results_by_intent[intent.intent_id]
                if self._intents_by_id[intent.intent_id] == intent:
                    return replace(previous, duplicate=True)
                return self._result(
                    intent,
                    accepted=False,
                    reason="intent_id was already used for a different swap intent",
                    status="REJECTED",
                    actual_output_raw=actual_output_raw if type(actual_output_raw) is int else None,
                    network_fee_lamports=network_fee_lamports if type(network_fee_lamports) is int else None,
                    simulated_at_ms=simulated_at_ms,
                )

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

            source_event_to_consume: tuple[str, str] | None = None
            if intent.copy_trade:
                source_event = (intent.source_wallet, intent.source_signature)
                if source_event in self._source_events:
                    return self._reject(
                        intent, "copy-trade source event was already simulated",
                        simulated_at_ms, actual_output_raw, network_fee_lamports,
                    )
                source_event_to_consume = source_event

            if intent.input_mint != self._limits.input_mint:
                return self._reject(
                    intent, "input mint is outside this simulator's configured scope",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )
            if intent.input_amount_raw > self._limits.max_input_per_trade_raw:
                return self._reject(
                    intent, "per-trade input limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )
            if network_fee_lamports > self._limits.max_network_fee_per_trade_lamports:
                return self._reject(
                    intent, "per-trade network fee limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )
            if actual_output_raw < intent.minimum_output_raw:
                return self._reject(
                    intent, "simulated output is below the quote's minimum output",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )

            utc_day = self._utc_day(simulated_at_ms)
            daily_input = self._daily_input_spend.get(utc_day, 0)
            daily_fee = self._daily_network_fees.get(utc_day, 0)
            if daily_input + intent.input_amount_raw > self._limits.max_daily_input_raw:
                return self._reject(
                    intent, "daily input spend limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )
            if daily_fee + network_fee_lamports > self._limits.max_daily_network_fee_lamports:
                return self._reject(
                    intent, "daily network fee limit exceeded",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )

            input_balance = self._token_balances.get(intent.input_mint, 0)
            if input_balance < intent.input_amount_raw:
                return self._reject(
                    intent, "insufficient simulated input-token balance",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )
            if self._sol_balance_lamports < network_fee_lamports:
                return self._reject(
                    intent, "insufficient simulated SOL balance for network fee",
                    simulated_at_ms, actual_output_raw, network_fee_lamports,
                    source_event=source_event_to_consume,
                )

            # Persist the exact result before applying memory state. A failed or
            # stale journal commit therefore cannot leave an unrecorded fill.
            next_input_balance = input_balance - intent.input_amount_raw
            next_output_balance = self._token_balances.get(intent.output_mint, 0) + actual_output_raw
            next_sol_balance = self._sol_balance_lamports - network_fee_lamports
            result = self._result(
                intent,
                accepted=True,
                reason="paper fill recorded; no wallet signing or transaction submission occurred",
                status="FILLED",
                actual_output_raw=actual_output_raw,
                network_fee_lamports=network_fee_lamports,
                simulated_at_ms=simulated_at_ms,
            )
            self._persist_result(intent, result, source_event_to_consume)

            self._token_balances[intent.input_mint] = next_input_balance
            self._token_balances[intent.output_mint] = next_output_balance
            self._sol_balance_lamports = next_sol_balance
            self._daily_input_spend[utc_day] = daily_input + intent.input_amount_raw
            self._daily_network_fees[utc_day] = daily_fee + network_fee_lamports
            if source_event_to_consume is not None:
                self._source_events.add(source_event_to_consume)
            if isinstance(intent.intent_id, str) and intent.intent_id:
                self._results_by_intent[intent.intent_id] = result
                self._intents_by_id[intent.intent_id] = intent
            self._journal.append(result)
            return result
