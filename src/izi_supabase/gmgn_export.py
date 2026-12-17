"""Read-only, integrity-checked export of the local GMGN SQLCipher archive.

The source database is opened with query_only and mode=ro. Preflight computes
per-table row counts and canonical SHA-256 digests before any remote write.
Upload is append-only, bounded, idempotent and read-back verified per batch.
"""
from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterator

from sqlcipher3 import dbapi2 as sqlcipher

from .client import SupabaseRestClient
from .integrity import RecordDigest


class GMGNExportError(RuntimeError):
    """Safe error raised when the encrypted source cannot be exported."""


_TABLES = (
    "gmgn_refresh_runs",
    "gmgn_trade_observations",
    "gmgn_wallet_stat_snapshots",
    "gmgn_token_flow_snapshots",
    "gmgn_activity_events",
    "gmgn_activity_sync_state",
    "gmgn_token_intelligence_snapshots",
)
_SOURCE_COLUMNS = {
    "refresh_runs": (
        "run_id", "chain", "category", "period", "flow_window", "observed_at",
        "trade_records_returned", "wallet_profiles_enriched", "coverage_json",
    ),
    "trade_observations": (
        "chain", "category", "observation_key", "wallet", "token_address", "symbol",
        "side", "position_action", "amount_usd", "price_usd", "upstream_timestamp",
        "tx_hash", "first_seen_at", "last_seen_at", "record_json",
    ),
    "wallet_observations": (
        "chain", "wallet", "period", "observed_at", "first_funded_at", "stats_available",
        "quality_score", "quality_grade", "coverage_pct", "realized_profit_usd",
        "unrealized_profit_usd", "winrate", "pnl_ratio", "total_cost_usd",
        "buy_count", "sell_count", "observed_feed_trades", "record_json",
    ),
    "token_observations": (
        "run_id", "chain", "category", "flow_window", "token_address", "symbol",
        "observed_at", "buy_usd", "sell_usd", "net_flow_usd", "buyer_count",
        "seller_count", "buy_pressure_pct", "buy_count", "sell_count",
        "flow_candidate", "record_json",
    ),
    "wallet_activity_events": (
        "chain", "wallet", "event_key", "token_address", "symbol", "event_type",
        "token_amount", "cost_usd", "buy_cost_usd", "gas_usd", "price_usd",
        "upstream_timestamp", "tx_hash", "first_seen_at", "last_seen_at", "record_json",
    ),
    "wallet_activity_sync_state": (
        "chain", "wallet", "pages_read", "next_cursor", "has_more", "status",
        "last_synced_at", "first_sync_at", "rows_returned", "rows_rejected",
    ),
    "token_intelligence_snapshots": (
        "chain", "token_address", "observed_at", "record_json",
    ),
}
_SOURCE_TABLE_BY_CLOUD = {
    "gmgn_refresh_runs": "refresh_runs",
    "gmgn_trade_observations": "trade_observations",
    "gmgn_wallet_stat_snapshots": "wallet_observations",
    "gmgn_token_flow_snapshots": "token_observations",
    "gmgn_activity_events": "wallet_activity_events",
    "gmgn_activity_sync_state": "wallet_activity_sync_state",
    "gmgn_token_intelligence_snapshots": "token_intelligence_snapshots",
}
_CHAIN_VALUES = frozenset({"sol", "bsc", "base", "eth"})
_CATEGORY_VALUES = frozenset({"smartdegen", "kol"})
_PERIOD_VALUES = frozenset({"7d", "30d"})
_FLOW_VALUES = frozenset({"1m", "5m", "1h", "6h", "24h"})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_BIGINT_MAX = (1 << 63) - 1


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError):
        raise GMGNExportError("GMGN source row contains non-JSON or non-finite data.") from None


def _digest_key(parts: list[Any]) -> str:
    return hashlib.sha256(_canonical_json(parts).encode("utf-8")).hexdigest()


def _parse_record_json(raw: Any, field: str) -> dict:
    if not isinstance(raw, str):
        raise GMGNExportError(f"GMGN source {field} is not stored as JSON text.")
    try:
        parsed = json.loads(raw, parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()))
    except (ValueError, TypeError, json.JSONDecodeError):
        raise GMGNExportError(f"GMGN source {field} contains invalid JSON.") from None
    if not isinstance(parsed, dict):
        raise GMGNExportError(f"GMGN source {field} must contain a JSON object.")
    _canonical_json(parsed)
    return parsed


def _text(row: dict, name: str, *, optional=False) -> str | None:
    value = row.get(name)
    if optional and (value is None or value == ""):
        return None
    if not isinstance(value, str) or not value.strip():
        raise GMGNExportError(f"GMGN source field {name} is missing or invalid.")
    return value


def _integer(row: dict, name: str, *, optional=False, minimum=0) -> int | None:
    value = row.get(name)
    if value is None and optional:
        return None
    if type(value) is not int or value < minimum or value > _BIGINT_MAX:
        raise GMGNExportError(f"GMGN source integer field {name} is invalid.")
    return value


def _boolean(row: dict, name: str) -> bool:
    value = row.get(name)
    if type(value) is not int or value not in (0, 1):
        raise GMGNExportError(f"GMGN source boolean field {name} must be 0 or 1.")
    return bool(value)


def _numeric(
    row: dict, name: str, *, optional=True, nonnegative=False,
    minimum: Decimal | None = None, maximum: Decimal | None = None,
) -> str | None:
    value = row.get(name)
    if value is None and optional:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise GMGNExportError(f"GMGN source numeric field {name} is invalid.") from None
    if (
        not number.is_finite()
        or (nonnegative and number < 0)
        or (minimum is not None and number < minimum)
        or (maximum is not None and number > maximum)
    ):
        raise GMGNExportError(f"GMGN source numeric field {name} is outside the accepted range.")
    return format(number.normalize(), "f")


def _chain_category(row: dict) -> tuple[str, str]:
    chain = _text(row, "chain")
    category = _text(row, "category")
    if chain not in _CHAIN_VALUES:
        raise GMGNExportError("GMGN source contains an unsupported chain value.")
    if category not in _CATEGORY_VALUES:
        raise GMGNExportError("GMGN source contains an unsupported wallet category.")
    return chain, category


def _validate_hash(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _HASH_RE.fullmatch(value):
        raise GMGNExportError(f"GMGN source {field} is not a valid SHA-256 event key.")
    return value


def _map_row(table: str, raw: dict) -> dict:
    if table == "refresh_runs":
        run_id = _integer(raw, "run_id", minimum=1)
        chain, category = _chain_category(raw)
        period = _text(raw, "period")
        flow_window = _text(raw, "flow_window")
        if period not in _PERIOD_VALUES or flow_window not in _FLOW_VALUES:
            raise GMGNExportError("GMGN refresh run has an unsupported period or flow window.")
        return {
            "event_key": _digest_key(["gmgn_refresh_runs", run_id]),
            "source_run_id": run_id,
            "chain": chain,
            "category": category,
            "period": period,
            "flow_window": flow_window,
            "observed_at_epoch_s": _integer(raw, "observed_at"),
            "trade_records_returned": _integer(raw, "trade_records_returned"),
            "wallet_profiles_enriched": _integer(raw, "wallet_profiles_enriched"),
            "coverage_json": _parse_record_json(raw["coverage_json"], "coverage_json"),
        }

    if table == "trade_observations":
        chain, category = _chain_category(raw)
        event_key = _validate_hash(raw.get("observation_key"), "observation_key")
        side = _text(raw, "side")
        if side not in {"buy", "sell"}:
            raise GMGNExportError("GMGN trade observation has an unsupported side.")
        action = _text(raw, "position_action", optional=True)
        if action not in (None, "OPEN_OR_ADD", "CLOSE_OR_REDUCE"):
            raise GMGNExportError("GMGN trade observation has an unsupported position action.")
        wallet = _text(raw, "wallet")
        token = _text(raw, "token_address")
        return {
            "event_key": event_key,
            "observation_key": event_key,
            "chain": chain,
            "category": category,
            "wallet_address": wallet,
            "token_address": token,
            "symbol": _text(raw, "symbol", optional=True),
            "side": side,
            "position_action": action,
            "amount_usd": _numeric(raw, "amount_usd", nonnegative=True),
            "price_usd": _numeric(raw, "price_usd"),
            "upstream_timestamp_epoch_s": _integer(raw, "upstream_timestamp", optional=True),
            "first_seen_at_epoch_s": _integer(raw, "first_seen_at"),
            "last_seen_at_epoch_s": _integer(raw, "last_seen_at"),
            "record_json": _parse_record_json(raw["record_json"], "trade record_json"),
        }

    if table == "wallet_observations":
        chain = _text(raw, "chain")
        wallet = _text(raw, "wallet")
        period = _text(raw, "period")
        observed = _integer(raw, "observed_at")
        if chain not in _CHAIN_VALUES or period not in _PERIOD_VALUES:
            raise GMGNExportError("GMGN wallet snapshot has an unsupported chain or period.")
        stats_available = _boolean(raw, "stats_available")
        return {
            "event_key": _digest_key(["gmgn_wallet_stat_snapshots", chain, wallet, period, observed]),
            "chain": chain,
            "wallet_address": wallet,
            "period": period,
            "observed_at_epoch_s": observed,
            "first_funded_at_epoch_s": _integer(raw, "first_funded_at", optional=True),
            "stats_available": stats_available,
            "quality_score": _numeric(raw, "quality_score", minimum=Decimal("0"), maximum=Decimal("100")),
            "quality_grade": _text(raw, "quality_grade", optional=True),
            "coverage_pct": _numeric(raw, "coverage_pct", minimum=Decimal("0"), maximum=Decimal("100")),
            "realized_profit_usd": _numeric(raw, "realized_profit_usd"),
            "unrealized_profit_usd": _numeric(raw, "unrealized_profit_usd"),
            "winrate": _numeric(raw, "winrate"),
            "pnl_ratio": _numeric(raw, "pnl_ratio"),
            "total_cost_usd": _numeric(raw, "total_cost_usd"),
            "buy_count": _numeric(raw, "buy_count", nonnegative=True),
            "sell_count": _numeric(raw, "sell_count", nonnegative=True),
            "observed_feed_trades": _integer(raw, "observed_feed_trades"),
            "record_json": _parse_record_json(raw["record_json"], "wallet record_json"),
        }

    if table == "token_observations":
        run_id = _integer(raw, "run_id", minimum=1)
        chain, category = _chain_category(raw)
        flow_window = _text(raw, "flow_window")
        if flow_window not in _FLOW_VALUES:
            raise GMGNExportError("GMGN token flow has an unsupported time window.")
        token = _text(raw, "token_address")
        return {
            "event_key": _digest_key(["gmgn_token_flow_snapshots", run_id, token]),
            "source_run_id": run_id,
            "chain": chain,
            "category": category,
            "flow_window": flow_window,
            "token_address": token,
            "symbol": _text(raw, "symbol", optional=True),
            "observed_at_epoch_s": _integer(raw, "observed_at"),
            "buy_usd": _numeric(raw, "buy_usd", nonnegative=True),
            "sell_usd": _numeric(raw, "sell_usd", nonnegative=True),
            "net_flow_usd": _numeric(raw, "net_flow_usd"),
            "buyer_count": _integer(raw, "buyer_count"),
            "seller_count": _integer(raw, "seller_count"),
             "buy_pressure_pct": _numeric(raw, "buy_pressure_pct", minimum=Decimal("0"), maximum=Decimal("100")),
            "buy_count": _integer(raw, "buy_count"),
            "sell_count": _integer(raw, "sell_count"),
            "flow_candidate": _boolean(raw, "flow_candidate"),
            "record_json": _parse_record_json(raw["record_json"], "token flow record_json"),
        }

    if table == "wallet_activity_events":
        chain = _text(raw, "chain")
        wallet = _text(raw, "wallet")
        event_key = _validate_hash(raw.get("event_key"), "activity event_key")
        if chain not in _CHAIN_VALUES:
            raise GMGNExportError("GMGN activity event contains an unsupported chain.")
        return {
            "event_key": event_key,
            "chain": chain,
            "wallet_address": wallet,
            "token_address": _text(raw, "token_address"),
            "symbol": _text(raw, "symbol", optional=True),
            "event_type": _text(raw, "event_type"),
            "token_amount": _numeric(raw, "token_amount"),
            "cost_usd": _numeric(raw, "cost_usd"),
            "buy_cost_usd": _numeric(raw, "buy_cost_usd"),
            "gas_usd": _numeric(raw, "gas_usd"),
            "price_usd": _numeric(raw, "price_usd"),
            "upstream_timestamp_epoch_s": _integer(raw, "upstream_timestamp"),
            "tx_hash": _text(raw, "tx_hash", optional=True),
            "first_seen_at_epoch_s": _integer(raw, "first_seen_at"),
            "last_seen_at_epoch_s": _integer(raw, "last_seen_at"),
            "record_json": _parse_record_json(raw["record_json"], "activity record_json"),
        }

    if table == "wallet_activity_sync_state":
        chain = _text(raw, "chain")
        wallet = _text(raw, "wallet")
        if chain not in _CHAIN_VALUES:
            raise GMGNExportError("GMGN activity sync state has an unsupported chain.")
        pages = _integer(raw, "pages_read")
        if pages > 3:
            raise GMGNExportError("GMGN activity sync state exceeds the three-page safety ceiling.")
        next_cursor = _text(raw, "next_cursor", optional=True)
        if next_cursor is not None and len(next_cursor) > 16_384:
            raise GMGNExportError("GMGN activity cursor exceeds the safety size limit.")
        status = _text(raw, "status")
        if status not in {
            "NOT_STARTED", "MORE_PAGES", "PAGE_CAP_REACHED", "COMPLETE_FOR_RETURNED_SAMPLE",
        }:
            raise GMGNExportError("GMGN activity sync state contains an unknown status.")
        last_synced = _integer(raw, "last_synced_at")
        first_sync = _integer(raw, "first_sync_at")
        rows_returned = _integer(raw, "rows_returned")
        rows_rejected = _integer(raw, "rows_rejected")
        has_more = _boolean(raw, "has_more")
        event_key = _digest_key([
            "gmgn_activity_sync_state", chain, wallet, pages, next_cursor,
            has_more, status, last_synced, first_sync, rows_returned, rows_rejected,
        ])
        return {
            "event_key": event_key,
            "chain": chain,
            "wallet_address": wallet,
            "pages_read": pages,
            "next_cursor": next_cursor,
            "has_more": has_more,
            "status": status,
            "last_synced_at_epoch_s": last_synced,
            "first_sync_at_epoch_s": first_sync,
            "rows_returned": rows_returned,
            "rows_rejected": rows_rejected,
        }

    if table == "token_intelligence_snapshots":
        chain = _text(raw, "chain")
        if chain not in _CHAIN_VALUES:
            raise GMGNExportError("GMGN token intelligence has an unsupported chain.")
        token = _text(raw, "token_address")
        observed = _integer(raw, "observed_at")
        return {
            "event_key": _digest_key(["gmgn_token_intelligence_snapshots", chain, token, observed]),
            "chain": chain,
            "token_address": token,
            "observed_at_epoch_s": observed,
            "record_json": _parse_record_json(raw["record_json"], "token intelligence record_json"),
        }

    raise GMGNExportError("Unknown local GMGN source table.")



@dataclass(frozen=True)
class TableManifest:
    table: str
    row_count: int
    sha256: str


@dataclass(frozen=True)
class GMGNExportManifest:
    source_path: str
    sqlcipher_version: str
    tables: tuple[TableManifest, ...]

    @property
    def total_rows(self) -> int:
        return sum(item.row_count for item in self.tables)

    def as_dict(self) -> dict:
        return {
            "source_path": self.source_path,
            "sqlcipher_version": self.sqlcipher_version,
            "total_rows": self.total_rows,
            "tables": [
                {"table": item.table, "row_count": item.row_count, "sha256": item.sha256}
                for item in self.tables
            ],
        }


class GMGNExportSession:
    """One consistent read-only SQLCipher snapshot for preflight and optional upload."""

    MIN_PASSPHRASE_LENGTH = 20

    def __init__(self, database_path: str | Path, passphrase: str, *, batch_size: int = 100):
        if not isinstance(passphrase, str) or len(passphrase) < self.MIN_PASSPHRASE_LENGTH:
            raise ValueError("GMGN database passphrase must contain at least 20 characters")
        if "\x00" in passphrase:
            raise ValueError("GMGN database passphrase contains an unsupported character")
        if type(batch_size) is not int or not 1 <= batch_size <= 100:
            raise ValueError("GMGN export batch size must be between 1 and 100")
        self.database_path = Path(database_path).expanduser()
        self._passphrase = passphrase
        self.batch_size = batch_size
        self._connection = None
        self._sqlcipher_version = ""
        self._manifest: GMGNExportManifest | None = None

    @staticmethod
    def _quote_sql(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    def __enter__(self):
        if not self.database_path.is_file():
            raise GMGNExportError("Encrypted GMGN source database does not exist.")
        try:
            with self.database_path.open("rb") as handle:
                header = handle.read(16)
        except OSError:
            raise GMGNExportError("Encrypted GMGN source database cannot be read.") from None
        if header == b"SQLite format 3\x00":
            raise GMGNExportError("Source database is plaintext SQLite; refusing cloud export.")
        try:
            uri = self.database_path.resolve().as_uri() + "?mode=ro"
            db = sqlcipher.connect(uri, uri=True, timeout=10)
            db.execute(f"PRAGMA key = {self._quote_sql(self._passphrase)}")
            db.execute("PRAGMA cipher_memory_security = ON")
            version = db.execute("PRAGMA cipher_version").fetchone()
            if not version or not version[0]:
                raise GMGNExportError("SQLCipher encryption support is unavailable.")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.row_factory = sqlcipher.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA busy_timeout=10000")
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise GMGNExportError("GMGN source database integrity check failed.")
            foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise GMGNExportError("GMGN source contains broken refresh-run/token references.")
            self._connection = db
            self._sqlcipher_version = str(version[0])
            db.execute("BEGIN")
            # Pin the source snapshot before preflight and upload share this session.
            db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            self._verify_source_schema()
            return self
        except GMGNExportError:
            # __enter__ failures do not trigger __exit__; release a locally
            # opened SQLCipher handle here as well, especially on Windows.
            handle = self._connection
            if handle is None:
                handle = locals().get("db")
            if handle is not None:
                with suppress(Exception):
                    handle.close()
            self._connection = None
            raise
        except Exception:
            with suppress(Exception):
                if "db" in locals():
                    db.close()
            raise GMGNExportError("Encrypted GMGN source could not be opened. Check the passphrase and database integrity.") from None

    def __exit__(self, exc_type, exc, traceback):
        if self._connection is not None:
            with suppress(Exception):
                self._connection.rollback()
            self._connection.close()
            self._connection = None

    def _require_open(self):
        if self._connection is None:
            raise GMGNExportError("GMGN export session is not open.")

    def _verify_source_schema(self):
        self._require_open()
        expected_tables = set(_SOURCE_COLUMNS)
        found = {
            str(row["name"])
            for row in self._connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        if found != expected_tables:
            missing = expected_tables - found
            extra = found - expected_tables
            raise GMGNExportError(
                f"GMGN source schema differs from the approved export contract (missing={len(missing)}, extra={len(extra)})."
            )
        for table, expected_columns in _SOURCE_COLUMNS.items():
            info = self._connection.execute(f"PRAGMA table_info({table})").fetchall()
            found_columns = tuple(str(row["name"]) for row in info)
            if set(found_columns) != set(expected_columns):
                raise GMGNExportError(f"GMGN source schema for {table} differs from the export contract.")

    def _iter_source_batches(self, table: str) -> Iterator[list[dict]]:
        self._require_open()
        columns = _SOURCE_COLUMNS[table]
        order = {
            "refresh_runs": "run_id",
            "trade_observations": "chain, category, observation_key",
            "wallet_observations": "chain, wallet, period, observed_at",
            "token_observations": "run_id, token_address",
            "wallet_activity_events": "chain, wallet, event_key",
            "wallet_activity_sync_state": "chain, wallet",
            "token_intelligence_snapshots": "chain, token_address, observed_at",
        }[table]
        column_sql = ", ".join(f'"{column}"' for column in columns)
        cursor = self._connection.execute(
            f'SELECT {column_sql} FROM "{table}" ORDER BY {order}'
        )
        while True:
            rows = cursor.fetchmany(self.batch_size)
            if not rows:
                break
            yield [dict(row) for row in rows]

    def iter_cloud_batches(self, cloud_table: str) -> Iterator[list[dict]]:
        if cloud_table not in _SOURCE_TABLE_BY_CLOUD:
            raise GMGNExportError("GMGN cloud table is not in the approved export contract.")
        source_table = _SOURCE_TABLE_BY_CLOUD[cloud_table]
        for source_rows in self._iter_source_batches(source_table):
            mapped = [_map_row(source_table, row) for row in source_rows]
            keys = [row["event_key"] for row in mapped]
            if len(set(keys)) != len(keys):
                raise GMGNExportError(f"Duplicate event keys were found in {cloud_table}.")
            yield mapped

    def preflight(self) -> GMGNExportManifest:
        self._require_open()
        manifests = []
        for cloud_table in _TABLES:
            digest = RecordDigest()
            for batch in self.iter_cloud_batches(cloud_table):
                for record in batch:
                    digest.update(record)
            manifests.append(TableManifest(cloud_table, digest.row_count, digest.hexdigest()))
        self._manifest = GMGNExportManifest(
            str(self.database_path.resolve()), self._sqlcipher_version, tuple(manifests)
        )
        return self._manifest

    def upload(self, client: SupabaseRestClient) -> dict:
        self._require_open()
        if self._manifest is None:
            raise GMGNExportError("Run complete GMGN preflight before any cloud upload.")
        uploaded = {}
        for table in _TABLES:
            digest = RecordDigest()
            submitted = 0
            verified = 0
            for batch in self.iter_cloud_batches(table):
                for record in batch:
                    digest.update(record)
                client.insert_gmgn_records(table, batch)
                verified += client.verify_gmgn_records(table, batch)
                submitted += len(batch)
            expected = next(item for item in self._manifest.tables if item.table == table)
            if submitted != expected.row_count or digest.hexdigest() != expected.sha256:
                raise GMGNExportError(
                    f"GMGN source changed or export digest differs for {table}; upload stopped."
                )
            if verified != submitted:
                raise GMGNExportError(f"GMGN batch read-back count differs for {table}; upload stopped.")
            remote = client.audit_gmgn_table(table)
            if remote["row_count"] != expected.row_count or remote["sha256"] != expected.sha256:
                raise GMGNExportError(
                    f"Full Supabase table reconciliation failed for {table} "
                    f"(source rows={expected.row_count}, remote rows={remote['row_count']})."
                )
            uploaded[table] = {
                "submitted": submitted,
                "batch_read_back_verified": verified,
                "remote_rows_reconciled": remote["row_count"],
                "sha256": digest.hexdigest(),
            }
        return {
            "total_submitted": sum(value["submitted"] for value in uploaded.values()),
            "total_read_back_verified": sum(value["batch_read_back_verified"] for value in uploaded.values()),
            "total_remote_rows_reconciled": sum(value["remote_rows_reconciled"] for value in uploaded.values()),
            "tables": uploaded,
        }
