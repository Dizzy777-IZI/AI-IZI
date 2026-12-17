from __future__ import annotations

import unittest

from izi_supabase.client import SupabaseRestClient, SupabaseRequestError
from izi_supabase.integrity import RecordDigest
from izi_supabase.paper_sync import (
    PaperSyncError,
    build_bybit_paper_records,
    build_solana_paper_records,
    sync_bybit_paper_snapshot,
    sync_solana_paper_snapshot,
)

CONFIG = "a" * 64
INPUT_MINT = "So11111111111111111111111111111111111111112"
OUTPUT_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def solana_snapshot():
    intent = {
        "intent_id": "sol-paper-1",
        "network": "mainnet-beta",
        "input_mint": INPUT_MINT,
        "output_mint": OUTPUT_MINT,
        "input_amount_raw": 100,
        "source_wallet": "SourceWallet111",
        "source_signature": "SyntheticSourceSignature1",
        "copy_trade": True,
    }
    result = {
        "intent_id": "sol-paper-1",
        "status": "FILLED",
        "accepted": True,
        "reason": "PAPER simulation accepted",
        "input_mint": INPUT_MINT,
        "output_mint": OUTPUT_MINT,
        "input_amount_raw": 100,
        "actual_output_raw": 950,
        "network_fee_lamports": 5000,
        "simulated_at_ms": 1700000000000,
        "duplicate": False,
        "can_sign": False,
        "can_submit": False,
    }
    return {
        "version": 1,
        "initial_token_balances": {INPUT_MINT: 1000},
        "initial_sol_balance_lamports": 100000,
        "kill_switch_active": False,
        "kill_switch_reason": "",
        "events": [{
            "seq": 1,
            "intent_id": "sol-paper-1",
            "intent_json": intent,
            "result_json": result,
            "created_at_ms": 1700000000000,
        }],
        "source_events": [("SourceWallet111", "SyntheticSourceSignature1")],
    }


def bybit_snapshot():
    risk_input = {
        "decision_id": "bybit-decision-1",
        "symbol": "BTCUSDT",
        "direction": "LONG",
        "entry_price": "100",
        "stop_price": "99",
        "take_profit_price": "102",
        "leverage": "2",
        "margin_mode": "ISOLATED",
        "equity": "1000",
        "daily_loss_fraction": "0.001",
        "market_data_age_seconds": 1,
        "open_positions": 0,
        "pending_entry_orders": 0,
    }
    risk_result = {
        "decision_id": "bybit-decision-1",
        "allowed": True,
        "reason": "risk rules passed; decision is PAPER only",
        "risk_budget": "2.5",
        "quantity": "2.5",
        "notional": "250",
        "execution_enabled": False,
    }
    return {
        "risk_config_fingerprint": CONFIG,
        "version": 1,
        "initial_equity": "1000",
        "equity": "1000",
        "daily_loss_fraction": "0.001",
        "open_positions": 0,
        "pending_entry_orders": 0,
        "account_state_observed": True,
        "kill_switch_active": False,
        "kill_switch_reason": "",
        "decisions": [{
            "seq": 1,
            "decision_id": "bybit-decision-1",
            "risk_input_json": risk_input,
            "risk_result_json": risk_result,
            "decision_at_ms": 1700000000000,
        }],
    }


class FakePaperClient:
    def __init__(self):
        self.rows = {}
        self.insert_calls = []
        self.verify_calls = []

    def insert_paper_records(self, table, records):
        self.insert_calls.append((table, len(records)))
        bucket = self.rows.setdefault(table, {})
        for row in records:
            bucket.setdefault(row["event_key"], dict(row))
        return len(records)

    def verify_paper_records(self, table, records):
        self.verify_calls.append((table, len(records)))
        bucket = self.rows.get(table, {})
        for row in records:
            if bucket.get(row["event_key"]) != row:
                raise AssertionError("fake cloud record differs from source")
        return len(records)

    def audit_paper_table(self, table, config_fingerprint):
        bucket = self.rows.get(table, {})
        fp_field = SupabaseRestClient.PAPER_FINGERPRINT_FIELD[table]
        digest = RecordDigest()
        rows = [bucket[key] for key in sorted(bucket) if bucket[key][fp_field] == config_fingerprint]
        for row in rows:
            digest.update(row)
        return {"row_count": len(rows), "sha256": digest.hexdigest()}


class PaperSyncTests(unittest.TestCase):
    def test_solana_paper_snapshot_preserves_events_source_dedupe_and_synthetic_balances(self):
        records = build_solana_paper_records(solana_snapshot(), CONFIG, 1700000001000)
        self.assertEqual(len(records["solana_paper_journal_events"]), 1)
        self.assertEqual(len(records["solana_paper_source_events"]), 1)
        self.assertEqual(len(records["solana_paper_state_snapshots"]), 1)
        event = records["solana_paper_journal_events"][0]
        self.assertFalse(event["result_json"]["can_sign"])
        self.assertFalse(event["result_json"]["can_submit"])
        state = records["solana_paper_state_snapshots"][0]
        self.assertEqual(state["current_token_balances"][INPUT_MINT], 900)
        self.assertEqual(state["current_token_balances"][OUTPUT_MINT], 950)
        self.assertEqual(state["current_sol_balance_lamports"], 95000)

    def test_solana_paper_replay_rejects_tampered_signing_flags_and_negative_balances(self):
        snapshot = solana_snapshot()
        snapshot["events"][0]["result_json"]["can_submit"] = True
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG, 1)
        snapshot = solana_snapshot()
        snapshot["initial_token_balances"][INPUT_MINT] = 10
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG, 1)

    def test_solana_source_dedup_checkpoint_requires_matching_journal_event(self):
        snapshot = solana_snapshot()
        snapshot["source_events"] = [("DifferentWallet111", "DifferentSignature")]
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG, 1)

    def test_bybit_paper_export_is_risk_decisions_not_orders_or_fills(self):
        records = build_bybit_paper_records(bybit_snapshot(), 1700000001000)
        self.assertEqual(len(records["bybit_paper_risk_decisions"]), 1)
        self.assertEqual(len(records["bybit_paper_state_snapshots"]), 1)
        decision = records["bybit_paper_risk_decisions"][0]
        self.assertFalse(decision["execution_enabled"])
        self.assertFalse(decision["risk_result_json"]["execution_enabled"])
        self.assertNotIn("order_id", decision)
        self.assertNotIn("fill_price", decision)
        self.assertEqual(records["bybit_paper_state_snapshots"][0]["state_json"]["mode"], "PAPER_RISK_DECISIONS_ONLY")

    def test_bybit_paper_export_rejects_execution_true_stale_and_cross_margin(self):
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_result_json"]["execution_enabled"] = True
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot, 1)
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_input_json"]["market_data_age_seconds"] = 16
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot, 1)
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_input_json"]["margin_mode"] = "CROSS"
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot, 1)

    def test_bybit_snapshot_labels_unobserved_state_without_claiming_zero_positions(self):
        snapshot = bybit_snapshot()
        snapshot["account_state_observed"] = False
        snapshot["open_positions"] = 0
        records = build_bybit_paper_records(snapshot, 1)
        self.assertFalse(records["bybit_paper_state_snapshots"][0]["state_json"]["account_state_observed"])
        self.assertIn("scope_note", records["bybit_paper_state_snapshots"][0]["state_json"])

    def test_solana_sync_requires_batch_readback_and_full_partition_reconciliation(self):
        client = FakePaperClient()
        result = sync_solana_paper_snapshot(solana_snapshot(), CONFIG, 1700000001000, client)
        self.assertEqual(result["total_submitted"], 3)
        self.assertEqual(result["total_batch_read_back_verified"], 3)
        self.assertEqual(result["total_remote_rows_reconciled"], 3)
        self.assertEqual(len(client.insert_calls), 3)
        self.assertEqual(len(client.verify_calls), 3)

    def test_bybit_sync_requires_batch_readback_and_full_partition_reconciliation(self):
        client = FakePaperClient()
        result = sync_bybit_paper_snapshot(bybit_snapshot(), 1700000001000, client)
        self.assertEqual(result["total_submitted"], 2)
        self.assertEqual(result["total_batch_read_back_verified"], 2)
        self.assertEqual(result["total_remote_rows_reconciled"], 2)

    def test_sync_stops_if_remote_contains_extra_or_changed_rows(self):
        class ExtraRowClient(FakePaperClient):
            def audit_paper_table(self, table, fingerprint):
                result = super().audit_paper_table(table, fingerprint)
                result["row_count"] += 1
                return result

        with self.assertRaises(PaperSyncError):
            sync_bybit_paper_snapshot(bybit_snapshot(), 1, ExtraRowClient())

    def test_fingerprint_and_event_key_are_validated(self):
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(solana_snapshot(), "bad", 1)
        snapshot = solana_snapshot()
        snapshot["events"][0]["seq"] = 0
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG, 1)


class PaperSchemaClientTests(unittest.TestCase):
    def test_paper_client_refuses_missing_execution_false_and_mismatched_ids(self):
        valid = build_bybit_paper_records(bybit_snapshot(), 1)["bybit_paper_risk_decisions"][0]
        self.assertEqual(
            SupabaseRestClient._validate_paper_record("bybit_paper_risk_decisions", valid),
            valid,
        )
        invalid = dict(valid)
        invalid["execution_enabled"] = True
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("bybit_paper_risk_decisions", invalid)
        invalid = dict(valid)
        invalid["risk_result_json"] = {**invalid["risk_result_json"], "execution_enabled": True}
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("bybit_paper_risk_decisions", invalid)

    def test_paper_client_rejects_owner_override_unknown_table_and_bad_balance(self):
        valid = build_solana_paper_records(solana_snapshot(), CONFIG, 1)["solana_paper_state_snapshots"][0]
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("unknown_paper_table", {})
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("solana_paper_state_snapshots", {**valid, "owner_id": "override"})
        invalid = dict(valid)
        invalid["current_token_balances"] = {INPUT_MINT: -1}
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("solana_paper_state_snapshots", invalid)


if __name__ == "__main__":
    unittest.main()
