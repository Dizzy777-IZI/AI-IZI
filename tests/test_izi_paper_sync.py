from __future__ import annotations

import base64
import json
import os
import tempfile
import time
import unittest
import uuid
from urllib.parse import parse_qs, urlsplit

from izi_supabase.client import SupabaseConfig, SupabaseRestClient, SupabaseRequestError, SupabasePolicyError
from izi_bybit_paper.journal import BybitPaperDecisionJournal
from izi_supabase.integrity import RecordDigest
from izi_supabase.paper_sync import (
    PaperSyncError,
    build_bybit_paper_records,
    build_solana_paper_records,
    sync_bybit_paper_journal,
    sync_bybit_paper_snapshot,
    sync_solana_paper_journal,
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
        "risk_context_observed": True,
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


def make_supabase_config():
    user_id = str(uuid.uuid4())
    claims = {
        "sub": user_id,
        "role": "authenticated",
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
    }
    payload = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    token = "header." + payload + ".signature"
    return SupabaseConfig(
        base_url="https://test-project.supabase.co",
        publishable_key="sb_publishable_test_key",
        access_token=token,
        owner_id=user_id,
        timeout_seconds=10,
    )


class FakeHttpResponse:
    def __init__(self, status=201, payload=b""):
        self.status = status
        self.payload = payload

    def getcode(self):
        return self.status

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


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
        records = build_solana_paper_records(solana_snapshot(), CONFIG)
        self.assertEqual(len(records["solana_paper_journal_events"]), 1)
        self.assertEqual(len(records["solana_paper_source_events"]), 1)
        self.assertEqual(len(records["solana_paper_state_snapshots"]), 2)
        event = records["solana_paper_journal_events"][0]
        self.assertFalse(event["result_json"]["can_sign"])
        self.assertFalse(event["result_json"]["can_submit"])
        states = records["solana_paper_state_snapshots"]
        self.assertEqual([state["journal_version"] for state in states], [0, 1])
        baseline, state = states
        self.assertEqual(baseline["current_token_balances"][INPUT_MINT], 1000)
        self.assertEqual(state["current_token_balances"][INPUT_MINT], 900)
        self.assertEqual(state["current_token_balances"][OUTPUT_MINT], 950)
        self.assertEqual(state["current_sol_balance_lamports"], 95000)

    def test_solana_paper_replay_rejects_tampered_signing_flags_and_negative_balances(self):
        snapshot = solana_snapshot()
        snapshot["events"][0]["result_json"]["can_submit"] = True
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG)
        snapshot = solana_snapshot()
        snapshot["initial_token_balances"][INPUT_MINT] = 10
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG)

    def test_solana_reconstructs_every_event_and_kill_switch_state_version(self):
        snapshot = solana_snapshot()
        second_intent = {
            "intent_id": "sol-paper-2",
            "network": "mainnet-beta",
            "input_mint": INPUT_MINT,
            "output_mint": OUTPUT_MINT,
            "input_amount_raw": 1,
        }
        second_result = {
            "intent_id": "sol-paper-2",
            "status": "REJECTED",
            "accepted": False,
            "reason": "PAPER limit rejected",
            "can_sign": False,
            "can_submit": False,
        }
        snapshot["events"].append({
            "seq": 2,
            "intent_id": "sol-paper-2",
            "intent_json": second_intent,
            "result_json": second_result,
            "created_at_ms": 1700000002000,
        })
        snapshot["version"] = 3
        snapshot["kill_switch_active"] = True
        snapshot["kill_switch_reason"] = "manual safety stop"
        records = build_solana_paper_records(snapshot, CONFIG)
        states = records["solana_paper_state_snapshots"]
        self.assertEqual([row["journal_version"] for row in states], [0, 1, 2, 3])
        self.assertEqual([row["event_count"] for row in states], [0, 1, 2, 2])
        self.assertFalse(states[2]["kill_switch_active"])
        self.assertTrue(states[3]["kill_switch_active"])
        self.assertEqual(states[3]["kill_switch_reason"], "manual safety stop")
        self.assertEqual(len({row["event_key"] for row in states}), 4)

    def test_bybit_reconstructs_each_decision_and_kill_switch_state_version(self):
        snapshot = bybit_snapshot()
        second_input = dict(snapshot["decisions"][0]["risk_input_json"])
        second_input["decision_id"] = "bybit-decision-2"
        second_input["equity"] = "950"
        second_result = dict(snapshot["decisions"][0]["risk_result_json"])
        second_result["decision_id"] = "bybit-decision-2"
        snapshot["decisions"].append({
            "seq": 2,
            "decision_id": "bybit-decision-2",
            "risk_input_json": second_input,
            "risk_result_json": second_result,
            "decision_at_ms": 1700000002000,
        })
        snapshot["version"] = 3
        snapshot["kill_switch_active"] = True
        snapshot["kill_switch_reason"] = "manual stop"
        records = build_bybit_paper_records(snapshot)
        states = records["bybit_paper_state_snapshots"]
        self.assertEqual([row["snapshot_version"] for row in states], [0, 1, 2, 3])
        self.assertEqual([row["state_json"]["decision_count"] for row in states], [0, 1, 2, 2])
        self.assertEqual(states[2]["equity"], "950")
        self.assertTrue(states[3]["kill_switch_active"])
        self.assertEqual(states[3]["kill_switch_reason"], "manual stop")
        self.assertEqual(len({row["event_key"] for row in states}), 4)

    def test_paper_adapter_rejects_credential_like_nested_json_fields(self):
        snapshot = solana_snapshot()
        snapshot["events"][0]["intent_json"]["api_key"] = "must-never-be-stored"
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG)

    def test_solana_source_dedup_checkpoint_requires_matching_journal_event(self):
        snapshot = solana_snapshot()
        snapshot["source_events"] = [("DifferentWallet111", "DifferentSignature")]
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG)

    def test_bybit_paper_export_is_risk_decisions_not_orders_or_fills(self):
        records = build_bybit_paper_records(bybit_snapshot())
        self.assertEqual(len(records["bybit_paper_risk_decisions"]), 1)
        self.assertEqual(len(records["bybit_paper_state_snapshots"]), 2)
        decision = records["bybit_paper_risk_decisions"][0]
        self.assertFalse(decision["execution_enabled"])
        self.assertFalse(decision["risk_result_json"]["execution_enabled"])
        self.assertNotIn("order_id", decision)
        self.assertNotIn("fill_price", decision)
        states = records["bybit_paper_state_snapshots"]
        self.assertEqual([state["snapshot_version"] for state in states], [0, 1])
        self.assertEqual(states[0]["state_json"]["risk_context_observed"], False)
        self.assertEqual(states[1]["state_json"]["risk_context_observed"], True)
        self.assertEqual(states[1]["state_json"]["mode"], "PAPER_RISK_DECISIONS_ONLY")

    def test_bybit_paper_export_rejects_execution_true_stale_and_cross_margin(self):
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_result_json"]["execution_enabled"] = True
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot)
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_input_json"]["market_data_age_seconds"] = 16
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot)
        snapshot = bybit_snapshot()
        snapshot["decisions"][0]["risk_input_json"]["margin_mode"] = "CROSS"
        with self.assertRaises(PaperSyncError):
            build_bybit_paper_records(snapshot)

    def test_bybit_snapshot_labels_unobserved_state_without_claiming_zero_positions(self):
        snapshot = bybit_snapshot()
        snapshot["version"] = 0
        snapshot["decisions"] = []
        records = build_bybit_paper_records(snapshot)
        self.assertEqual(len(records["bybit_paper_risk_decisions"]), 0)
        self.assertEqual(len(records["bybit_paper_state_snapshots"]), 1)
        state = records["bybit_paper_state_snapshots"][0]
        self.assertFalse(state["state_json"]["risk_context_observed"])
        self.assertEqual(state["snapshot_version"], 0)
        self.assertIn("not live account reconciliation", state["state_json"]["scope_note"])

    def test_solana_sync_requires_batch_readback_and_full_partition_reconciliation(self):
        client = FakePaperClient()
        result = sync_solana_paper_snapshot(solana_snapshot(), CONFIG, client)
        self.assertEqual(result["total_submitted"], 4)
        self.assertEqual(result["total_batch_read_back_verified"], 4)
        self.assertEqual(result["total_remote_rows_reconciled"], 4)
        self.assertEqual(len(client.insert_calls), 3)
        self.assertEqual(len(client.verify_calls), 3)

    def test_bybit_sync_requires_batch_readback_and_full_partition_reconciliation(self):
        client = FakePaperClient()
        result = sync_bybit_paper_snapshot(bybit_snapshot(), client)
        self.assertEqual(result["total_submitted"], 3)
        self.assertEqual(result["total_batch_read_back_verified"], 3)
        self.assertEqual(result["total_remote_rows_reconciled"], 3)

    def test_solana_journal_snapshot_provider_sync_is_idempotent(self):
        class SnapshotProvider:
            def snapshot(self):
                return solana_snapshot()

        client = FakePaperClient()
        provider = SnapshotProvider()
        first = sync_solana_paper_journal(provider, CONFIG, client)
        second = sync_solana_paper_journal(provider, CONFIG, client)
        self.assertEqual(first, second)
        self.assertEqual(len(client.rows["solana_paper_journal_events"]), 1)
        self.assertEqual(len(client.rows["solana_paper_source_events"]), 1)
        self.assertEqual(len(client.rows["solana_paper_state_snapshots"]), 2)

    def test_bybit_encrypted_journal_restart_and_resync_preserve_complete_history(self):
        snapshot = bybit_snapshot()
        first_row = snapshot["decisions"][0]
        second_input = dict(first_row["risk_input_json"])
        second_input["decision_id"] = "bybit-decision-2"
        second_input["equity"] = "950"
        second_result = dict(first_row["risk_result_json"])
        second_result["decision_id"] = "bybit-decision-2"
        second_row = {
            "seq": 2,
            "decision_id": "bybit-decision-2",
            "risk_input_json": second_input,
            "risk_result_json": second_result,
            "decision_at_ms": first_row["decision_at_ms"] + 1000,
        }
        passphrase = "izi-paper-journal-recovery-test-passphrase"

        with tempfile.TemporaryDirectory() as directory:
            database = os.path.join(directory, "bybit-paper.db")
            journal = BybitPaperDecisionJournal(
                database,
                passphrase,
                risk_config_fingerprint=CONFIG,
                initial_equity=snapshot["initial_equity"],
            )
            journal.record_decision(
                first_row["risk_input_json"],
                first_row["risk_result_json"],
                decision_at_ms=first_row["decision_at_ms"],
            )
            journal.record_decision(
                second_row["risk_input_json"],
                second_row["risk_result_json"],
                decision_at_ms=second_row["decision_at_ms"],
            )
            del journal

            reopened = BybitPaperDecisionJournal(
                database,
                passphrase,
                risk_config_fingerprint=CONFIG,
                initial_equity=snapshot["initial_equity"],
            )
            restored = reopened.snapshot()
            self.assertEqual(restored["version"], 2)
            self.assertEqual(
                [row["decision_id"] for row in restored["decisions"]],
                ["bybit-decision-1", "bybit-decision-2"],
            )

            client = FakePaperClient()
            first_sync = sync_bybit_paper_journal(reopened, client)
            repeated_sync = sync_bybit_paper_journal(reopened, client)
            self.assertEqual(first_sync, repeated_sync)
            self.assertEqual(first_sync["total_submitted"], 5)
            self.assertEqual(
                [row["snapshot_version"] for row in client.rows["bybit_paper_state_snapshots"].values()],
                [0, 1, 2],
            )
            self.assertEqual(len(client.rows["bybit_paper_risk_decisions"]), 2)

    def test_repeated_solana_sync_is_idempotent_for_every_state_version(self):
        client = FakePaperClient()
        first = sync_solana_paper_snapshot(solana_snapshot(), CONFIG, client)
        first_keys = {
            table: set(rows)
            for table, rows in client.rows.items()
        }
        second = sync_solana_paper_snapshot(solana_snapshot(), CONFIG, client)
        self.assertEqual(first, second)
        self.assertEqual(first_keys, {
            table: set(rows)
            for table, rows in client.rows.items()
        })
        self.assertEqual(len(client.rows["solana_paper_state_snapshots"]), 2)

    def test_repeated_bybit_sync_is_idempotent_for_every_state_version(self):
        client = FakePaperClient()
        first = sync_bybit_paper_snapshot(bybit_snapshot(), client)
        first_keys = {
            table: set(rows)
            for table, rows in client.rows.items()
        }
        second = sync_bybit_paper_snapshot(bybit_snapshot(), client)
        self.assertEqual(first, second)
        self.assertEqual(first_keys, {
            table: set(rows)
            for table, rows in client.rows.items()
        })
        self.assertEqual(len(client.rows["bybit_paper_state_snapshots"]), 2)

    def test_sync_stops_if_remote_contains_extra_or_changed_rows(self):
        class ExtraRowClient(FakePaperClient):
            def audit_paper_table(self, table, fingerprint):
                result = super().audit_paper_table(table, fingerprint)
                result["row_count"] += 1
                return result

        with self.assertRaises(PaperSyncError):
            sync_bybit_paper_snapshot(bybit_snapshot(), ExtraRowClient())

    def test_fingerprint_and_event_key_are_validated(self):
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(solana_snapshot(), "bad")
        snapshot = solana_snapshot()
        snapshot["events"][0]["seq"] = 0
        with self.assertRaises(PaperSyncError):
            build_solana_paper_records(snapshot, CONFIG)


class PaperSchemaClientTests(unittest.TestCase):
    def test_paper_client_refuses_missing_execution_false_and_mismatched_ids(self):
        valid = build_bybit_paper_records(bybit_snapshot())["bybit_paper_risk_decisions"][0]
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

    def test_paper_client_rejects_credential_like_json_fields(self):
        valid = build_bybit_paper_records(bybit_snapshot())["bybit_paper_risk_decisions"][0]
        invalid = dict(valid)
        invalid["risk_input_json"] = {**valid["risk_input_json"], "api_key": "not-allowed"}
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("bybit_paper_risk_decisions", invalid)

    def test_paper_client_rejects_owner_override_unknown_table_and_bad_balance(self):
        valid = build_solana_paper_records(solana_snapshot(), CONFIG)["solana_paper_state_snapshots"][0]
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("unknown_paper_table", {})
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("solana_paper_state_snapshots", {**valid, "owner_id": "override"})
        invalid = dict(valid)
        invalid["current_token_balances"] = {INPUT_MINT: -1}
        with self.assertRaises(SupabaseRequestError):
            SupabaseRestClient._validate_paper_record("solana_paper_state_snapshots", invalid)



class PaperSupabaseRestTests(unittest.TestCase):
    def test_authenticated_bybit_paper_insert_readback_and_full_audit(self):
        config = make_supabase_config()
        expected = build_bybit_paper_records(bybit_snapshot())["bybit_paper_risk_decisions"][0]
        remote = {
            "id": 91,
            "owner_id": config.owner_id,
            "received_at": "2026-12-18T00:00:00+00:00",
            **expected,
            "entry_price": 100,
            "stop_price": 99,
            "take_profit_price": 102,
            "leverage": 2,
            "equity": 1000,
            "daily_loss_fraction": 0.001,
            "risk_budget": 2.5,
            "quantity": 2.5,
            "notional": 250,
        }
        captured = []

        def fake_open(request, timeout):
            captured.append(request)
            if request.get_method() == "POST":
                posted = json.loads(request.data.decode("utf-8"))
                self.assertEqual(posted[0]["owner_id"], config.owner_id)
                self.assertFalse(posted[0]["execution_enabled"])
                return FakeHttpResponse(201)
            query = parse_qs(urlsplit(request.full_url).query)
            self.assertEqual(query.get("owner_id"), ["eq." + config.owner_id])
            if "order" in query:
                self.assertEqual(query["order"], ["event_key.asc"])
            return FakeHttpResponse(200, json.dumps([remote]).encode("utf-8"))

        client = SupabaseRestClient(config, opener=fake_open)
        self.assertEqual(client.insert_paper_records("bybit_paper_risk_decisions", [expected]), 1)
        self.assertEqual(client.verify_paper_records("bybit_paper_risk_decisions", [expected]), 1)
        digest = RecordDigest()
        digest.update(expected)
        audit = client.audit_paper_table("bybit_paper_risk_decisions", CONFIG)
        self.assertEqual(audit["row_count"], 1)
        self.assertEqual(audit["sha256"], digest.hexdigest())
        self.assertTrue(all(
            request.get_header("Authorization") == "Bearer " + config.access_token
            for request in captured
        ))

    def test_paper_readback_rejects_wrong_owner_and_wrong_config_partition(self):
        config = make_supabase_config()
        expected = build_solana_paper_records(
            solana_snapshot(), CONFIG
        )["solana_paper_state_snapshots"][0]
        wrong_owner = {
            "owner_id": str(uuid.uuid4()),
            **expected,
        }
        wrong_owner_client = SupabaseRestClient(
            config,
            opener=lambda *_a, **_k: FakeHttpResponse(
                200, json.dumps([wrong_owner]).encode("utf-8")
            ),
        )
        with self.assertRaises(SupabasePolicyError):
            wrong_owner_client.verify_paper_records("solana_paper_state_snapshots", [expected])

        wrong_config = {"owner_id": config.owner_id, **expected, "config_fingerprint": "b" * 64}
        wrong_config_client = SupabaseRestClient(
            config,
            opener=lambda *_a, **_k: FakeHttpResponse(
                200, json.dumps([wrong_config]).encode("utf-8")
            ),
        )
        with self.assertRaises(SupabasePolicyError):
            wrong_config_client.audit_paper_table("solana_paper_state_snapshots", CONFIG)

    def test_paper_insert_rejects_unapproved_tables_before_network(self):
        client = SupabaseRestClient(
            make_supabase_config(),
            opener=lambda *_a, **_k: self.fail("unapproved paper table reached network"),
        )
        with self.assertRaises(SupabaseRequestError):
            client.insert_paper_records("bybit_orders", [])


if __name__ == "__main__":
    unittest.main()
