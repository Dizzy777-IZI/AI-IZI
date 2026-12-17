from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from izi_bybit_paper import (
    BybitPaperDecisionJournal,
    BybitPaperJournalConflictError,
    BybitPaperJournalError,
    fingerprint_risk_config,
)


PASSPHRASE = "test-only-bybit-paper-journal-passphrase"
FINGERPRINT = "a" * 64


def decision_input(**overrides):
    values = {
        "decision_id": "decision-btc-long-001",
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
    values.update(overrides)
    return values


def decision_result(**overrides):
    values = {
        "decision_id": "decision-btc-long-001",
        "allowed": True,
        "reason": "risk limits passed; proposal is PAPER only",
        "risk_budget": "2.5",
        "quantity": "2.5",
        "notional": "250",
        "execution_enabled": False,
    }
    values.update(overrides)
    return values


class BybitPaperDecisionJournalTests(unittest.TestCase):
    def create(self, path, *, fingerprint=FINGERPRINT, equity="1000", passphrase=PASSPHRASE):
        return BybitPaperDecisionJournal(
            path,
            passphrase,
            risk_config_fingerprint=fingerprint,
            initial_equity=equity,
        )

    def test_encrypted_journal_persists_decisions_and_state_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bybit-paper.sqlite3"
            journal = self.create(path)
            result = journal.record_decision(
                decision_input(), decision_result(), decision_at_ms=1700000000000
            )
            self.assertFalse(result["duplicate"])
            self.assertEqual(result["version"], 1)
            before = path.read_bytes()
            self.assertNotEqual(before[:16], b"SQLite format 3\x00")
            del journal

            reopened = self.create(path)
            snapshot = reopened.snapshot()
            self.assertEqual(snapshot["version"], 1)
            self.assertEqual(len(snapshot["decisions"]), 1)
            self.assertEqual(snapshot["decisions"][0]["decision_id"], "decision-btc-long-001")
            self.assertEqual(snapshot["equity"], "1000")
            self.assertEqual(snapshot["daily_loss_fraction"], "0.001")
            self.assertTrue(snapshot["risk_context_observed"])
            self.assertFalse(snapshot["kill_switch_active"])
            self.assertFalse(snapshot["decisions"][0]["risk_result_json"]["execution_enabled"])

    def test_duplicate_decision_is_idempotent_but_changed_payload_conflicts(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = self.create(Path(folder) / "bybit-paper.sqlite3")
            first = journal.record_decision(decision_input(), decision_result(), decision_at_ms=1)
            duplicate = journal.record_decision(decision_input(), decision_result(), decision_at_ms=1)
            self.assertFalse(first["duplicate"])
            self.assertTrue(duplicate["duplicate"])
            self.assertEqual(first["version"], duplicate["version"])
            with self.assertRaises(BybitPaperJournalConflictError):
                journal.record_decision(
                    decision_input(equity="900"), decision_result(), decision_at_ms=1
                )
            journal.activate_kill_switch("stop after first decision")
            replay = journal.record_decision(
                decision_input(), decision_result(), decision_at_ms=1
            )
            self.assertTrue(replay["duplicate"])
            with self.assertRaises(BybitPaperJournalConflictError):
                journal.record_decision(
                    decision_input(), decision_result(), decision_at_ms=2
                )

    def test_unknown_risk_fields_and_secret_like_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = self.create(Path(folder) / "bybit-paper.sqlite3")
            with self.assertRaises(BybitPaperJournalError):
                journal.record_decision(
                    decision_input(api_key="must-not-be-stored"),
                    decision_result(),
                    decision_at_ms=1,
                )
            with self.assertRaises(BybitPaperJournalError):
                journal.record_decision(
                    decision_input(),
                    decision_result(extra_provider_payload={"access_token": "never persist"}),
                    decision_at_ms=1,
                )
            self.assertEqual(journal.snapshot()["decisions"], [])

    def test_execution_true_or_missing_risk_gate_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = self.create(Path(folder) / "bybit-paper.sqlite3")
            with self.assertRaises(BybitPaperJournalError):
                journal.record_decision(
                    decision_input(), decision_result(execution_enabled=True), decision_at_ms=1
                )
            with self.assertRaises(BybitPaperJournalError):
                journal.record_decision(
                    decision_input(), decision_result().copy() | {"execution_enabled": None}, decision_at_ms=1
                )
            self.assertEqual(journal.snapshot()["decisions"], [])

    def test_cross_margin_high_leverage_stale_data_and_invalid_price_order_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = self.create(Path(folder) / "bybit-paper.sqlite3")
            invalid = (
                decision_input(margin_mode="CROSS"),
                decision_input(leverage="3"),
                decision_input(market_data_age_seconds=16),
                decision_input(stop_price="101"),
                decision_input(daily_loss_fraction="0.008"),
            )
            for row in invalid:
                with self.subTest(row=row), self.assertRaises(BybitPaperJournalError):
                    journal.record_decision(
                        row, decision_result(decision_id=row["decision_id"]), decision_at_ms=1
                    )
            self.assertEqual(journal.snapshot()["decisions"], [])

    def test_kill_switch_persists_and_blocks_new_decisions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bybit-paper.sqlite3"
            journal = self.create(path)
            version = journal.activate_kill_switch("manual safety stop")
            self.assertEqual(version, 1)
            with self.assertRaises(BybitPaperJournalError):
                journal.record_decision(decision_input(), decision_result(), decision_at_ms=2)
            reopened = self.create(path)
            state = reopened.snapshot()
            self.assertTrue(state["kill_switch_active"])
            self.assertEqual(state["kill_switch_reason"], "manual safety stop")

    def test_wrong_passphrase_config_mismatch_and_plaintext_database_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bybit-paper.sqlite3"
            self.create(path)
            with self.assertRaises(BybitPaperJournalError):
                self.create(path, passphrase="wrong-passphrase-which-is-long-enough")
            with self.assertRaises(BybitPaperJournalError):
                self.create(path, fingerprint="b" * 64)
            plain = Path(folder) / "plain.sqlite3"
            plain.write_bytes(b"SQLite format 3\x00" + b"x" * 100)
            with self.assertRaises(BybitPaperJournalError):
                self.create(plain)

    def test_no_order_fill_or_execution_methods_exist(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = self.create(Path(folder) / "bybit-paper.sqlite3")
            for method in ("place_order", "submit_order", "create_fill", "execute_order", "sign_transaction"):
                self.assertFalse(hasattr(journal, method))
            self.assertFalse(journal.snapshot()["decisions"])

    def test_risk_config_fingerprint_is_stable_and_sensitive_to_changes(self):
        config = {"max_leverage": 2, "margin_mode": "ISOLATED", "daily_loss_cap": "0.0075"}
        fingerprint = fingerprint_risk_config(config)
        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(fingerprint, fingerprint_risk_config(dict(config)))
        self.assertNotEqual(fingerprint, fingerprint_risk_config({**config, "max_leverage": 1}))
        with self.assertRaises(ValueError):
            fingerprint_risk_config({})

    @unittest.skipUnless(os.name == "posix", "POSIX file permission semantics")
    def test_journal_and_existing_wal_sidecars_are_owner_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bybit-paper.sqlite3"
            journal = self.create(path)
            journal.record_decision(
                decision_input(), decision_result(), decision_at_ms=1
            )
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(str(path) + suffix)
                if sidecar.exists():
                    self.assertEqual(stat.S_IMODE(sidecar.stat().st_mode), 0o600)

    def test_passphrase_minimum_enforced_before_file_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "short.sqlite3"
            with self.assertRaises(ValueError):
                self.create(path, passphrase="too-short")
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
