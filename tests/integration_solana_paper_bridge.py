from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from izi_solana.storage import EncryptedPaperJournal
from izi_supabase.client import SupabaseRestClient
from izi_supabase.integrity import RecordDigest
from izi_supabase.paper_sync import sync_solana_paper_journal


CONFIG = "c" * 64
INPUT_MINT = "So11111111111111111111111111111111111111112"
OUTPUT_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOURCE_WALLET = "SyntheticSource111"
SOURCE_SIGNATURE = "SyntheticSignatureForTestOnly"


class FakePaperClient:
    """Deterministic fake remote: never opens a network connection."""

    def __init__(self):
        self.rows = {}

    def insert_paper_records(self, table, records):
        bucket = self.rows.setdefault(table, {})
        for record in records:
            key = record["event_key"]
            existing = bucket.get(key)
            if existing is not None and existing != record:
                raise AssertionError("an existing PAPER event key changed content")
            bucket[key] = dict(record)
        return len(records)

    def verify_paper_records(self, table, records):
        bucket = self.rows.get(table, {})
        for record in records:
            if bucket.get(record["event_key"]) != record:
                raise AssertionError("PAPER batch read-back differs from the local journal")
        return len(records)

    def audit_paper_table(self, table, config_fingerprint):
        fingerprint_field = SupabaseRestClient.PAPER_FINGERPRINT_FIELD[table]
        selected = [
            self.rows.get(table, {})[key]
            for key in sorted(self.rows.get(table, {}))
            if self.rows[table][key][fingerprint_field] == config_fingerprint
        ]
        digest = RecordDigest()
        for record in selected:
            digest.update(record)
        return {"row_count": len(selected), "sha256": digest.hexdigest()}


class SolanaEncryptedJournalBridgeTests(unittest.TestCase):
    def test_sqlcipher_restart_then_full_history_sync_is_idempotent(self):
        intent = {
            "intent_id": "solana-integration-1",
            "network": "mainnet-beta",
            "input_mint": INPUT_MINT,
            "output_mint": OUTPUT_MINT,
            "input_amount_raw": 100,
            "source_wallet": SOURCE_WALLET,
            "source_signature": SOURCE_SIGNATURE,
            "copy_trade": True,
        }
        result = {
            "intent_id": "solana-integration-1",
            "status": "FILLED",
            "accepted": True,
            "reason": "synthetic PAPER integration fill",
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
        passphrase = "izi-sqlcipher-solana-integration-test-passphrase"

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "solana-paper.db"
            journal = EncryptedPaperJournal(
                database,
                passphrase,
                config_fingerprint=CONFIG,
                initial_token_balances={INPUT_MINT: 1000},
                initial_sol_balance_lamports=100000,
            )
            journal.append_event(
                expected_version=0,
                intent_id=intent["intent_id"],
                intent_json=json.dumps(intent, sort_keys=True, separators=(",", ":")),
                result_json=json.dumps(result, sort_keys=True, separators=(",", ":")),
                created_at_ms=result["simulated_at_ms"],
                source_event=(SOURCE_WALLET, SOURCE_SIGNATURE),
            )
            journal.activate_kill_switch(
                expected_version=1,
                reason="integration test safety stop",
            )
            del journal

            restored = EncryptedPaperJournal(
                database,
                passphrase,
                config_fingerprint=CONFIG,
                initial_token_balances={INPUT_MINT: 1000},
                initial_sol_balance_lamports=100000,
            )
            snapshot = restored.snapshot()
            self.assertEqual(snapshot["version"], 2)
            self.assertTrue(snapshot["kill_switch_active"])
            self.assertEqual(snapshot["kill_switch_reason"], "integration test safety stop")
            self.assertEqual(snapshot["source_events"], [(SOURCE_WALLET, SOURCE_SIGNATURE)])
            self.assertEqual(len(snapshot["events"]), 1)

            remote = FakePaperClient()
            first = sync_solana_paper_journal(restored, CONFIG, remote)
            second = sync_solana_paper_journal(restored, CONFIG, remote)
            self.assertEqual(first, second)
            self.assertEqual(first["total_submitted"], 5)
            self.assertEqual(
                [row["journal_version"] for row in remote.rows["solana_paper_state_snapshots"].values()],
                [0, 1, 2],
            )
            self.assertTrue(
                remote.rows["solana_paper_state_snapshots"][
                    next(
                        key for key, row in remote.rows["solana_paper_state_snapshots"].items()
                        if row["journal_version"] == 2
                    )
                ]["kill_switch_active"]
            )
            self.assertEqual(len(remote.rows["solana_paper_journal_events"]), 1)
            self.assertEqual(len(remote.rows["solana_paper_source_events"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
