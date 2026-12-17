"""Build and sync isolated append-only Solana/Bybit PAPER records.

Solana input is a snapshot from the existing encrypted PaperSwapEngine journal.
Bybit input is a risk-decision journal snapshot; it is deliberately not a fill,
position, order, or exchange execution journal.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from .client import SupabaseRestClient, SupabaseRequestError
from .integrity import RecordDigest


_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_MINT = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_SYMBOL = re.compile(r"^[A-Z0-9]{2,20}USDT$")


class PaperSyncError(RuntimeError):
    """PAPER ledger conversion or remote reconciliation failed."""


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        raise PaperSyncError("PAPER journal contains non-JSON or non-finite data.") from None


def _event_key(parts: list[Any]) -> str:
    return hashlib.sha256(_canonical(parts).encode("utf-8")).hexdigest()


def _fingerprint(value: str) -> str:
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise PaperSyncError("PAPER configuration fingerprint must be a lowercase SHA-256 hex digest.")
    return value


_SENSITIVE_JSON_KEYS = frozenset({
    "privatekey", "secret", "secretkey", "seed", "seedphrase", "mnemonic",
    "password", "passwd", "apikey", "accesstoken", "refreshtoken",
    "authorization", "servicerolekey", "credential", "credentials", "clientsecret",
})


def _reject_sensitive_json_keys(value: Any, field: str) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str) and re.sub(r"[^a-z0-9]", "", key.lower()) in _SENSITIVE_JSON_KEYS:
                raise PaperSyncError(f"PAPER {field} contains a credential-like field name.")
            _reject_sensitive_json_keys(nested, field)
    elif isinstance(value, list):
        for nested in value:
            _reject_sensitive_json_keys(nested, field)


def _json_object(raw: Any, field: str) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw, parse_constant=lambda _v: (_ for _ in ()).throw(ValueError()))
        except (ValueError, TypeError, json.JSONDecodeError):
            raise PaperSyncError(f"PAPER journal {field} contains invalid JSON.") from None
    if not isinstance(raw, dict):
        raise PaperSyncError(f"PAPER journal {field} must be an object.")
    _canonical(raw)
    _reject_sensitive_json_keys(raw, field)
    return raw


def _int(value: Any, field: str, *, minimum=0) -> int:
    if type(value) is not int or value < minimum or value > (1 << 63) - 1:
        raise PaperSyncError(f"PAPER journal integer {field} is invalid.")
    return value


def _decimal(value: Any, field: str, *, positive=False, nonnegative=False, max_value=None) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise PaperSyncError(f"PAPER journal numeric {field} is invalid.") from None
    if not number.is_finite() or (positive and number <= 0) or (nonnegative and number < 0):
        raise PaperSyncError(f"PAPER journal numeric {field} is outside the accepted range.")
    if max_value is not None and number > Decimal(str(max_value)):
        raise PaperSyncError(f"PAPER journal numeric {field} exceeds the hard limit.")
    return format(number.normalize(), "f")


def _solana_state_record(
    fingerprint: str,
    version: int,
    event_count: int,
    source_event_count: int,
    initial_balances: dict[str, int],
    current_balances: dict[str, int],
    initial_sol: int,
    current_sol: int,
    kill_switch: bool,
    kill_reason: str,
    snapshot_at_ms: int,
) -> dict:
    return {
        "event_key": _event_key(["solana_paper_state_snapshots", fingerprint, version]),
        "config_fingerprint": fingerprint,
        "journal_version": version,
        "event_count": event_count,
        "source_event_count": source_event_count,
        "initial_token_balances": dict(initial_balances),
        "current_token_balances": dict(current_balances),
        "initial_sol_balance_lamports": initial_sol,
        "current_sol_balance_lamports": current_sol,
        "kill_switch_active": kill_switch,
        "kill_switch_reason": kill_reason,
        "snapshot_at_ms": snapshot_at_ms,
    }


def build_solana_paper_records(snapshot: dict, config_fingerprint: str) -> dict[str, list[dict]]:
    """Reconstruct every append-only state version from the complete local journal."""
    fingerprint = _fingerprint(config_fingerprint)
    if not isinstance(snapshot, dict):
        raise PaperSyncError("Solana paper journal snapshot must be an object.")
    version = _int(snapshot.get("version"), "version")
    initial = snapshot.get("initial_token_balances")
    if not isinstance(initial, dict):
        raise PaperSyncError("Solana initial token balances must be an object.")
    initial_balances: dict[str, int] = {}
    for mint, amount in initial.items():
        if not isinstance(mint, str) or not _MINT.fullmatch(mint):
            raise PaperSyncError("Solana paper journal contains an invalid token mint.")
        initial_balances[mint] = _int(amount, "initial token balance")
    initial_sol = _int(snapshot.get("initial_sol_balance_lamports"), "initial_sol_balance_lamports")
    kill_switch = snapshot.get("kill_switch_active")
    kill_reason = snapshot.get("kill_switch_reason")
    if type(kill_switch) is not bool or not isinstance(kill_reason, str):
        raise PaperSyncError("Solana paper kill-switch state is malformed.")
    if kill_switch != bool(kill_reason.strip()):
        raise PaperSyncError("Solana paper kill-switch reason/state is inconsistent.")

    source_events = snapshot.get("source_events")
    events = snapshot.get("events")
    if not isinstance(source_events, list) or not isinstance(events, list):
        raise PaperSyncError("Solana paper journal event collections are malformed.")
    if version != len(events) + int(kill_switch):
        raise PaperSyncError("Solana paper journal version does not reconcile with event and kill-switch history.")

    expected_sources = set()
    for pair in source_events:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise PaperSyncError("Solana source event identity is malformed.")
        wallet, signature = pair
        if not isinstance(wallet, str) or not wallet.strip() or not isinstance(signature, str) or not signature.strip():
            raise PaperSyncError("Solana source wallet/signature is missing.")
        if (wallet, signature) in expected_sources:
            raise PaperSyncError("Solana source-event snapshot contains duplicate deduplication keys.")
        expected_sources.add((wallet, signature))

    journal_rows = []
    source_rows = []
    state_rows = [
        _solana_state_record(
            fingerprint, 0, 0, 0, initial_balances, initial_balances,
            initial_sol, initial_sol, False, "", 0,
        )
    ]
    observed_sources = set()
    first_intent_by_source = {}
    current_balances = dict(initial_balances)
    current_sol = initial_sol
    previous_seq = 0

    for row in events:
        if not isinstance(row, dict):
            raise PaperSyncError("Solana paper event row must be an object.")
        seq = _int(row.get("seq"), "event sequence", minimum=1)
        if seq != previous_seq + 1:
            raise PaperSyncError("Solana paper journal sequence has a gap or duplicate.")
        previous_seq = seq

        intent_id = row.get("intent_id")
        if not isinstance(intent_id, str) or not intent_id.strip() or len(intent_id) > 128:
            raise PaperSyncError("Solana paper intent ID is invalid.")
        intent = _json_object(row.get("intent_json"), "intent_json")
        result = _json_object(row.get("result_json"), "result_json")
        if intent.get("intent_id") != intent_id or result.get("intent_id") != intent_id:
            raise PaperSyncError("Solana paper intent ID does not match stored JSON.")
        status = result.get("status")
        accepted = result.get("accepted")
        if status not in {"FILLED", "REJECTED"} or type(accepted) is not bool or (status == "FILLED") is not accepted:
            raise PaperSyncError("Solana paper event status/accepted flag is inconsistent.")
        if result.get("can_sign") is not False or result.get("can_submit") is not False:
            raise PaperSyncError("Solana paper journal must prove no signing or submission.")
        created_at = _int(row.get("created_at_ms"), "created_at_ms")

        journal_rows.append({
            "event_key": _event_key(["solana_paper_journal_events", fingerprint, seq, intent_id]),
            "config_fingerprint": fingerprint,
            "journal_version": seq,
            "source_sequence": seq,
            "intent_id": intent_id,
            "intent_json": intent,
            "result_json": result,
            "created_at_ms": created_at,
        })

        source_wallet = intent.get("source_wallet")
        source_signature = intent.get("source_signature")
        if source_wallet is not None or source_signature is not None:
            if not isinstance(source_wallet, str) or not source_wallet.strip():
                raise PaperSyncError("Solana copy-trade source wallet is invalid.")
            if not isinstance(source_signature, str) or not source_signature.strip():
                raise PaperSyncError("Solana copy-trade source signature is invalid.")
            pair = (source_wallet, source_signature)
            if pair not in expected_sources:
                raise PaperSyncError("Solana journal source intent is missing from source-event deduplication state.")
            if pair not in observed_sources:
                observed_sources.add(pair)
                first_intent_by_source[pair] = intent_id
                source_rows.append({
                    "event_key": _event_key(["solana_paper_source_events", fingerprint, source_wallet, source_signature]),
                    "config_fingerprint": fingerprint,
                    "source_wallet": source_wallet,
                    "source_signature": source_signature,
                    "first_intent_id": intent_id,
                })

        if accepted:
            input_mint = result.get("input_mint")
            output_mint = result.get("output_mint")
            if not isinstance(input_mint, str) or not _MINT.fullmatch(input_mint):
                raise PaperSyncError("Solana paper fill input mint is invalid.")
            if not isinstance(output_mint, str) or not _MINT.fullmatch(output_mint):
                raise PaperSyncError("Solana paper fill output mint is invalid.")
            input_amount = _int(result.get("input_amount_raw"), "input_amount_raw", minimum=1)
            output_amount = _int(result.get("actual_output_raw"), "actual_output_raw", minimum=1)
            network_fee = _int(result.get("network_fee_lamports"), "network_fee_lamports")
            available = current_balances.get(input_mint, 0)
            if available < input_amount or current_sol < network_fee:
                raise PaperSyncError("Solana paper journal replay would create a negative synthetic balance.")
            current_balances[input_mint] = available - input_amount
            current_balances[output_mint] = current_balances.get(output_mint, 0) + output_amount
            current_sol -= network_fee

        state_rows.append(_solana_state_record(
            fingerprint, seq, seq, len(observed_sources), initial_balances,
            current_balances, initial_sol, current_sol, False, "", created_at,
        ))

    if observed_sources != expected_sources:
        raise PaperSyncError("Solana source-event deduplication state does not match the journal intents.")

    if kill_switch:
        kill_time = _int(events[-1].get("created_at_ms"), "kill-switch snapshot time") if events else 0
        state_rows.append(_solana_state_record(
            fingerprint, version, len(events), len(observed_sources), initial_balances,
            current_balances, initial_sol, current_sol, True, kill_reason, kill_time,
        ))

    return {
        "solana_paper_journal_events": journal_rows,
        "solana_paper_source_events": source_rows,
        "solana_paper_state_snapshots": state_rows,
    }

def build_bybit_paper_records(snapshot: dict, snapshot_at_ms: int) -> dict[str, list[dict]]:
    """Convert a Bybit risk-decision journal; never describes an order or fill."""
    if not isinstance(snapshot, dict):
        raise PaperSyncError("Bybit PAPER journal snapshot must be an object.")
    fingerprint = _fingerprint(snapshot.get("risk_config_fingerprint"))
    snapshot_at = _int(snapshot_at_ms, "snapshot_at_ms")
    version = _int(snapshot.get("version"), "version")
    decisions = snapshot.get("decisions")
    if not isinstance(decisions, list):
        raise PaperSyncError("Bybit PAPER decision list is malformed.")
    decision_rows = []
    seen_ids = set()
    for row in decisions:
        if not isinstance(row, dict):
            raise PaperSyncError("Bybit PAPER decision row must be an object.")
        decision_id = row.get("decision_id")
        if not isinstance(decision_id, str) or not decision_id.strip() or len(decision_id) > 128 or decision_id in seen_ids:
            raise PaperSyncError("Bybit PAPER decision ID is invalid or duplicated.")
        seen_ids.add(decision_id)
        risk_input = _json_object(row.get("risk_input_json"), "risk_input_json")
        risk_result = _json_object(row.get("risk_result_json"), "risk_result_json")
        symbol = risk_input.get("symbol")
        direction = risk_input.get("direction")
        margin_mode = risk_input.get("margin_mode")
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
            raise PaperSyncError("Bybit PAPER symbol is invalid.")
        if direction not in {"LONG", "SHORT"} or margin_mode != "ISOLATED":
            raise PaperSyncError("Bybit PAPER decision must be LONG/SHORT with ISOLATED margin.")
        leverage = _decimal(risk_input.get("leverage"), "leverage", positive=True, max_value=2)
        entry = _decimal(risk_input.get("entry_price"), "entry_price", positive=True)
        stop = _decimal(risk_input.get("stop_price"), "stop_price", positive=True)
        take = _decimal(risk_input.get("take_profit_price"), "take_profit_price", positive=True)
        equity = _decimal(risk_input.get("equity"), "equity", positive=True)
        daily_loss = _decimal(risk_input.get("daily_loss_fraction"), "daily_loss_fraction", nonnegative=True, max_value="0.0075")
        age = _int(risk_input.get("market_data_age_seconds"), "market_data_age_seconds")
        if age > 15:
            raise PaperSyncError("Bybit PAPER decision data age exceeds 15 seconds.")
        open_positions = _int(risk_input.get("open_positions"), "open_positions")
        pending_orders = _int(risk_input.get("pending_entry_orders"), "pending_entry_orders")
        if type(risk_result.get("allowed")) is not bool or risk_result.get("execution_enabled") is not False:
            raise PaperSyncError("Bybit PAPER result must include an explicit allowed flag and execution_enabled=false.")
        if risk_result.get("decision_id") != decision_id or not isinstance(risk_result.get("reason"), str):
            raise PaperSyncError("Bybit PAPER result identity or reason is invalid.")
        if direction == "LONG" and not Decimal(stop) < Decimal(entry) < Decimal(take):
            raise PaperSyncError("Bybit LONG decision prices violate stop < entry < take-profit.")
        if direction == "SHORT" and not Decimal(take) < Decimal(entry) < Decimal(stop):
            raise PaperSyncError("Bybit SHORT decision prices violate take-profit < entry < stop.")
        decision_at = _int(row.get("decision_at_ms"), "decision_at_ms")
        decision_rows.append({
            "event_key": _event_key(["bybit_paper_risk_decisions", fingerprint, decision_id]),
            "risk_config_fingerprint": fingerprint,
            "decision_id": decision_id,
            "symbol": symbol,
            "direction": direction,
            "entry_price": entry,
            "stop_price": stop,
            "take_profit_price": take,
            "leverage": leverage,
            "margin_mode": margin_mode,
            "equity": equity,
            "daily_loss_fraction": daily_loss,
            "market_data_age_seconds": age,
            "open_positions": open_positions,
            "pending_entry_orders": pending_orders,
            "allowed": risk_result["allowed"],
            "reason": risk_result["reason"],
            "risk_budget": None if risk_result.get("risk_budget") is None else _decimal(risk_result["risk_budget"], "risk_budget", nonnegative=True),
            "quantity": None if risk_result.get("quantity") is None else _decimal(risk_result["quantity"], "quantity", nonnegative=True),
            "notional": None if risk_result.get("notional") is None else _decimal(risk_result["notional"], "notional", nonnegative=True),
            "execution_enabled": False,
            "decision_at_ms": decision_at,
            "risk_input_json": risk_input,
            "risk_result_json": risk_result,
        })
    kill_switch = snapshot.get("kill_switch_active")
    kill_reason = snapshot.get("kill_switch_reason")
    if type(kill_switch) is not bool or not isinstance(kill_reason, str) or kill_switch != bool(kill_reason.strip()):
        raise PaperSyncError("Bybit PAPER kill-switch state is inconsistent.")
    state = {
        "event_key": _event_key([
            "bybit_paper_state_snapshots", fingerprint, version, snapshot_at,
        ]),
        "risk_config_fingerprint": fingerprint,
        "snapshot_version": version,
        "snapshot_at_ms": snapshot_at,
        "equity": _decimal(snapshot.get("equity"), "state.equity", positive=True),
        "daily_loss_fraction": _decimal(snapshot.get("daily_loss_fraction"), "state.daily_loss_fraction", nonnegative=True, max_value="0.0075"),
        "open_positions": _int(snapshot.get("open_positions"), "state.open_positions"),
        "pending_entry_orders": _int(snapshot.get("pending_entry_orders"), "state.pending_entry_orders"),
        "kill_switch_active": kill_switch,
        "kill_switch_reason": kill_reason,
        "execution_enabled": False,
        "state_json": {
            "execution_enabled": False,
            "risk_context_observed": bool(snapshot.get("risk_context_observed", False)),
            "journal_version": version,
            "decision_count": len(decision_rows),
            "mode": "PAPER_RISK_DECISIONS_ONLY",
            "scope_note": "Latest caller-supplied risk context only; not live account reconciliation and no order/fill simulation exists.",
        },
    }
    return {
        "bybit_paper_risk_decisions": decision_rows,
        "bybit_paper_state_snapshots": [state],
    }


def _sync_paper_partition(
    records_by_table: dict[str, list[dict]],
    config_fingerprint: str,
    client: SupabaseRestClient,
) -> dict:
    fingerprint = _fingerprint(config_fingerprint)
    output = {}
    for table, records in records_by_table.items():
        if any(record.get(SupabaseRestClient.PAPER_FINGERPRINT_FIELD.get(table, "")) != fingerprint for record in records):
            raise PaperSyncError(f"Paper records do not match the selected config fingerprint for {table}.")
        client.insert_paper_records(table, records)
        verified = client.verify_paper_records(table, records)
        digest = RecordDigest()
        for record in records:
            digest.update(record)
        remote = client.audit_paper_table(table, fingerprint)
        if remote["row_count"] != len(records) or remote["sha256"] != digest.hexdigest():
            raise PaperSyncError(f"Full Supabase PAPER reconciliation failed for {table}.")
        if verified != len(records):
            raise PaperSyncError(f"Batch read-back did not verify every PAPER row for {table}.")
        output[table] = {
            "submitted": len(records),
            "batch_read_back_verified": verified,
            "remote_rows_reconciled": remote["row_count"],
            "sha256": digest.hexdigest(),
        }
    return {
        "total_submitted": sum(row["submitted"] for row in output.values()),
        "total_batch_read_back_verified": sum(row["batch_read_back_verified"] for row in output.values()),
        "total_remote_rows_reconciled": sum(row["remote_rows_reconciled"] for row in output.values()),
        "tables": output,
    }


def sync_solana_paper_snapshot(
    snapshot: dict,
    config_fingerprint: str,
    snapshot_at_ms: int,
    client: SupabaseRestClient,
) -> dict:
    return _sync_paper_partition(
        build_solana_paper_records(snapshot, config_fingerprint, snapshot_at_ms),
        config_fingerprint,
        client,
    )


def sync_bybit_paper_snapshot(
    snapshot: dict,
    snapshot_at_ms: int,
    client: SupabaseRestClient,
) -> dict:
    fingerprint = _fingerprint(snapshot.get("risk_config_fingerprint") if isinstance(snapshot, dict) else None)
    return _sync_paper_partition(
        build_bybit_paper_records(snapshot, snapshot_at_ms),
        fingerprint,
        client,
    )
