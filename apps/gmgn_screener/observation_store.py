"""Local SQLite persistence for PROJECT IZI's independent GMGN observations.

No network access, API secrets, wallet signing or trading is performed here.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid

from sqlcipher3 import dbapi2 as sqlcipher
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


class ObservationStoreError(RuntimeError):
    """Safe, user-facing database encryption/opening failure."""


class ObservationStore:
    MIN_PASSPHRASE_LENGTH = 20

    def __init__(self, database_path: str | Path, passphrase: str):
        if not isinstance(passphrase, str) or len(passphrase) < self.MIN_PASSPHRASE_LENGTH:
            raise ValueError("database passphrase must contain at least 20 characters")
        if "\x00" in passphrase:
            raise ValueError("database passphrase contains an unsupported character")
        self.database_path = (
            ":memory:" if str(database_path) == ":memory:"
            else str(Path(database_path).expanduser())
        )
        self._passphrase = passphrase
        if self.database_path != ":memory:":
            database = Path(self.database_path)
            database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._migrate_plaintext_database_if_needed()
        self.initialise()

    @staticmethod
    def _quoted_sql_string(value: str) -> str:
        # SQLCipher PRAGMA key does not accept a normal bound parameter.
        # Escaping SQL single quotes keeps the passphrase a literal value.
        return "'" + value.replace("'", "''") + "'"

    def _connect_path(self, path: str, passphrase: str) -> sqlcipher.Connection:
        db = sqlcipher.connect(path, timeout=10)
        try:
            db.execute(f"PRAGMA key = {self._quoted_sql_string(passphrase)}")
            db.execute("PRAGMA cipher_memory_security = ON")
            version = db.execute("PRAGMA cipher_version").fetchone()
            if not version or not version[0]:
                raise ObservationStoreError("SQLCipher encryption support is unavailable.")
            # Force key verification now; a wrong key must fail before reads/writes.
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.row_factory = sqlcipher.Row
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA foreign_keys=ON")
            return db
        except Exception:
            db.close()
            raise ObservationStoreError(
                "Encrypted database could not be opened. Check the passphrase or database integrity."
            ) from None

    def _connect(self) -> sqlcipher.Connection:
        db = self._connect_path(self.database_path, self._passphrase)
        if self.database_path != ":memory:" and os.name == "posix":
            try:
                # Wallet addresses and activity/P&L history are private local data.
                os.chmod(self.database_path, 0o600)
            except OSError:
                db.close()
                raise
        return db

    @staticmethod
    def _is_plaintext_sqlite(path: Path) -> bool:
        try:
            with path.open("rb") as handle:
                return handle.read(16) == b"SQLite format 3\x00"
        except FileNotFoundError:
            return False

    def _migrate_plaintext_database_if_needed(self) -> None:
        path = Path(self.database_path)
        if not path.exists() or path.stat().st_size == 0 or not self._is_plaintext_sqlite(path):
            return

        # Preserve all existing rows while converting in-place only after the
        # encrypted export passes an integrity check. No plaintext backup is
        # created. The previous DB remains intact if export/verification fails.
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.encrypted.tmp")
        source = None
        try:
            source = sqlcipher.connect(str(path), timeout=10)
            source.execute("PRAGMA busy_timeout=10000")
            checkpoint = source.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if checkpoint and int(checkpoint[0]) != 0:
                raise ObservationStoreError(
                    "Legacy database is busy; stop other IZI processes before encryption migration."
                )
            source_schema = source.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
            ).fetchall()

            source.execute(
                "ATTACH DATABASE ? AS encrypted KEY ?",
                (str(temp_path), self._passphrase),
            )
            source.execute("PRAGMA encrypted.cipher_memory_security = ON")
            source.execute("SELECT sqlcipher_export('encrypted')").fetchone()
            source.execute("DETACH DATABASE encrypted")
            source.close()
            source = None

            encrypted = self._connect_path(str(temp_path), self._passphrase)
            try:
                integrity = encrypted.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise ObservationStoreError("Encrypted database integrity verification failed.")
                encrypted_schema = encrypted.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
                ).fetchall()
                if [tuple(row) for row in source_schema] != [tuple(row) for row in encrypted_schema]:
                    raise ObservationStoreError("Encrypted database schema verification failed.")
            finally:
                encrypted.close()

            # No uncheckpointed plaintext WAL/SHM sidecars may remain beside the
            # replaced database. If removal fails, abort before replacing source.
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(str(path) + suffix)
                if sidecar.exists():
                    sidecar.unlink()

            os.replace(temp_path, path)
            if os.name == "posix":
                os.chmod(path, 0o600)
        except ObservationStoreError:
            raise
        except Exception:
            raise ObservationStoreError(
                "Legacy database encryption migration failed; original database was not intentionally deleted."
            ) from None
        finally:
            if source is not None:
                source.close()
            for candidate in (temp_path, Path(str(temp_path) + "-wal"), Path(str(temp_path) + "-shm"), Path(str(temp_path) + "-journal")):
                try:
                    if candidate.exists():
                        candidate.unlink()
                except OSError:
                    pass

    def initialise(self) -> None:
        db = self._connect()
        try:
            if self.database_path != ":memory:":
                db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS refresh_runs (
              run_id INTEGER PRIMARY KEY AUTOINCREMENT, chain TEXT NOT NULL, category TEXT NOT NULL,
              period TEXT NOT NULL, flow_window TEXT NOT NULL, observed_at INTEGER NOT NULL,
              trade_records_returned INTEGER NOT NULL, wallet_profiles_enriched INTEGER NOT NULL,
              coverage_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_runs_chain_time ON refresh_runs(chain, observed_at DESC);
            CREATE TABLE IF NOT EXISTS trade_observations (
              chain TEXT NOT NULL, category TEXT NOT NULL, observation_key TEXT NOT NULL,
              wallet TEXT NOT NULL, token_address TEXT NOT NULL, symbol TEXT, side TEXT NOT NULL,
              position_action TEXT, amount_usd TEXT, price_usd TEXT, upstream_timestamp INTEGER,
              tx_hash TEXT, first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, category, observation_key)
            );
            CREATE INDEX IF NOT EXISTS idx_trade_wallet_time
              ON trade_observations(chain, wallet, upstream_timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_trade_token_time
              ON trade_observations(chain, category, token_address, upstream_timestamp DESC);
            CREATE TABLE IF NOT EXISTS wallet_observations (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, period TEXT NOT NULL, observed_at INTEGER NOT NULL,
              first_funded_at INTEGER, stats_available INTEGER NOT NULL, quality_score REAL, quality_grade TEXT,
              coverage_pct REAL, realized_profit_usd REAL, unrealized_profit_usd REAL, winrate REAL,
              pnl_ratio REAL, total_cost_usd REAL, buy_count REAL, sell_count REAL,
              observed_feed_trades INTEGER NOT NULL, record_json TEXT NOT NULL,
              PRIMARY KEY(chain, wallet, period, observed_at)
            );
            CREATE INDEX IF NOT EXISTS idx_wallet_history
              ON wallet_observations(chain, wallet, observed_at DESC);
            CREATE TABLE IF NOT EXISTS token_observations (
              run_id INTEGER NOT NULL, chain TEXT NOT NULL, category TEXT NOT NULL, flow_window TEXT NOT NULL,
              token_address TEXT NOT NULL, symbol TEXT, observed_at INTEGER NOT NULL, buy_usd REAL,
              sell_usd REAL, net_flow_usd REAL, buyer_count INTEGER NOT NULL, seller_count INTEGER NOT NULL,
              buy_pressure_pct REAL, buy_count INTEGER NOT NULL, sell_count INTEGER NOT NULL,
              flow_candidate INTEGER NOT NULL, record_json TEXT NOT NULL,
              PRIMARY KEY(run_id, token_address), FOREIGN KEY(run_id) REFERENCES refresh_runs(run_id)
            );
            CREATE INDEX IF NOT EXISTS idx_token_history
              ON token_observations(chain, token_address, observed_at DESC);
            CREATE TABLE IF NOT EXISTS wallet_activity_sync_state (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, pages_read INTEGER NOT NULL,
              next_cursor TEXT, has_more INTEGER NOT NULL, status TEXT NOT NULL,
              last_synced_at INTEGER NOT NULL, first_sync_at INTEGER NOT NULL,
              rows_returned INTEGER NOT NULL, rows_rejected INTEGER NOT NULL,
              PRIMARY KEY(chain, wallet)
            );
            CREATE TABLE IF NOT EXISTS wallet_activity_events (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, event_key TEXT NOT NULL,
              token_address TEXT NOT NULL, symbol TEXT, event_type TEXT NOT NULL,
              token_amount TEXT, cost_usd TEXT, buy_cost_usd TEXT, gas_usd TEXT,
              price_usd TEXT, upstream_timestamp INTEGER NOT NULL, tx_hash TEXT,
              first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, wallet, event_key)
            );
            CREATE INDEX IF NOT EXISTS idx_activity_wallet_time
              ON wallet_activity_events(chain, wallet, upstream_timestamp DESC);
            CREATE TABLE IF NOT EXISTS token_intelligence_snapshots (
              chain TEXT NOT NULL, token_address TEXT NOT NULL, observed_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, token_address, observed_at)
            );
            CREATE INDEX IF NOT EXISTS idx_token_intelligence_history
              ON token_intelligence_snapshots(chain, token_address, observed_at DESC);
            """)
            db.commit()
        finally:
            db.close()

    @staticmethod
    def _json(value) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)

    @staticmethod
    def _event_key(chain: str, category: str, trade: dict) -> str:
        parts = [chain, category, trade.get("tx_hash") or "", trade.get("wallet") or "",
                 trade.get("token_address") or "", trade.get("side") or ""]
        if not trade.get("tx_hash"):
            parts.extend([trade.get("timestamp"), trade.get("amount_usd"),
                          trade.get("price_usd"), trade.get("position_action")])
        return hashlib.sha256(ObservationStore._json(parts).encode("utf-8")).hexdigest()

    def initialise(self) -> None:
        db = self._connect()
        try:
            if self.database_path != ":memory:":
                db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS refresh_runs (
              run_id INTEGER PRIMARY KEY AUTOINCREMENT, chain TEXT NOT NULL, category TEXT NOT NULL,
              period TEXT NOT NULL, flow_window TEXT NOT NULL, observed_at INTEGER NOT NULL,
              trade_records_returned INTEGER NOT NULL, wallet_profiles_enriched INTEGER NOT NULL,
              coverage_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_runs_chain_time ON refresh_runs(chain, observed_at DESC);
            CREATE TABLE IF NOT EXISTS trade_observations (
              chain TEXT NOT NULL, category TEXT NOT NULL, observation_key TEXT NOT NULL,
              wallet TEXT NOT NULL, token_address TEXT NOT NULL, symbol TEXT, side TEXT NOT NULL,
              position_action TEXT, amount_usd TEXT, price_usd TEXT, upstream_timestamp INTEGER,
              tx_hash TEXT, first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, category, observation_key)
            );
            CREATE INDEX IF NOT EXISTS idx_trade_wallet_time
              ON trade_observations(chain, wallet, upstream_timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_trade_token_time
              ON trade_observations(chain, category, token_address, upstream_timestamp DESC);
            CREATE TABLE IF NOT EXISTS wallet_observations (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, period TEXT NOT NULL, observed_at INTEGER NOT NULL,
              first_funded_at INTEGER, stats_available INTEGER NOT NULL, quality_score REAL, quality_grade TEXT,
              coverage_pct REAL, realized_profit_usd REAL, unrealized_profit_usd REAL, winrate REAL,
              pnl_ratio REAL, total_cost_usd REAL, buy_count REAL, sell_count REAL,
              observed_feed_trades INTEGER NOT NULL, record_json TEXT NOT NULL,
              PRIMARY KEY(chain, wallet, period, observed_at)
            );
            CREATE INDEX IF NOT EXISTS idx_wallet_history
              ON wallet_observations(chain, wallet, observed_at DESC);
            CREATE TABLE IF NOT EXISTS token_observations (
              run_id INTEGER NOT NULL, chain TEXT NOT NULL, category TEXT NOT NULL, flow_window TEXT NOT NULL,
              token_address TEXT NOT NULL, symbol TEXT, observed_at INTEGER NOT NULL, buy_usd REAL,
              sell_usd REAL, net_flow_usd REAL, buyer_count INTEGER NOT NULL, seller_count INTEGER NOT NULL,
              buy_pressure_pct REAL, buy_count INTEGER NOT NULL, sell_count INTEGER NOT NULL,
              flow_candidate INTEGER NOT NULL, record_json TEXT NOT NULL,
              PRIMARY KEY(run_id, token_address), FOREIGN KEY(run_id) REFERENCES refresh_runs(run_id)
            );
            CREATE INDEX IF NOT EXISTS idx_token_history
              ON token_observations(chain, token_address, observed_at DESC);
            CREATE TABLE IF NOT EXISTS wallet_activity_sync_state (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, pages_read INTEGER NOT NULL,
              next_cursor TEXT, has_more INTEGER NOT NULL, status TEXT NOT NULL,
              last_synced_at INTEGER NOT NULL, first_sync_at INTEGER NOT NULL,
              rows_returned INTEGER NOT NULL, rows_rejected INTEGER NOT NULL,
              PRIMARY KEY(chain, wallet)
            );
            CREATE TABLE IF NOT EXISTS wallet_activity_events (
              chain TEXT NOT NULL, wallet TEXT NOT NULL, event_key TEXT NOT NULL,
              token_address TEXT NOT NULL, symbol TEXT, event_type TEXT NOT NULL,
              token_amount TEXT, cost_usd TEXT, buy_cost_usd TEXT, gas_usd TEXT,
              price_usd TEXT, upstream_timestamp INTEGER NOT NULL, tx_hash TEXT,
              first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, wallet, event_key)
            );
            CREATE INDEX IF NOT EXISTS idx_activity_wallet_time
              ON wallet_activity_events(chain, wallet, upstream_timestamp DESC);
            CREATE TABLE IF NOT EXISTS token_intelligence_snapshots (
              chain TEXT NOT NULL, token_address TEXT NOT NULL, observed_at INTEGER NOT NULL,
              record_json TEXT NOT NULL, PRIMARY KEY(chain, token_address, observed_at)
            );
            CREATE INDEX IF NOT EXISTS idx_token_intelligence_history
              ON token_intelligence_snapshots(chain, token_address, observed_at DESC);
            """)
            db.commit()
        finally:
            db.close()

    def record_snapshot(self, chain: str, category: str, period: str, flow_window: str,
                        observed_at: int, trades: list[dict], wallets: list[dict],
                        tokens: list[dict]) -> dict:
        db = self._connect()
        try:
            enriched = sum(1 for wallet in wallets if wallet.get("stats_period") != "unavailable")
            cursor = db.execute(
                """INSERT INTO refresh_runs
                (chain, category, period, flow_window, observed_at, trade_records_returned,
                 wallet_profiles_enriched, coverage_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (chain, category, period, flow_window, int(observed_at), len(trades), enriched,
                 self._json({"trade_records_returned": len(trades), "wallet_rows": len(wallets),
                             "wallet_profiles_enriched": enriched})),
            )
            run_id = int(cursor.lastrowid)

            for trade in trades:
                db.execute(
                    """INSERT INTO trade_observations
                    (chain, category, observation_key, wallet, token_address, symbol, side,
                     position_action, amount_usd, price_usd, upstream_timestamp, tx_hash,
                     first_seen_at, last_seen_at, record_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chain, category, observation_key) DO UPDATE SET
                    last_seen_at = MAX(trade_observations.last_seen_at, excluded.last_seen_at)""",
                    (chain, category, self._event_key(chain, category, trade),
                     str(trade.get("wallet") or ""), str(trade.get("token_address") or ""),
                     trade.get("symbol"), str(trade.get("side") or ""), trade.get("position_action"),
                     None if trade.get("amount_usd") is None else str(trade["amount_usd"]),
                     None if trade.get("price_usd") is None else str(trade["price_usd"]),
                     trade.get("timestamp"), trade.get("tx_hash") or "",
                     int(observed_at), int(observed_at), self._json(trade)),
                )

            for wallet in wallets:
                address = str(wallet.get("address") or "")
                if not address:
                    continue
                db.execute(
                    """INSERT OR REPLACE INTO wallet_observations
                    (chain, wallet, period, observed_at, first_funded_at, stats_available,
                     quality_score, quality_grade, coverage_pct, realized_profit_usd,
                     unrealized_profit_usd, winrate, pnl_ratio, total_cost_usd, buy_count,
                     sell_count, observed_feed_trades, record_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (chain, address, period, int(observed_at), wallet.get("wallet_first_funded_at"),
                     int(wallet.get("stats_period") != "unavailable"), wallet.get("quality_score"),
                     wallet.get("quality_grade"), wallet.get("quality_coverage_pct"),
                     wallet.get("realized_profit_usd"), wallet.get("unrealized_profit_usd"),
                     wallet.get("winrate"), wallet.get("pnl_ratio"), wallet.get("total_cost_usd"),
                     wallet.get("buy_count_7d_or_period"), wallet.get("sell_count_7d_or_period"),
                     int(wallet.get("observed_buys") or 0) + int(wallet.get("observed_sells") or 0),
                     self._json(wallet)),
                )

            for token in tokens:
                address = str(token.get("address") or "")
                if not address:
                    continue
                db.execute(
                    """INSERT OR REPLACE INTO token_observations
                    (run_id, chain, category, flow_window, token_address, symbol, observed_at,
                     buy_usd, sell_usd, net_flow_usd, buyer_count, seller_count, buy_pressure_pct,
                     buy_count, sell_count, flow_candidate, record_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (run_id, chain, category, flow_window, address, token.get("symbol"),
                     int(observed_at), token.get("buy_usd"), token.get("sell_usd"),
                     token.get("net_flow_usd"), int(token.get("buyer_count") or 0),
                     int(token.get("seller_count") or 0), token.get("buy_pressure_pct"),
                     int(token.get("buy_count") or 0), int(token.get("sell_count") or 0),
                     int(bool(token.get("flow_accumulation_candidate"))), self._json(token)),
                )
            db.commit()
            return {"ok": True, "run_id": run_id, "trades_seen": len(trades),
                    "wallet_snapshots_saved": len(wallets), "token_snapshots_saved": len(tokens)}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _activity_event_key(chain: str, wallet: str, event: dict) -> str:
        identity = [
            chain, wallet, event.get("tx_hash") or "", event.get("token_address") or "",
            event.get("event_type") or "", event.get("timestamp"),
            str(event.get("token_amount") or ""),
        ]
        return hashlib.sha256(ObservationStore._json(identity).encode("utf-8")).hexdigest()

    def activity_sync_state(self, chain: str, wallet: str) -> dict:
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM wallet_activity_sync_state WHERE chain = ? AND lower(wallet) = lower(?)",
                (chain, wallet),
            ).fetchone()
            if row is None:
                return {
                    "chain": chain, "wallet": wallet, "pages_read": 0, "next_cursor": None,
                    "has_more": True, "status": "NOT_STARTED", "rows_returned": 0, "rows_rejected": 0,
                }
            item = dict(row)
            item["has_more"] = bool(item["has_more"])
            return item
        finally:
            db.close()

    def restart_activity_sample(self, chain: str, wallet: str, started_at: int) -> dict:
        """Reset the cursor for a new bounded scan but keep all stored events."""
        db = self._connect()
        try:
            current = db.execute(
                "SELECT * FROM wallet_activity_sync_state WHERE chain = ? AND lower(wallet) = lower(?)",
                (chain, wallet),
            ).fetchone()
            if current is None:
                db.execute(
                    """INSERT INTO wallet_activity_sync_state
                    (chain, wallet, pages_read, next_cursor, has_more, status, last_synced_at,
                     first_sync_at, rows_returned, rows_rejected)
                    VALUES (?, ?, 0, NULL, 1, 'NOT_STARTED', ?, ?, 0, 0)""",
                    (chain, wallet, int(started_at), int(started_at)),
                )
            else:
                db.execute(
                    """UPDATE wallet_activity_sync_state
                    SET pages_read = 0, next_cursor = NULL, has_more = 1,
                        status = 'NOT_STARTED', last_synced_at = ?, first_sync_at = ?,
                        rows_returned = 0, rows_rejected = 0
                    WHERE chain = ? AND lower(wallet) = lower(?)""",
                    (int(started_at), int(started_at), chain, wallet),
                )
            db.commit()
            return self.activity_sync_state(chain, wallet)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def record_activity_page(self, chain: str, wallet: str, observed_at: int,
                             events: list[dict], next_cursor: str | None,
                             rows_returned: int, rows_rejected: int,
                             used_cursor: str | None) -> dict:
        db = self._connect()
        try:
            current = db.execute(
                "SELECT * FROM wallet_activity_sync_state WHERE chain = ? AND lower(wallet) = lower(?)",
                (chain, wallet),
            ).fetchone()
            if current is None:
                if used_cursor is not None:
                    raise ValueError("first activity page cannot start with an external cursor")
                pages_read = 0
                first_sync_at = int(observed_at)
                total_returned = 0
                total_rejected = 0
            else:
                current_item = dict(current)
                if int(current_item["pages_read"]) >= 3:
                    raise ValueError("three-page activity sample cap reached")
                if current_item["next_cursor"] != used_cursor:
                    raise ValueError("activity cursor changed; reload local sync state")
                pages_read = int(current_item["pages_read"])
                first_sync_at = int(current_item["first_sync_at"])
                total_returned = int(current_item["rows_returned"])
                total_rejected = int(current_item["rows_rejected"])

            for event in events:
                token_address = str(event.get("token_address") or "")
                if not token_address or event.get("timestamp") is None:
                    continue
                event_key = self._activity_event_key(chain, wallet, event)
                db.execute(
                    """INSERT INTO wallet_activity_events
                    (chain, wallet, event_key, token_address, symbol, event_type, token_amount,
                     cost_usd, buy_cost_usd, gas_usd, price_usd, upstream_timestamp, tx_hash,
                     first_seen_at, last_seen_at, record_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chain, wallet, event_key) DO UPDATE SET
                    last_seen_at = MAX(wallet_activity_events.last_seen_at, excluded.last_seen_at)""",
                    (chain, wallet, event_key, token_address, event.get("symbol"),
                     str(event.get("event_type") or "unknown"),
                     None if event.get("token_amount") is None else str(event.get("token_amount")),
                     None if event.get("cost_usd") is None else str(event.get("cost_usd")),
                     None if event.get("buy_cost_usd") is None else str(event.get("buy_cost_usd")),
                     None if event.get("gas_usd") is None else str(event.get("gas_usd")),
                     None if event.get("price_usd") is None else str(event.get("price_usd")),
                     int(event["timestamp"]), event.get("tx_hash") or "",
                     int(observed_at), int(observed_at), self._json(event)),
                )

            pages_read += 1
            total_returned += int(rows_returned)
            total_rejected += int(rows_rejected)
            has_more = bool(next_cursor)
            status = "PAGE_CAP_REACHED" if has_more and pages_read >= 3 else (
                "MORE_PAGES" if has_more else "COMPLETE_FOR_RETURNED_SAMPLE"
            )
            db.execute(
                """INSERT OR REPLACE INTO wallet_activity_sync_state
                (chain, wallet, pages_read, next_cursor, has_more, status, last_synced_at,
                 first_sync_at, rows_returned, rows_rejected)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (chain, wallet, pages_read, next_cursor, int(has_more), status,
                 int(observed_at), first_sync_at, total_returned, total_rejected),
            )
            db.commit()
            return self.activity_sync_state(chain, wallet)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def wallet_activity_history(self, chain: str, wallet: str, limit: int = 300) -> dict:
        db = self._connect()
        try:
            stored_count_row = db.execute(
                "SELECT COUNT(*) AS n FROM wallet_activity_events WHERE chain = ? AND lower(wallet) = lower(?)",
                (chain, wallet),
            ).fetchone()
            stored_count = int(stored_count_row["n"] or 0)
            rows = db.execute(
                """SELECT * FROM wallet_activity_events
                WHERE chain = ? AND lower(wallet) = lower(?)
                ORDER BY upstream_timestamp DESC LIMIT ?""",
                (chain, wallet, max(1, min(int(limit), 300))),
            ).fetchall()
            all_pnl_rows = db.execute(
                """SELECT event_type, cost_usd, buy_cost_usd, gas_usd,
                          upstream_timestamp, token_address
                FROM wallet_activity_events
                WHERE chain = ? AND lower(wallet) = lower(?)
                ORDER BY upstream_timestamp ASC LIMIT 100000""",
                (chain, wallet),
            ).fetchall()
            events = []
            for row in rows:
                item = dict(row)
                item["record"] = json.loads(item.pop("record_json"))
                events.append(item)
            pnl_events = [dict(row) for row in all_pnl_rows]
        finally:
            db.close()
        state = self.activity_sync_state(chain, wallet)
        from gmgn_analysis import daily_realized_pnl
        daily = daily_realized_pnl(pnl_events)
        pnl_truncated = stored_count > len(pnl_events)
        return {
            "chain": chain, "wallet": wallet, "sync": state,
            "events": events, "daily_pnl": daily,
            "pnl_history_coverage": {
                "stored_event_count": stored_count,
                "events_used_for_pnl": len(pnl_events),
                "truncated_at_100k": pnl_truncated,
                "complete_for_stored_events": not pnl_truncated,
                "note": "P&L uses all stored activity events up to a 100,000-row safety cap; stored events may still represent only partial GMGN pages.",
            },
            "coverage": {
                "pages_read_current_sample": state.get("pages_read", 0),
                "max_pages_per_sample": 3,
                "rows_returned_current_sample": state.get("rows_returned", 0),
                "rows_rejected_current_sample": state.get("rows_rejected", 0),
                "has_more_current_sample": state.get("has_more", False),
                "status": state.get("status", "NOT_STARTED"),
                "note": "Daily P&L aggregates all locally stored activity events, but overall coverage remains limited to fetched GMGN pages; it is not complete on-chain P&L.",
            },
        }

    def record_token_intelligence(self, chain: str, address: str, observed_at: int,
                                  dossier: dict) -> dict:
        db = self._connect()
        try:
            db.execute(
                """INSERT OR REPLACE INTO token_intelligence_snapshots
                (chain, token_address, observed_at, record_json) VALUES (?, ?, ?, ?)""",
                (chain, address, int(observed_at), self._json(dossier)),
            )
            db.commit()
            return {"ok": True, "chain": chain, "address": address, "observed_at": int(observed_at)}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def token_intelligence_history(self, chain: str, address: str, limit: int = 10) -> list[dict]:
        db = self._connect()
        try:
            rows = db.execute(
                """SELECT observed_at, record_json FROM token_intelligence_snapshots
                WHERE chain = ? AND lower(token_address) = lower(?)
                ORDER BY observed_at DESC LIMIT ?""",
                (chain, address, max(1, min(int(limit), 50))),
            ).fetchall()
            return [
                {"observed_at": int(row["observed_at"]), "dossier": json.loads(row["record_json"])}
                for row in rows
            ]
        finally:
            db.close()

    def summary(self, chain: str) -> dict:
        db = self._connect()
        try:
            row = db.execute(
                """SELECT COUNT(*) AS n, COUNT(DISTINCT wallet) AS wallets,
                   COUNT(DISTINCT token_address) AS tokens, MIN(first_seen_at) AS first_seen,
                   MAX(last_seen_at) AS last_seen FROM trade_observations WHERE chain = ?""",
                (chain,),
            ).fetchone()
            runs = db.execute("SELECT COUNT(*) AS n FROM refresh_runs WHERE chain = ?", (chain,)).fetchone()
            activity = db.execute("SELECT COUNT(*) AS n FROM wallet_activity_events WHERE chain = ?", (chain,)).fetchone()
            return {"chain": chain, "trade_observations": int(row["n"] or 0),
                    "wallets_observed": int(row["wallets"] or 0), "tokens_observed": int(row["tokens"] or 0),
                    "refresh_runs": int(runs["n"] or 0), "activity_events": int(activity["n"] or 0),
                    "first_observed_at": row["first_seen"], "last_observed_at": row["last_seen"]}
        finally:
            db.close()

    def wallet_history(self, chain: str, wallet: str, limit: int = 30) -> list[dict]:
        db = self._connect()
        try:
            rows = db.execute(
                """SELECT * FROM wallet_observations WHERE chain = ? AND lower(wallet) = lower(?)
                   ORDER BY observed_at DESC LIMIT ?""",
                (chain, wallet, max(1, min(int(limit), 100))),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["stats_available"] = bool(item["stats_available"])
                item["record"] = json.loads(item.pop("record_json"))
                result.append(item)
            return result
        finally:
            db.close()

    def token_history(self, chain: str, address: str, limit: int = 30) -> list[dict]:
        db = self._connect()
        try:
            rows = db.execute(
                """SELECT * FROM token_observations WHERE chain = ? AND lower(token_address) = lower(?)
                   ORDER BY observed_at DESC LIMIT ?""",
                (chain, address, max(1, min(int(limit), 100))),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["flow_candidate"] = bool(item["flow_candidate"])
                item["record"] = json.loads(item.pop("record_json"))
                result.append(item)
            return result
        finally:
            db.close()

    def accumulation_candidates(self, chain: str, category: str, lookback_days: int = 7,
                                now: int | None = None) -> list[dict]:
        from time import time as current_time
        days = max(1, min(int(lookback_days), 30))
        end = int(current_time()) if now is None else int(now)
        start = end - days * 86400
        db = self._connect()
        try:
            rows = db.execute(
                """SELECT token_address, symbol, wallet, side, position_action, amount_usd,
                          upstream_timestamp FROM trade_observations
                   WHERE chain = ? AND category = ? AND upstream_timestamp BETWEEN ? AND ?
                   ORDER BY upstream_timestamp ASC""",
                (chain, category, start, end),
            ).fetchall()
        finally:
            db.close()

        groups = defaultdict(list)
        for row in rows:
            groups[row["token_address"]].append(dict(row))
        candidates = []
        for address, events in groups.items():
            buys = [event for event in events if event["side"] == "buy"]
            sells = [event for event in events if event["side"] == "sell"]
            complete = bool(events) and all(event["amount_usd"] is not None for event in events)
            try:
                buy_usd = sum((Decimal(str(event["amount_usd"])) for event in buys), Decimal(0)) if complete else None
                sell_usd = sum((Decimal(str(event["amount_usd"])) for event in sells), Decimal(0)) if complete else None
            except (InvalidOperation, ValueError):
                complete, buy_usd, sell_usd = False, None, None
            net = buy_usd - sell_usd if complete else None
            gross = buy_usd + sell_usd if complete else None
            pressure = buy_usd / gross * Decimal(100) if gross and gross > 0 else None
            opening = {event["wallet"] for event in buys if event["position_action"] == "OPEN_OR_ADD"}
            if len(opening) >= 3 and complete and net is not None and net > 0 and pressure is not None and pressure >= 70:
                candidates.append({
                    "token_address": address, "symbol": events[0]["symbol"] or "UNKNOWN",
                    "opening_buyer_count": len(opening), "buyer_count": len({event["wallet"] for event in buys}),
                    "seller_count": len({event["wallet"] for event in sells}), "buy_count": len(buys),
                    "sell_count": len(sells), "observed_events": len(events),
                    "buy_usd": float(buy_usd), "sell_usd": float(sell_usd), "net_flow_usd": float(net),
                    "buy_pressure_pct": round(float(pressure), 2),
                    "first_trade_at": min(event["upstream_timestamp"] for event in events),
                    "last_trade_at": max(event["upstream_timestamp"] for event in events),
                    "lookback_days": days, "candidate": True,
                    "method": "IZI persisted-flow heuristic; not a prediction",
                })
        return sorted(candidates, key=lambda item: (item["opening_buyer_count"], item["net_flow_usd"]), reverse=True)
