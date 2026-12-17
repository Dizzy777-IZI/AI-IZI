"""Encrypted, append-only persistence for the Solana paper simulator.

The SQLCipher key is supplied by the local caller and is never stored by this
module. This store is for paper simulation only; it is not a signing service.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sqlcipher3 import dbapi2 as sqlcipher


class PaperJournalError(RuntimeError):
    """Safe error raised for encrypted paper-journal operations."""


class PaperJournalConflictError(PaperJournalError):
    """Raised when another process has advanced the journal state."""


class EncryptedPaperJournal:
    MIN_PASSPHRASE_LENGTH = 20
    SCHEMA_VERSION = 1

    def __init__(
        self,
        database_path: str | Path,
        passphrase: str,
        *,
        config_fingerprint: str,
        initial_token_balances: dict[str, int],
        initial_sol_balance_lamports: int,
    ) -> None:
        if not isinstance(passphrase, str) or len(passphrase) < self.MIN_PASSPHRASE_LENGTH:
            raise ValueError("paper journal passphrase must contain at least 20 characters")
        if "\x00" in passphrase:
            raise ValueError("paper journal passphrase contains an unsupported character")
        if not isinstance(config_fingerprint, str) or len(config_fingerprint) != 64:
            raise ValueError("paper journal configuration fingerprint is invalid")
        if type(initial_sol_balance_lamports) is not int or initial_sol_balance_lamports < 0:
            raise ValueError("initial SOL balance must be a non-negative integer")
        if any(
            not isinstance(mint, str) or type(amount) is not int or amount < 0
            for mint, amount in initial_token_balances.items()
        ):
            raise ValueError("initial token balances are invalid")

        self.database_path = Path(database_path).expanduser()
        if str(database_path) == ":memory:":
            raise ValueError("persistent paper journal requires a filesystem path")
        self.database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._passphrase = passphrase
        self._config_fingerprint = config_fingerprint
        self._initial_balances_json = json.dumps(
            initial_token_balances, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        self._initial_sol_balance_lamports = initial_sol_balance_lamports

        self._create_private_empty_file()
        if self._is_plaintext_sqlite():
            raise PaperJournalError("refusing to open an unencrypted plaintext SQLite file")
        self._initialise()

    def _create_private_empty_file(self) -> None:
        if self.database_path.exists():
            return
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            descriptor = os.open(str(self.database_path), flags, 0o600)
        except FileExistsError:
            return
        os.close(descriptor)

    def _is_plaintext_sqlite(self) -> bool:
        try:
            with self.database_path.open("rb") as handle:
                return handle.read(16) == b"SQLite format 3\x00"
        except FileNotFoundError:
            return False

    @staticmethod
    def _quote_sql(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    def _connect(self) -> sqlcipher.Connection:
        db = None
        try:
            db = sqlcipher.connect(str(self.database_path), timeout=10)
            db.execute(f"PRAGMA key = {self._quote_sql(self._passphrase)}")
            db.execute("PRAGMA cipher_memory_security = ON")
            version = db.execute("PRAGMA cipher_version").fetchone()
            if not version or not version[0]:
                raise PaperJournalError("SQLCipher support is unavailable")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.row_factory = sqlcipher.Row
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA foreign_keys=ON")
            self._restrict_permissions()
            return db
        except Exception:
            if db is not None:
                db.close()
            raise PaperJournalError(
                "encrypted paper journal could not be opened; verify the passphrase or database integrity"
            ) from None

    def _restrict_permissions(self) -> None:
        if os.name != "posix":
            return
        for path in (
            self.database_path,
            Path(str(self.database_path) + "-wal"),
            Path(str(self.database_path) + "-shm"),
            Path(str(self.database_path) + "-journal"),
        ):
            if path.exists():
                os.chmod(path, 0o600)

    def _initialise(self) -> None:
        db = self._connect()
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS paper_meta (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    schema_version INTEGER NOT NULL,
                    version INTEGER NOT NULL,
                    config_fingerprint TEXT NOT NULL,
                    initial_token_balances_json TEXT NOT NULL,
                    initial_sol_balance_lamports INTEGER NOT NULL,
                    kill_switch_active INTEGER NOT NULL DEFAULT 0,
                    kill_switch_reason TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS paper_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    intent_id TEXT NOT NULL UNIQUE,
                    intent_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at_ms INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_source_events (
                    source_wallet TEXT NOT NULL,
                    source_signature TEXT NOT NULL,
                    first_intent_id TEXT NOT NULL,
                    PRIMARY KEY (source_wallet, source_signature)
                );
                """
            )
            row = db.execute("SELECT * FROM paper_meta WHERE singleton = 1").fetchone()
            if row is None:
                db.execute(
                    """INSERT INTO paper_meta
                    (singleton, schema_version, version, config_fingerprint,
                     initial_token_balances_json, initial_sol_balance_lamports,
                     kill_switch_active, kill_switch_reason)
                    VALUES (1, ?, 0, ?, ?, ?, 0, '')""",
                    (
                        self.SCHEMA_VERSION,
                        self._config_fingerprint,
                        self._initial_balances_json,
                        self._initial_sol_balance_lamports,
                    ),
                )
            else:
                if int(row["schema_version"]) != self.SCHEMA_VERSION:
                    raise PaperJournalError("paper journal schema version is unsupported")
                if row["config_fingerprint"] != self._config_fingerprint:
                    raise PaperJournalError(
                        "paper journal configuration differs from the original simulator configuration"
                    )
                if row["initial_token_balances_json"] != self._initial_balances_json:
                    raise PaperJournalError("paper journal initial token balances do not match")
                if int(row["initial_sol_balance_lamports"]) != self._initial_sol_balance_lamports:
                    raise PaperJournalError("paper journal initial SOL balance does not match")
            db.commit()
            self._restrict_permissions()
        except PaperJournalError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise PaperJournalError("paper journal schema initialization failed") from None
        finally:
            db.close()

    def snapshot(self) -> dict[str, Any]:
        db = self._connect()
        try:
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise PaperJournalError("paper journal integrity check failed")
            meta = db.execute("SELECT * FROM paper_meta WHERE singleton = 1").fetchone()
            if meta is None:
                raise PaperJournalError("paper journal metadata is missing")
            events = db.execute(
                "SELECT seq, intent_id, intent_json, result_json, created_at_ms "
                "FROM paper_events ORDER BY seq ASC"
            ).fetchall()
            source_events = db.execute(
                "SELECT source_wallet, source_signature FROM paper_source_events"
            ).fetchall()
            result = {
                "version": int(meta["version"]),
                "initial_token_balances": json.loads(meta["initial_token_balances_json"]),
                "initial_sol_balance_lamports": int(meta["initial_sol_balance_lamports"]),
                "kill_switch_active": bool(meta["kill_switch_active"]),
                "kill_switch_reason": str(meta["kill_switch_reason"]),
                "events": [dict(row) for row in events],
                "source_events": [
                    (str(row["source_wallet"]), str(row["source_signature"]))
                    for row in source_events
                ],
            }
            self._restrict_permissions()
            return result
        finally:
            db.close()

    def append_event(
        self,
        *,
        expected_version: int,
        intent_id: str,
        intent_json: str,
        result_json: str,
        created_at_ms: int,
        source_event: tuple[str, str] | None = None,
    ) -> int:
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            meta = db.execute(
                "SELECT version FROM paper_meta WHERE singleton = 1"
            ).fetchone()
            if meta is None or int(meta["version"]) != expected_version:
                raise PaperJournalConflictError(
                    "paper journal changed in another process; stop and reopen the simulator"
                )
            if db.execute(
                "SELECT 1 FROM paper_events WHERE intent_id = ?", (intent_id,)
            ).fetchone():
                raise PaperJournalConflictError("paper intent ID already exists in the encrypted journal")
            if source_event is not None:
                if db.execute(
                    "SELECT 1 FROM paper_source_events WHERE source_wallet = ? AND source_signature = ?",
                    source_event,
                ).fetchone():
                    raise PaperJournalConflictError("copy-trade source event already exists in the encrypted journal")
                db.execute(
                    """INSERT INTO paper_source_events
                    (source_wallet, source_signature, first_intent_id) VALUES (?, ?, ?)""",
                    (source_event[0], source_event[1], intent_id),
                )
            db.execute(
                """INSERT INTO paper_events
                (intent_id, intent_json, result_json, created_at_ms)
                VALUES (?, ?, ?, ?)""",
                (intent_id, intent_json, result_json, created_at_ms),
            )
            new_version = expected_version + 1
            db.execute(
                "UPDATE paper_meta SET version = ? WHERE singleton = 1",
                (new_version,),
            )
            db.commit()
            self._restrict_permissions()
            return new_version
        except PaperJournalError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise PaperJournalError("paper event could not be committed to encrypted storage") from None
        finally:
            db.close()

    def activate_kill_switch(self, *, expected_version: int, reason: str) -> int:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("kill switch reason is required")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            meta = db.execute(
                "SELECT version, kill_switch_active FROM paper_meta WHERE singleton = 1"
            ).fetchone()
            if meta is None or int(meta["version"]) != expected_version:
                raise PaperJournalConflictError(
                    "paper journal changed in another process; stop and reopen the simulator"
                )
            if bool(meta["kill_switch_active"]):
                db.commit()
                return expected_version
            new_version = expected_version + 1
            db.execute(
                """UPDATE paper_meta SET version = ?, kill_switch_active = 1,
                   kill_switch_reason = ? WHERE singleton = 1""",
                (new_version, reason.strip()),
            )
            db.commit()
            self._restrict_permissions()
            return new_version
        except PaperJournalError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise PaperJournalError("paper kill switch could not be persisted") from None
        finally:
            db.close()
