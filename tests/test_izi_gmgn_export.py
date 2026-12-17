from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from sqlcipher3 import dbapi2 as sqlcipher

from izi_supabase.gmgn_export import (
    GMGNExportError,
    GMGNExportSession,
)
from izi_supabase.integrity import RecordDigest


PASSPHRASE = "test-only-gmgn-sqlcipher-passphrase"


def make_encrypted_gmgn_database(path: Path, *, include_rows=True) -> Path:
    db = sqlcipher.connect(str(path))
    db.execute("PRAGMA key = '" + PASSPHRASE + "'")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE refresh_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT, chain TEXT NOT NULL, category TEXT NOT NULL,
            period TEXT NOT NULL, flow_window TEXT NOT NULL, observed_at INTEGER NOT NULL,
            trade_records_returned INTEGER NOT NULL, wallet_profiles_enriched INTEGER NOT NULL,
            coverage_json TEXT NOT NULL
        );
        CREATE TABLE trade_observations (
            chain TEXT NOT NULL, category TEXT NOT NULL, observation_key TEXT NOT NULL,
            wallet TEXT NOT NULL, token_address TEXT NOT NULL, symbol TEXT, side TEXT NOT NULL,
            position_action TEXT, amount_usd TEXT, price_usd TEXT, upstream_timestamp INTEGER,
            tx_hash TEXT, first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
            record_json TEXT NOT NULL, PRIMARY KEY(chain, category, observation_key)
        );
        CREATE TABLE wallet_observations (
            chain TEXT NOT NULL, wallet TEXT NOT NULL, period TEXT NOT NULL, observed_at INTEGER NOT NULL,
            first_funded_at INTEGER, stats_available INTEGER NOT NULL, quality_score REAL, quality_grade TEXT,
            coverage_pct REAL, realized_profit_usd REAL, unrealized_profit_usd REAL, winrate REAL,
            pnl_ratio REAL, total_cost_usd REAL, buy_count REAL, sell_count REAL,
            observed_feed_trades INTEGER NOT NULL, record_json TEXT NOT NULL,
            PRIMARY KEY(chain, wallet, period, observed_at)
        );
        CREATE TABLE token_observations (
            run_id INTEGER NOT NULL, chain TEXT NOT NULL, category TEXT NOT NULL, flow_window TEXT NOT NULL,
            token_address TEXT NOT NULL, symbol TEXT, observed_at INTEGER NOT NULL, buy_usd REAL,
            sell_usd REAL, net_flow_usd REAL, buyer_count INTEGER NOT NULL, seller_count INTEGER NOT NULL,
            buy_pressure_pct REAL, buy_count INTEGER NOT NULL, sell_count INTEGER NOT NULL,
            flow_candidate INTEGER NOT NULL, record_json TEXT NOT NULL,
            PRIMARY KEY(run_id, token_address), FOREIGN KEY(run_id) REFERENCES refresh_runs(run_id)
        );
        CREATE TABLE wallet_activity_sync_state (
            chain TEXT NOT NULL, wallet TEXT NOT NULL, pages_read INTEGER NOT NULL,
            next_cursor TEXT, has_more INTEGER NOT NULL, status TEXT NOT NULL,
            last_synced_at INTEGER NOT NULL, first_sync_at INTEGER NOT NULL,
            rows_returned INTEGER NOT NULL, rows_rejected INTEGER NOT NULL,
            PRIMARY KEY(chain, wallet)
        );
        CREATE TABLE wallet_activity_events (
            chain TEXT NOT NULL, wallet TEXT NOT NULL, event_key TEXT NOT NULL,
            token_address TEXT NOT NULL, symbol TEXT, event_type TEXT NOT NULL,
            token_amount TEXT, cost_usd TEXT, buy_cost_usd TEXT, gas_usd TEXT,
            price_usd TEXT, upstream_timestamp INTEGER NOT NULL, tx_hash TEXT,
            first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
            record_json TEXT NOT NULL, PRIMARY KEY(chain, wallet, event_key)
        );
        CREATE TABLE token_intelligence_snapshots (
            chain TEXT NOT NULL, token_address TEXT NOT NULL, observed_at INTEGER NOT NULL,
            record_json TEXT NOT NULL, PRIMARY KEY(chain, token_address, observed_at)
        );
    """)
    if include_rows:
        db.execute(
            """INSERT INTO refresh_runs
            (run_id, chain, category, period, flow_window, observed_at,
             trade_records_returned, wallet_profiles_enriched, coverage_json)
            VALUES (1, 'sol', 'smartdegen', '7d', '1h', 1700000000, 1, 1, ?)""",
            (json.dumps({"trade_records_returned": 1, "wallet_rows": 1}),),
        )
        db.execute(
            """INSERT INTO trade_observations
            (chain, category, observation_key, wallet, token_address, symbol, side,
             position_action, amount_usd, price_usd, upstream_timestamp, tx_hash,
             first_seen_at, last_seen_at, record_json)
            VALUES ('sol', 'smartdegen', ?, 'Wallet111', 'Token111', 'SOL', 'buy',
                    'OPEN_OR_ADD', '10.5', '100.25', 1699999990, '',
                    1700000000, 1700000001, ?)""",
            ("a" * 64, json.dumps({"wallet": "Wallet111", "side": "buy", "amount_usd": "10.5"})),
        )
        db.execute(
            """INSERT INTO wallet_observations
            (chain, wallet, period, observed_at, first_funded_at, stats_available,
             quality_score, quality_grade, coverage_pct, realized_profit_usd,
             unrealized_profit_usd, winrate, pnl_ratio, total_cost_usd, buy_count,
             sell_count, observed_feed_trades, record_json)
            VALUES ('sol', 'Wallet111', '7d', 1700000000, NULL, 1,
                    88.5, 'A', 95.0, 4.25, -1.0, 0.75, 1.5, 100.0, 3.0,
                    2.0, 5, ?)""",
            (json.dumps({"address": "Wallet111", "quality_score": 88.5}),),
        )
        db.execute(
            """INSERT INTO token_observations
            (run_id, chain, category, flow_window, token_address, symbol, observed_at,
             buy_usd, sell_usd, net_flow_usd, buyer_count, seller_count, buy_pressure_pct,
             buy_count, sell_count, flow_candidate, record_json)
            VALUES (1, 'sol', 'smartdegen', '1h', 'Token111', 'SOL', 1700000000,
                    25.0, 5.0, 20.0, 4, 1, 83.33, 4, 1, 1, ?)""",
            (json.dumps({"address": "Token111", "flow_accumulation_candidate": True}),),
        )
        db.execute(
            """INSERT INTO wallet_activity_events
            (chain, wallet, event_key, token_address, symbol, event_type, token_amount,
             cost_usd, buy_cost_usd, gas_usd, price_usd, upstream_timestamp, tx_hash,
             first_seen_at, last_seen_at, record_json)
            VALUES ('sol', 'Wallet111', ?, 'Token111', 'SOL', 'buy', '1.5',
                    '20', '20', '0.01', '100', 1699999900, '',
                    1700000000, 1700000001, ?)""",
            ("c" * 64, json.dumps({"event_type": "buy", "cost_usd": "20"})),
        )
        db.execute(
            """INSERT INTO wallet_activity_sync_state
            (chain, wallet, pages_read, next_cursor, has_more, status,
             last_synced_at, first_sync_at, rows_returned, rows_rejected)
            VALUES ('sol', 'Wallet111', 2, 'cursor-2', 1, 'MORE_PAGES',
                    1700000100, 1700000000, 100, 0)"""
        )
        db.execute(
            """INSERT INTO token_intelligence_snapshots
            (chain, token_address, observed_at, record_json)
            VALUES ('sol', 'Token111', 1700000000, ?)""",
            (json.dumps({"address": "Token111", "risk": {"score": 12}}),),
        )
    db.commit()
    db.close()
    return path


class FakeExportClient:
    def __init__(self):
        self.rows = {}
        self.insert_calls = []

    def insert_gmgn_records(self, table, records):
        self.insert_calls.append((table, len(records)))
        stored = self.rows.setdefault(table, {})
        for row in records:
            stored.setdefault(row["event_key"], dict(row))
        return len(records)

    def verify_gmgn_records(self, table, records):
        stored = self.rows.get(table, {})
        for row in records:
            remote = stored.get(row["event_key"])
            if remote != row:
                raise AssertionError("fake remote data differs from source row")
        return len(records)

    def audit_gmgn_table(self, table):
        stored = self.rows.get(table, {})
        digest = RecordDigest()
        for key in sorted(stored):
            digest.update(stored[key])
        return {"row_count": len(stored), "sha256": digest.hexdigest()}


class GMGNExportTests(unittest.TestCase):
    def test_preflight_counts_and_hashes_all_seven_tables_without_mutating_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3")
            before = path.read_bytes()
            with GMGNExportSession(path, PASSPHRASE, batch_size=2) as exporter:
                manifest = exporter.preflight()
                self.assertEqual(manifest.total_rows, 7)
                self.assertEqual(len(manifest.tables), 7)
                self.assertTrue(all(item.row_count == 1 for item in manifest.tables))
                self.assertTrue(all(len(item.sha256) == 64 for item in manifest.tables))
                self.assertEqual(
                    [item.table for item in manifest.tables],
                    [
                        "gmgn_refresh_runs",
                        "gmgn_trade_observations",
                        "gmgn_wallet_stat_snapshots",
                        "gmgn_token_flow_snapshots",
                        "gmgn_activity_events",
                        "gmgn_activity_sync_state",
                        "gmgn_token_intelligence_snapshots",
                    ],
                )
                with self.assertRaises(sqlcipher.OperationalError):
                    exporter._connection.execute("INSERT INTO refresh_runs VALUES (99, 'sol', 'kol', '7d', '1h', 1, 0, 0, '{}')")
            self.assertEqual(path.read_bytes(), before)

    def test_upload_is_ordered_append_only_and_readback_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            path = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3")
            client = FakeExportClient()
            with GMGNExportSession(path, PASSPHRASE, batch_size=1) as exporter:
                exporter.preflight()
                first = exporter.upload(client)
                second = exporter.upload(client)
            self.assertEqual(first["total_submitted"], 7)
            self.assertEqual(first["total_read_back_verified"], 7)
            self.assertEqual(second["total_submitted"], 7)
            self.assertEqual(second["total_read_back_verified"], 7)
            self.assertEqual(len(client.rows), 7)
            self.assertEqual(
                [table for table, _count in client.insert_calls[:7]],
                [
                    "gmgn_refresh_runs",
                    "gmgn_trade_observations",
                    "gmgn_wallet_stat_snapshots",
                    "gmgn_token_flow_snapshots",
                    "gmgn_activity_events",
                    "gmgn_activity_sync_state",
                    "gmgn_token_intelligence_snapshots",
                ],
            )

    def test_upload_requires_preflight_first(self):
        with tempfile.TemporaryDirectory() as folder:
            path = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3")
            with GMGNExportSession(path, PASSPHRASE) as exporter:
                with self.assertRaises(GMGNExportError):
                    exporter.upload(FakeExportClient())

    def test_upload_fails_when_cloud_has_unexpected_extra_gmgn_rows(self):
        class ExtraRowClient(FakeExportClient):
            def audit_gmgn_table(self, table):
                if table == "gmgn_refresh_runs":
                    self.rows[table]["f" * 64] = {
                        "event_key": "f" * 64,
                        "source_run_id": 999,
                        "chain": "sol",
                        "category": "smartdegen",
                        "period": "7d",
                        "flow_window": "1h",
                        "observed_at_epoch_s": 1700000000,
                        "trade_records_returned": 0,
                        "wallet_profiles_enriched": 0,
                        "coverage_json": {},
                    }
                return super().audit_gmgn_table(table)

        with tempfile.TemporaryDirectory() as folder:
            path = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3")
            with GMGNExportSession(path, PASSPHRASE) as exporter:
                exporter.preflight()
                with self.assertRaises(GMGNExportError):
                    exporter.upload(ExtraRowClient())

    def test_wrong_passphrase_plaintext_and_missing_schema_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            encrypted = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3")
            with self.assertRaises(GMGNExportError):
                with GMGNExportSession(encrypted, "wrong-test-passphrase-which-is-long"):
                    pass

            plaintext = Path(folder) / "plain.sqlite3"
            sqlite3.connect(plaintext).close()
            with self.assertRaises(GMGNExportError):
                with GMGNExportSession(plaintext, PASSPHRASE):
                    pass

            incomplete = make_encrypted_gmgn_database(
                Path(folder) / "incomplete.sqlite3", include_rows=False
            )
            connection = sqlcipher.connect(str(incomplete))
            connection.execute("PRAGMA key = '" + PASSPHRASE + "'")
            connection.execute("DROP TABLE token_intelligence_snapshots")
            connection.commit()
            connection.close()
            with self.assertRaises(GMGNExportError):
                with GMGNExportSession(incomplete, PASSPHRASE):
                    pass

    def test_preflight_rejects_broken_local_refresh_run_foreign_key(self):
        with tempfile.TemporaryDirectory() as folder:
            path = make_encrypted_gmgn_database(Path(folder) / "gmgn.sqlite3", include_rows=False)
            connection = sqlcipher.connect(str(path))
            connection.execute("PRAGMA key = '" + PASSPHRASE + "'")
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute(
                """INSERT INTO token_observations
                (run_id, chain, category, flow_window, token_address, symbol, observed_at,
                 buy_usd, sell_usd, net_flow_usd, buyer_count, seller_count, buy_pressure_pct,
                 buy_count, sell_count, flow_candidate, record_json)
                VALUES (999, 'sol', 'smartdegen', '1h', 'Token999', NULL, 1700000000,
                        0, 0, 0, 0, 0, 0, 0, 0, 0, '{}')"""
            )
            connection.commit()
            connection.close()
            with self.assertRaises(GMGNExportError):
                with GMGNExportSession(path, PASSPHRASE):
                    pass
            # An __enter__ failure must release the SQLCipher file handle on Windows.
            path.unlink()

    def test_append_only_activity_state_keys_change_with_checkpoint(self):
        from izi_supabase.gmgn_export import _map_row

        base = {
            "chain": "sol", "wallet": "Wallet111", "pages_read": 1,
            "next_cursor": "cursor-1", "has_more": 1, "status": "MORE_PAGES",
            "last_synced_at": 1700000001, "first_sync_at": 1700000000,
            "rows_returned": 50, "rows_rejected": 0,
        }
        first = _map_row("wallet_activity_sync_state", base)
        second = _map_row("wallet_activity_sync_state", {**base, "pages_read": 2, "next_cursor": "cursor-2"})
        self.assertNotEqual(first["event_key"], second["event_key"])


if __name__ == "__main__":
    unittest.main()
