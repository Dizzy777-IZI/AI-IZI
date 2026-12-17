"""Encrypted append-only journal for Bybit PAPER risk decisions only.

This is not a trading engine. It stores outputs from an independently validated
risk evaluator; it never creates orders, simulates exchange fills, connects to
authenticated Bybit endpoints, or enables execution.
"""
from __future__ import annotations

from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import re
import threading
from decimal import Decimal, InvalidOperation

from sqlcipher3 import dbapi2 as sqlcipher


class BybitPaperJournalError(RuntimeError):
    """Safe, fail-closed Bybit PAPER journal error."""


class BybitPaperJournalConflictError(BybitPaperJournalError):
    """Raised when a stale writer or conflicting duplicate is detected."""


_SYMBOL = re.compile(r"^[A-Z0-9]{2,20}USDT$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_MIN_PASSPHRASE_LENGTH = 20
_MAX_INTEGER = (1 << 63) - 1


def _canonical(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        raise BybitPaperJournalError("Bybit PAPER decision contains non-JSON or non-finite data.") from None


def _decimal(value, field, *, positive=False, nonnegative=False, max_value=None) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise BybitPaperJournalError(f"Bybit PAPER field {field} is not numeric.") from None
    if (
        not number.is_finite()
        or (positive and number <= 0)
        or (nonnegative and number < 0)
        or (max_value is not None and number > Decimal(str(max_value)))
    ):
        raise BybitPaperJournalError(f"Bybit PAPER field {field} is outside the allowed range.")
    return number


def _integer(value, field, *, maximum=_MAX_INTEGER) -> int:
    if type(value) is not int or value < 0 or value > maximum:
        raise BybitPaperJournalError(f"Bybit PAPER field {field} is invalid.")
    return value


def fingerprint_risk_config(config: dict) -> str:
    """Return a stable SHA-256 fingerprint for immutable PAPER risk limits."""
    if not isinstance(config, dict) or not config:
        raise ValueError("risk config must be a non-empty JSON object")
    material = _canonical(config).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def validate_bybit_risk_decision(risk_input: dict, risk_result: dict) -> tuple[dict, dict]:
    if not isinstance(risk_input, dict) or not isinstance(risk_result, dict):
        raise BybitPaperJournalError("Bybit PAPER input and result must be JSON objects.")
    allowed_input_fields = {
        "decision_id", "symbol", "direction", "entry_price", "stop_price",
        "take_profit_price", "leverage", "margin_mode", "equity",
        "daily_loss_fraction", "market_data_age_seconds", "open_positions",
        "pending_entry_orders",
    }
    allowed_result_fields = {
        "decision_id", "allowed", "reason", "risk_budget", "quantity",
        "notional", "execution_enabled",
    }
    if set(risk_input) != allowed_input_fields:
        raise BybitPaperJournalError("Bybit PAPER risk input contains missing or unapproved fields.")
    if set(risk_result) - allowed_result_fields or not {
        "decision_id", "allowed", "reason", "execution_enabled"
    }.issubset(risk_result):
        raise BybitPaperJournalError("Bybit PAPER risk result contains missing or unapproved fields.")
    input_copy, result_copy = dict(risk_input), dict(risk_result)
    decision_id = input_copy.get("decision_id")
    if not isinstance(decision_id, str) or not decision_id.strip() or len(decision_id) > 128:
        raise BybitPaperJournalError("Bybit PAPER decision_id is invalid.")
    if result_copy.get("decision_id") != decision_id:
        raise BybitPaperJournalError("Bybit PAPER input and result decision IDs differ.")
    symbol = input_copy.get("symbol")
    if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
        raise BybitPaperJournalError("Bybit PAPER symbol is invalid.")
    if input_copy.get("direction") not in {"LONG", "SHORT"}:
        raise BybitPaperJournalError("Bybit PAPER direction must be LONG or SHORT.")
    if input_copy.get("margin_mode") != "ISOLATED":
        raise BybitPaperJournalError("Bybit PAPER journal only accepts ISOLATED margin.")
    leverage = _decimal(input_copy.get("leverage"), "leverage", positive=True, max_value=2)
    entry = _decimal(input_copy.get("entry_price"), "entry_price", positive=True)
    stop = _decimal(input_copy.get("stop_price"), "stop_price", positive=True)
    take_profit = _decimal(input_copy.get("take_profit_price"), "take_profit_price", positive=True)
    if input_copy["direction"] == "LONG" and not stop < entry < take_profit:
        raise BybitPaperJournalError("Bybit LONG prices must satisfy stop < entry < take profit.")
    if input_copy["direction"] == "SHORT" and not take_profit < entry < stop:
        raise BybitPaperJournalError("Bybit SHORT prices must satisfy take profit < entry < stop.")
    _decimal(input_copy.get("equity"), "equity", positive=True)
    _decimal(input_copy.get("daily_loss_fraction"), "daily_loss_fraction", nonnegative=True, max_value="0.0075")
    age = _integer(input_copy.get("market_data_age_seconds"), "market_data_age_seconds", maximum=15)
    _integer(input_copy.get("open_positions"), "open_positions")
    _integer(input_copy.get("pending_entry_orders"), "pending_entry_orders")
    if type(result_copy.get("allowed")) is not bool:
        raise BybitPaperJournalError("Bybit PAPER result must contain a boolean allowed flag.")
    if type(result_copy.get("allowed")) is not bool:
        raise BybitPaperJournalError("Bybit PAPER result must contain a boolean allowed flag.")
    if result_copy.get("execution_enabled") is not False:
        raise BybitPaperJournalError("Bybit PAPER result must explicitly set execution_enabled=false.")
    reason = result_copy.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise BybitPaperJournalError("Bybit PAPER decision reason is required.")
    for field in ("risk_budget", "quantity", "notional"):
        if result_copy.get(field) is not None:
            result_copy[field] = format(_decimal(result_copy[field], field, nonnegative=True).normalize(), "f")
    # Normalize critical numeric values to canonical finite decimal strings.
    input_copy["leverage"] = format(leverage.normalize(), "f")
    input_copy["entry_price"] = format(entry.normalize(), "f")
    input_copy["stop_price"] = format(stop.normalize(), "f")
    input_copy["take_profit_price"] = format(take_profit.normalize(), "f")
    input_copy["equity"] = format(_decimal(input_copy["equity"], "equity", positive=True).normalize(), "f")
    input_copy["daily_loss_fraction"] = format(_decimal(input_copy["daily_loss_fraction"], "daily_loss_fraction", nonnegative=True, max_value="0.0075").normalize(), "f")
    result_copy["execution_enabled"] = False
    return input_copy, result_copy


class BybitPaperDecisionJournal:
    """SQLCipher journal for risk decisions only, with a persistent kill switch."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        database_path: str | Path,
        passphrase: str,
        *,
        risk_config_fingerprint: str,
        initial_equity: str | Decimal,
    ) -> None:
        if not isinstance(passphrase, str) or len(passphrase) < _MIN_PASSPHRASE_LENGTH or "\x00" in passphrase:
            raise ValueError("Bybit PAPER journal passphrase must contain at least 20 characters")
        if not isinstance(risk_config_fingerprint, str) or not _HEX64.fullmatch(risk_config_fingerprint):
            raise ValueError("Bybit PAPER risk configuration fingerprint must be SHA-256 hex")
        equity = _decimal(initial_equity, "initial_equity", positive=True)
        self.database_path = Path(database_path).expanduser()
        if str(database_path) == ":memory:":
            raise ValueError("persistent Bybit PAPER journal requires a filesystem path")
        self.database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._passphrase = passphrase
        self._risk_config_fingerprint = risk_config_fingerprint
        self._initial_equity = format(equity.normalize(), "f")
        self._lock = threading.RLock()
        self._create_private_file()
        if self._is_plaintext():
            raise BybitPaperJournalError("refusing to open a plaintext SQLite Bybit PAPER journal")
        self._initialize()

    def _create_private_file(self):
        if self.database_path.exists():
            return
        try:
            descriptor = os.open(str(self.database_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            return
        os.close(descriptor)

    def _is_plaintext(self) -> bool:
        try:
            with self.database_path.open("rb") as handle:
                return handle.read(16) == b"SQLite format 3\x00"
        except FileNotFoundError:
            return False

    @staticmethod
    def _quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    def _restrict_permissions(self):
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

    def _connect(self):
        db = None
        try:
            db = sqlcipher.connect(str(self.database_path), timeout=10)
            db.execute(f"PRAGMA key = {self._quote(self._passphrase)}")
            db.execute("PRAGMA cipher_memory_security=ON")
            version = db.execute("PRAGMA cipher_version").fetchone()
            if not version or not version[0]:
                raise BybitPaperJournalError("SQLCipher support is unavailable.")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.row_factory = sqlcipher.Row
            db.execute("PRAGMA busy_timeout=10000")
            self._restrict_permissions()
            return db
        except Exception:
            if db is not None:
                with suppress(Exception):
                    db.close()
            raise BybitPaperJournalError("Encrypted Bybit PAPER journal could not be opened; check passphrase or integrity.") from None

    def _initialize(self):
        db = self._connect()
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS bybit_paper_meta (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    schema_version INTEGER NOT NULL CHECK (schema_version > 0),
                    version INTEGER NOT NULL CHECK (version >= 0),
                    risk_config_fingerprint TEXT NOT NULL,
                    initial_equity TEXT NOT NULL,
                    kill_switch_active INTEGER NOT NULL DEFAULT 0 CHECK (kill_switch_active IN (0, 1)),
                    kill_switch_reason TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS bybit_paper_decisions (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    decision_id TEXT NOT NULL UNIQUE,
                    risk_input_json TEXT NOT NULL,
                    risk_result_json TEXT NOT NULL,
                    decision_at_ms INTEGER NOT NULL CHECK (decision_at_ms >= 0)
                );
            """)
            row = db.execute("SELECT * FROM bybit_paper_meta WHERE singleton=1").fetchone()
            if row is None:
                db.execute(
                    """INSERT INTO bybit_paper_meta
                    (singleton, schema_version, version, risk_config_fingerprint, initial_equity,
                     kill_switch_active, kill_switch_reason)
                    VALUES (1, ?, 0, ?, ?, 0, '')""",
                    (self.SCHEMA_VERSION, self._risk_config_fingerprint, self._initial_equity),
                )
            else:
                if int(row["schema_version"]) != self.SCHEMA_VERSION:
                    raise BybitPaperJournalError("Bybit PAPER journal schema version is unsupported.")
                if row["risk_config_fingerprint"] != self._risk_config_fingerprint:
                    raise BybitPaperJournalError("Bybit PAPER risk configuration differs from the original journal.")
                if row["initial_equity"] != self._initial_equity:
                    raise BybitPaperJournalError("Bybit PAPER initial equity differs from the original journal.")
            db.commit()
            self._restrict_permissions()
        except BybitPaperJournalError:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise BybitPaperJournalError("Bybit PAPER journal initialization failed.") from None
        finally:
            db.close()

    def snapshot(self) -> dict:
        with self._lock:
            db = self._connect()
            try:
                integrity = db.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise BybitPaperJournalError("Bybit PAPER journal integrity check failed.")
                meta = db.execute("SELECT * FROM bybit_paper_meta WHERE singleton=1").fetchone()
                if meta is None:
                    raise BybitPaperJournalError("Bybit PAPER journal metadata is missing.")
                decisions = db.execute(
                    "SELECT seq, decision_id, risk_input_json, risk_result_json, decision_at_ms "
                    "FROM bybit_paper_decisions ORDER BY seq"
                ).fetchall()
                decision_rows = [
                    {
                        "seq": int(row["seq"]),
                        "decision_id": str(row["decision_id"]),
                        "risk_input_json": json.loads(row["risk_input_json"]),
                        "risk_result_json": json.loads(row["risk_result_json"]),
                        "decision_at_ms": int(row["decision_at_ms"]),
                    } for row in decisions
                ]
                latest_input = decision_rows[-1]["risk_input_json"] if decision_rows else {}
                return {
                    "risk_config_fingerprint": str(meta["risk_config_fingerprint"]),
                    "version": int(meta["version"]),
                    "initial_equity": str(meta["initial_equity"]),
                    "equity": str(latest_input.get("equity", meta["initial_equity"])),
                    "daily_loss_fraction": str(latest_input.get("daily_loss_fraction", "0")),
                    "open_positions": int(latest_input.get("open_positions", 0)),
                    "pending_entry_orders": int(latest_input.get("pending_entry_orders", 0)),
                    "risk_context_observed": bool(decision_rows),
                    "kill_switch_active": bool(meta["kill_switch_active"]),
                    "kill_switch_reason": str(meta["kill_switch_reason"]),
                    "decisions": decision_rows,
                }
            finally:
                db.close()

    def record_decision(self, risk_input: dict, risk_result: dict, *, decision_at_ms: int) -> dict:
        normalized_input, normalized_result = validate_bybit_risk_decision(risk_input, risk_result)
        if type(decision_at_ms) is not int or decision_at_ms < 0 or decision_at_ms > _MAX_INTEGER:
            raise ValueError("decision_at_ms must be a non-negative integer")
        decision_id = normalized_input["decision_id"]
        input_json, result_json = _canonical(normalized_input), _canonical(normalized_result)
        with self._lock:
            db = self._connect()
            try:
                db.execute("BEGIN IMMEDIATE")
                meta = db.execute("SELECT version, kill_switch_active FROM bybit_paper_meta WHERE singleton=1").fetchone()
                if meta is None:
                    raise BybitPaperJournalError("Bybit PAPER journal metadata is missing.")
                prior = db.execute(
                    "SELECT risk_input_json, risk_result_json, decision_at_ms FROM bybit_paper_decisions WHERE decision_id=?",
                    (decision_id,),
                ).fetchone()
                if prior is not None:
                    if (
                        prior["risk_input_json"] != input_json
                        or prior["risk_result_json"] != result_json
                        or int(prior["decision_at_ms"]) != decision_at_ms
                    ):
                        raise BybitPaperJournalConflictError("Bybit PAPER decision ID was reused with different content.")
                    db.commit()
                    return {"decision_id": decision_id, "duplicate": True, "version": int(meta["version"])}
                if bool(meta["kill_switch_active"]):
                    raise BybitPaperJournalError("Bybit PAPER kill switch is active; new decisions are blocked.")
                cursor = db.execute(
                    """INSERT INTO bybit_paper_decisions
                    (decision_id, risk_input_json, risk_result_json, decision_at_ms)
                    VALUES (?, ?, ?, ?)""",
                    (decision_id, input_json, result_json, decision_at_ms),
                )
                new_version = int(meta["version"]) + 1
                db.execute("UPDATE bybit_paper_meta SET version=? WHERE singleton=1", (new_version,))
                db.commit()
                self._restrict_permissions()
                return {"decision_id": decision_id, "duplicate": False, "seq": int(cursor.lastrowid), "version": new_version}
            except BybitPaperJournalError:
                db.rollback()
                raise
            except Exception:
                db.rollback()
                raise BybitPaperJournalError("Bybit PAPER decision could not be committed.") from None
            finally:
                db.close()

    def activate_kill_switch(self, reason: str):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Bybit PAPER kill-switch reason is required")
        with self._lock:
            db = self._connect()
            try:
                db.execute("BEGIN IMMEDIATE")
                meta = db.execute("SELECT version, kill_switch_active FROM bybit_paper_meta WHERE singleton=1").fetchone()
                if meta is None:
                    raise BybitPaperJournalError("Bybit PAPER journal metadata is missing.")
                if bool(meta["kill_switch_active"]):
                    db.commit()
                    return int(meta["version"])
                version = int(meta["version"]) + 1
                db.execute(
                    "UPDATE bybit_paper_meta SET version=?, kill_switch_active=1, kill_switch_reason=? WHERE singleton=1",
                    (version, reason.strip()),
                )
                db.commit()
                self._restrict_permissions()
                return version
            except BybitPaperJournalError:
                db.rollback()
                raise
            except Exception:
                db.rollback()
                raise BybitPaperJournalError("Bybit PAPER kill switch could not be persisted.") from None
            finally:
                db.close()
