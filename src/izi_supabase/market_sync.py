"""Read-only, idempotent sync of local public Bybit ticker snapshots."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sqlite3

from .client import SupabaseRestClient


class MarketSyncError(RuntimeError):
    """Safe local database validation or read error."""


_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
_COLUMNS = (
    "id", "captured_at_utc", "symbol", "last_price", "turnover_24h",
    "volume_24h", "price_change_24h_pct", "funding_rate",
    "open_interest_value", "bid_price", "ask_price", "next_funding_time_ms",
)
_BIGINT_MAX = (1 << 63) - 1


def _decimal(value, field: str, *, optional=False, positive=False, nonnegative=False):
    if value is None and optional:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise MarketSyncError(f"Local market database contains an invalid {field}.") from None
    if not number.is_finite():
        raise MarketSyncError(f"Local market database contains a non-finite {field}.")
    if positive and number <= 0:
        raise MarketSyncError(f"Local market database contains a non-positive {field}.")
    if nonnegative and number < 0:
        raise MarketSyncError(f"Local market database contains a negative {field}.")
    return format(number, "f")


def _utc_timestamp(value) -> str:
    if not isinstance(value, str) or not value:
        raise MarketSyncError("Local market database contains an invalid capture timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise MarketSyncError("Local market database contains an invalid capture timestamp.") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise MarketSyncError("Local market capture timestamps must include a timezone.")
    return parsed.astimezone(timezone.utc).isoformat()


def normalise_market_row(row: dict) -> dict:
    try:
        source_id = row["id"]
        if type(source_id) is not int or source_id < 1:
            raise MarketSyncError("Local market database contains an invalid row ID.")
        symbol = row["symbol"]
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
            raise MarketSyncError("Local market database contains an invalid symbol.")
        captured = _utc_timestamp(row["captured_at_utc"])
        next_funding = row["next_funding_time_ms"]
        if next_funding is not None and (
            type(next_funding) is not int or not 0 <= next_funding <= _BIGINT_MAX
        ):
            raise MarketSyncError("Local market database contains an invalid next funding timestamp.")
        identity = json.dumps(
            ["bybit-public-collector-v1", captured, symbol, source_id],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        return {
            "event_key": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
            "source_record_id": source_id,
            "captured_at_utc": captured,
            "symbol": symbol,
            "last_price": _decimal(row["last_price"], "last_price", positive=True),
            "turnover_24h": _decimal(row["turnover_24h"], "turnover_24h", nonnegative=True),
            "volume_24h": _decimal(row["volume_24h"], "volume_24h", nonnegative=True),
            "price_change_24h_pct": _decimal(row["price_change_24h_pct"], "price_change_24h_pct"),
            "funding_rate": _decimal(row["funding_rate"], "funding_rate", optional=True),
            "open_interest_value": _decimal(row["open_interest_value"], "open_interest_value", optional=True, nonnegative=True),
            "bid_price": _decimal(row["bid_price"], "bid_price", optional=True, positive=True),
            "ask_price": _decimal(row["ask_price"], "ask_price", optional=True, positive=True),
            "next_funding_time_ms": next_funding,
        }
    except KeyError as exc:
        raise MarketSyncError(f"Local market database is missing column {exc.args[0]}.") from None
    except (TypeError, ValueError, OverflowError):
        raise MarketSyncError("Local market database contains an invalid numeric or timestamp field.") from None


def read_market_snapshots(database_path: str | Path, limit: int = 100) -> list[dict]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise MarketSyncError("Market sync limit must be between 1 and 500.")
    path = Path(database_path).expanduser()
    if not path.is_file():
        raise MarketSyncError("Local market database does not exist.")
    try:
        database_uri = path.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(database_uri, uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                "SELECT " + ", ".join(_COLUMNS) +
                " FROM market_ticker_snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        raise MarketSyncError("Local market database could not be read. Check the path and schema.") from None
    return [normalise_market_row(dict(row)) for row in reversed(rows)]


def sync_market_database(database_path: str | Path, client: SupabaseRestClient, limit: int = 100) -> int:
    records = read_market_snapshots(database_path, limit)
    submitted = client.insert_market_ticker_snapshots(records)
    verified = client.verify_market_ticker_snapshots(records)
    if verified != submitted:
        raise MarketSyncError("Supabase read-back did not verify every submitted market snapshot.")
    return verified
