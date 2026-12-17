"""Authenticated, owner-scoped Supabase REST client for PROJECT IZI.

Uses a publishable key plus an authenticated-user JWT. Supabase verifies the
JWT and enforces RLS. Local claim parsing is configuration validation only.
This client has no generic SQL, update, delete, RPC, signer, or order endpoint.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from .integrity import RecordDigest


class SupabaseError(RuntimeError):
    """Base class for safe, user-facing Supabase errors."""


class SupabaseConfigurationError(SupabaseError):
    pass


class SupabaseAuthenticationError(SupabaseError):
    pass


class SupabasePolicyError(SupabaseError):
    pass


class SupabaseSchemaError(SupabaseError):
    pass


class SupabaseTransientError(SupabaseError):
    pass


class SupabaseRequestError(SupabaseError):
    pass


_SENSITIVE_JSON_KEYS = frozenset({
    "privatekey", "secret", "secretkey", "seed", "seedphrase", "mnemonic",
    "password", "passwd", "apikey", "accesstoken", "refreshtoken",
    "authorization", "servicerolekey", "credential", "credentials", "clientsecret",
})


def _reject_sensitive_json_fields(value, context: str) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str) and re.sub(r"[^a-z0-9]", "", key.lower()) in _SENSITIVE_JSON_KEYS:
                raise SupabaseRequestError(f"{context} contains a credential-like field name.")
            _reject_sensitive_json_fields(nested, context)
    elif isinstance(value, list):
        for nested in value:
            _reject_sensitive_json_fields(nested, context)


def _decode_jwt_claims(token: str) -> dict:
    if not isinstance(token, str) or len(token) > 16384:
        raise SupabaseConfigurationError("Supabase access token is missing or malformed.")
    parts = token.split(".")
    if len(parts) != 3:
        raise SupabaseConfigurationError("SUPABASE_ACCESS_TOKEN must be a Supabase user access JWT.")
    try:
        payload = parts[1]
        payload += "=" * ((4 - len(payload) % 4) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeError, json.JSONDecodeError):
        raise SupabaseConfigurationError("Supabase access token is malformed.") from None
    if not isinstance(claims, dict):
        raise SupabaseConfigurationError("Supabase access token claims are malformed.")
    return claims


def _validate_publishable_key(key: str) -> None:
    if not isinstance(key, str) or not key or len(key) > 4096:
        raise SupabaseConfigurationError("SUPABASE_PUBLISHABLE_KEY is required.")
    if key.startswith("sb_secret_"):
        raise SupabaseConfigurationError("A Supabase secret/service key is not accepted by this client.")
    if key.startswith("sb_publishable_"):
        return
    if key.count(".") == 2:
        claims = _decode_jwt_claims(key)
        if claims.get("role") != "anon":
            raise SupabaseConfigurationError("Use a publishable key or legacy anon key, never a service-role key.")
        return
    raise SupabaseConfigurationError("Use a Supabase publishable key (or legacy anon key).")


def _validate_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise SupabaseConfigurationError("SUPABASE_URL is required.")
    try:
        parsed = urllib.parse.urlsplit(value.strip())
        _ = parsed.port
    except ValueError:
        raise SupabaseConfigurationError("SUPABASE_URL is malformed.") from None
    local_hosts = {"127.0.0.1", "localhost", "::1"}
    is_local_http = parsed.scheme == "http" and (parsed.hostname or "").lower() in local_hosts
    if parsed.scheme != "https" and not is_local_http:
        raise SupabaseConfigurationError("SUPABASE_URL must use HTTPS; HTTP is allowed only for loopback local Supabase.")
    if (
        not parsed.hostname or parsed.username or parsed.password
        or parsed.query or parsed.fragment or parsed.path not in ("", "/")
    ):
        raise SupabaseConfigurationError("SUPABASE_URL must be a project base URL without credentials, path, query, or fragment.")
    return value.strip().rstrip("/")


@dataclass(frozen=True)
class SupabaseConfig:
    base_url: str
    publishable_key: str
    access_token: str
    owner_id: str
    timeout_seconds: float = 10.0

    @classmethod
    def from_env(cls, environ=None) -> "SupabaseConfig":
        source = os.environ if environ is None else environ
        base_url = _validate_base_url(source.get("SUPABASE_URL", ""))
        publishable_key = source.get("SUPABASE_PUBLISHABLE_KEY", "")
        _validate_publishable_key(publishable_key)
        access_token = source.get("SUPABASE_ACCESS_TOKEN", "")
        claims = _decode_jwt_claims(access_token)
        if claims.get("role") != "authenticated":
            raise SupabaseConfigurationError("SUPABASE_ACCESS_TOKEN must belong to an authenticated user, not anon or service_role.")
        try:
            owner_id = str(uuid.UUID(str(claims.get("sub"))))
        except (ValueError, TypeError, AttributeError):
            raise SupabaseConfigurationError("Supabase user token has no valid user ID.") from None
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        if "authenticated" not in audiences:
            raise SupabaseConfigurationError("Supabase user token must have the authenticated audience.")
        expiry = claims.get("exp")
        if expiry is None:
            raise SupabaseConfigurationError("Supabase user token must have an expiry.")
        try:
            numeric_expiry = float(expiry)
            if not math.isfinite(numeric_expiry) or numeric_expiry <= time.time():
                raise SupabaseConfigurationError("Supabase user access token has expired.")
        except (ValueError, TypeError, OverflowError):
            raise SupabaseConfigurationError("Supabase user access token expiry is malformed.") from None
        try:
            timeout = float(source.get("SUPABASE_TIMEOUT_SECONDS", "10"))
        except (TypeError, ValueError):
            raise SupabaseConfigurationError("SUPABASE_TIMEOUT_SECONDS must be a number.") from None
        if not math.isfinite(timeout) or not 1 <= timeout <= 30:
            raise SupabaseConfigurationError("SUPABASE_TIMEOUT_SECONDS must be between 1 and 30.")
        return cls(base_url, publishable_key, access_token, owner_id, timeout)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SupabaseRestClient:
    """Insert/read only REST client for an explicit allowlist of IZI tables."""

    MARKET_COLUMNS = frozenset({
        "event_key", "source_record_id", "captured_at_utc", "symbol",
        "last_price", "turnover_24h", "volume_24h", "price_change_24h_pct",
        "funding_rate", "open_interest_value", "bid_price", "ask_price",
        "next_funding_time_ms",
    })
    REQUIRED_MARKET_COLUMNS = frozenset({
        "event_key", "source_record_id", "captured_at_utc", "symbol",
        "last_price", "turnover_24h", "volume_24h", "price_change_24h_pct",
    })
    GMGN_COLUMNS = {
        "gmgn_refresh_runs": frozenset({
            "event_key", "source_run_id", "chain", "category", "period", "flow_window",
            "observed_at_epoch_s", "trade_records_returned", "wallet_profiles_enriched",
            "coverage_json",
        }),
        "gmgn_trade_observations": frozenset({
            "event_key", "observation_key", "chain", "category", "wallet_address",
            "token_address", "symbol", "side", "position_action", "amount_usd",
            "price_usd", "upstream_timestamp_epoch_s", "first_seen_at_epoch_s",
            "last_seen_at_epoch_s", "record_json",
        }),
        "gmgn_wallet_stat_snapshots": frozenset({
            "event_key", "chain", "wallet_address", "period", "observed_at_epoch_s",
            "first_funded_at_epoch_s", "stats_available", "quality_score", "quality_grade",
            "coverage_pct", "realized_profit_usd", "unrealized_profit_usd", "winrate",
            "pnl_ratio", "total_cost_usd", "buy_count", "sell_count",
            "observed_feed_trades", "record_json",
        }),
        "gmgn_token_flow_snapshots": frozenset({
            "event_key", "source_run_id", "chain", "category", "flow_window",
            "token_address", "symbol", "observed_at_epoch_s", "buy_usd", "sell_usd",
            "net_flow_usd", "buyer_count", "seller_count", "buy_pressure_pct",
            "buy_count", "sell_count", "flow_candidate", "record_json",
        }),
        "gmgn_activity_events": frozenset({
            "event_key", "chain", "wallet_address", "token_address", "symbol",
            "event_type", "token_amount", "cost_usd", "buy_cost_usd", "gas_usd",
            "price_usd", "upstream_timestamp_epoch_s", "tx_hash",
            "first_seen_at_epoch_s", "last_seen_at_epoch_s", "record_json",
        }),
        "gmgn_activity_sync_state": frozenset({
            "event_key", "chain", "wallet_address", "pages_read", "next_cursor",
            "has_more", "status", "last_synced_at_epoch_s", "first_sync_at_epoch_s",
            "rows_returned", "rows_rejected",
        }),
        "gmgn_token_intelligence_snapshots": frozenset({
            "event_key", "chain", "token_address", "observed_at_epoch_s", "record_json",
        }),
    }
    EVENT_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")
    GMGN_NUMERIC_COLUMNS = {
        "gmgn_trade_observations": frozenset({"amount_usd", "price_usd"}),
        "gmgn_wallet_stat_snapshots": frozenset({
            "quality_score", "coverage_pct", "realized_profit_usd", "unrealized_profit_usd",
            "winrate", "pnl_ratio", "total_cost_usd", "buy_count", "sell_count",
        }),
        "gmgn_token_flow_snapshots": frozenset({
            "buy_usd", "sell_usd", "net_flow_usd", "buy_pressure_pct",
        }),
        "gmgn_activity_events": frozenset({
            "token_amount", "cost_usd", "buy_cost_usd", "gas_usd", "price_usd",
        }),
    }
    PAPER_COLUMNS = {
        "solana_paper_journal_events": frozenset({
            "event_key", "config_fingerprint", "journal_version", "source_sequence",
            "intent_id", "intent_json", "result_json", "created_at_ms",
        }),
        "solana_paper_source_events": frozenset({
            "event_key", "config_fingerprint", "source_wallet", "source_signature",
            "first_intent_id",
        }),
        "solana_paper_state_snapshots": frozenset({
            "event_key", "config_fingerprint", "journal_version", "event_count",
            "source_event_count", "initial_token_balances", "current_token_balances",
            "initial_sol_balance_lamports", "current_sol_balance_lamports",
            "kill_switch_active", "kill_switch_reason", "snapshot_at_ms",
        }),
        "bybit_paper_risk_decisions": frozenset({
            "event_key", "risk_config_fingerprint", "decision_id", "symbol", "direction",
            "entry_price", "stop_price", "take_profit_price", "leverage", "margin_mode",
            "equity", "daily_loss_fraction", "market_data_age_seconds", "open_positions",
            "pending_entry_orders", "allowed", "reason", "risk_budget", "quantity",
            "notional", "execution_enabled", "decision_at_ms", "risk_input_json",
            "risk_result_json",
        }),
        "bybit_paper_state_snapshots": frozenset({
            "event_key", "risk_config_fingerprint", "snapshot_version", "snapshot_at_ms",
            "equity", "daily_loss_fraction", "open_positions", "pending_entry_orders",
            "kill_switch_active", "kill_switch_reason", "execution_enabled", "state_json",
        }),
    }
    PAPER_FINGERPRINT_FIELD = {
        "solana_paper_journal_events": "config_fingerprint",
        "solana_paper_source_events": "config_fingerprint",
        "solana_paper_state_snapshots": "config_fingerprint",
        "bybit_paper_risk_decisions": "risk_config_fingerprint",
        "bybit_paper_state_snapshots": "risk_config_fingerprint",
    }
    PAPER_NUMERIC_COLUMNS = {
        "bybit_paper_risk_decisions": frozenset({
            "entry_price", "stop_price", "take_profit_price", "leverage", "equity",
            "daily_loss_fraction", "risk_budget", "quantity", "notional",
        }),
        "bybit_paper_state_snapshots": frozenset({"equity", "daily_loss_fraction"}),
    }
    PAPER_INTEGER_COLUMNS = {
        "solana_paper_journal_events": frozenset({
            "journal_version", "source_sequence", "created_at_ms",
        }),
        "solana_paper_state_snapshots": frozenset({
            "journal_version", "event_count", "source_event_count",
            "initial_sol_balance_lamports", "current_sol_balance_lamports", "snapshot_at_ms",
        }),
        "bybit_paper_risk_decisions": frozenset({
            "market_data_age_seconds", "open_positions", "pending_entry_orders", "decision_at_ms",
        }),
        "bybit_paper_state_snapshots": frozenset({
            "snapshot_version", "snapshot_at_ms", "open_positions", "pending_entry_orders",
        }),
    }
    SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
    BIGINT_MAX = (1 << 63) - 1
    RESPONSE_LIMIT_BYTES = 8 * 1024 * 1024

    def __init__(self, config: SupabaseConfig, opener=None):
        self.config = config
        self._open = opener or self._default_open

    @staticmethod
    def _default_open(request, timeout):
        opener = urllib.request.build_opener(_NoRedirectHandler())
        return opener.open(request, timeout=timeout)

    @staticmethod
    def _decimal_string(value, field: str, *, optional=False, positive=False, nonnegative=False):
        if value is None and optional:
            return None
        try:
            parsed = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            raise SupabaseRequestError(f"Numeric field {field} is invalid.") from None
        if not parsed.is_finite():
            raise SupabaseRequestError(f"Numeric field {field} must be finite.")
        if positive and parsed <= 0:
            raise SupabaseRequestError(f"Numeric field {field} must be positive.")
        if nonnegative and parsed < 0:
            raise SupabaseRequestError(f"Numeric field {field} must not be negative.")
        return format(parsed, "f")

    @classmethod
    def _validate_market_record(cls, record: dict) -> dict:
        if not isinstance(record, dict):
            raise SupabaseRequestError("Market snapshot record must be an object.")
        unknown = set(record) - cls.MARKET_COLUMNS
        missing = cls.REQUIRED_MARKET_COLUMNS - set(record)
        if unknown or missing:
            raise SupabaseRequestError("Market snapshot fields do not match the approved schema.")
        event_key = record.get("event_key")
        if not isinstance(event_key, str) or not cls.EVENT_KEY_PATTERN.fullmatch(event_key):
            raise SupabaseRequestError("Market snapshot event key is invalid.")
        source_id = record.get("source_record_id")
        if isinstance(source_id, bool) or not isinstance(source_id, int) or source_id < 1:
            raise SupabaseRequestError("Market snapshot source record ID is invalid.")
        symbol = record.get("symbol")
        if not isinstance(symbol, str) or not cls.SYMBOL_PATTERN.fullmatch(symbol):
            raise SupabaseRequestError("Market snapshot symbol is invalid.")
        timestamp = record.get("captured_at_utc")
        if not isinstance(timestamp, str):
            raise SupabaseRequestError("Market snapshot timestamp is invalid.")
        try:
            parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            raise SupabaseRequestError("Market snapshot timestamp is invalid.") from None
        if parsed_timestamp.tzinfo is None or parsed_timestamp.utcoffset() is None:
            raise SupabaseRequestError("Market snapshot timestamp must include a timezone.")
        next_funding = record.get("next_funding_time_ms")
        if next_funding is not None and (
            isinstance(next_funding, bool) or not isinstance(next_funding, int)
            or not 0 <= next_funding <= cls.BIGINT_MAX
        ):
            raise SupabaseRequestError("Market snapshot next funding timestamp is invalid.")
        return {
            "event_key": event_key,
            "source_record_id": source_id,
            "captured_at_utc": parsed_timestamp.astimezone(timezone.utc).isoformat(),
            "symbol": symbol,
            "last_price": cls._decimal_string(record.get("last_price"), "last_price", positive=True),
            "turnover_24h": cls._decimal_string(record.get("turnover_24h"), "turnover_24h", nonnegative=True),
            "volume_24h": cls._decimal_string(record.get("volume_24h"), "volume_24h", nonnegative=True),
            "price_change_24h_pct": cls._decimal_string(record.get("price_change_24h_pct"), "price_change_24h_pct"),
            "funding_rate": cls._decimal_string(record.get("funding_rate"), "funding_rate", optional=True),
            "open_interest_value": cls._decimal_string(record.get("open_interest_value"), "open_interest_value", optional=True, nonnegative=True),
            "bid_price": cls._decimal_string(record.get("bid_price"), "bid_price", optional=True, positive=True),
            "ask_price": cls._decimal_string(record.get("ask_price"), "ask_price", optional=True, positive=True),
            "next_funding_time_ms": next_funding,
        }

    @classmethod
    def _validate_gmgn_record(cls, table: str, record: dict) -> dict:
        allowed = cls.GMGN_COLUMNS.get(table)
        if allowed is None:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        if not isinstance(record, dict) or set(record) - allowed or "event_key" not in record:
            raise SupabaseRequestError(f"GMGN row does not match the approved {table} schema.")
        if len(record) != len(allowed) or set(record) != allowed:
            raise SupabaseRequestError(f"GMGN row is incomplete for {table}; export stopped before network access.")
        key = record.get("event_key")
        if not isinstance(key, str) or not cls.EVENT_KEY_PATTERN.fullmatch(key):
            raise SupabaseRequestError(f"GMGN event key is invalid for {table}.")
        if "owner_id" in record:
            raise SupabaseRequestError("GMGN export rows must not supply owner_id.")
        try:
            # Reject NaN/Infinity anywhere in nested records before JSON encoding.
            json.dumps(record, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise SupabaseRequestError(f"GMGN row contains non-JSON or non-finite values for {table}.") from None
        for field in ("record_json", "coverage_json"):
            if field in record and not isinstance(record[field], dict):
                raise SupabaseRequestError(f"GMGN {field} must be a JSON object.")
        _reject_sensitive_json_fields(record, f"GMGN row for {table}")
        return dict(record)

    @staticmethod
    def _raise_http_error(status: int):
        if status == 401:
            raise SupabaseAuthenticationError("Supabase rejected the user access token. Sign in again and retry.")
        if status == 403:
            raise SupabasePolicyError("Supabase denied the operation. Check authenticated-user grants and row-level security.")
        if status == 404:
            raise SupabaseSchemaError("Supabase table or REST schema is missing. Apply the PROJECT IZI migration first.")
        if status == 429 or status >= 500:
            raise SupabaseTransientError(f"Supabase returned HTTP {status}. No automatic retry was attempted.")
        raise SupabaseRequestError(f"Supabase rejected the request with HTTP {status}.")

    @staticmethod
    def _read_response_body(response) -> bytes:
        reader = getattr(response, "read", None)
        if not callable(reader):
            return b""
        body = reader(SupabaseRestClient.RESPONSE_LIMIT_BYTES + 1)
        if not isinstance(body, bytes) or len(body) > SupabaseRestClient.RESPONSE_LIMIT_BYTES:
            raise SupabaseResponseTooLargeError("Supabase response exceeded the configured safety limit.")
        return body

    def _request(self, method: str, url: str, body: bytes | None = None, prefer: str | None = None):
        if method not in {"GET", "POST"}:
            raise SupabaseRequestError("Only explicit Supabase GET and POST operations are supported.")
        headers = {
            "apikey": self.config.publishable_key,
            "Authorization": f"Bearer {self.config.access_token}",
            "Accept": "application/json",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._open(request, timeout=self.config.timeout_seconds) as response:
                status = response.getcode()
                if status is None or not 200 <= int(status) < 300:
                    self._raise_http_error(int(status or 0))
                payload = self._read_response_body(response)
        except urllib.error.HTTPError as exc:
            self._raise_http_error(int(exc.code))
        except (urllib.error.URLError, TimeoutError, OSError):
            raise SupabaseTransientError("Supabase could not be reached. Local source data was not modified; check connectivity before retrying.") from None
        return payload

    @staticmethod
    def _parse_json_rows(payload: bytes, context: str) -> list[dict]:
        if not payload:
            return []
        try:
            decoded = json.loads(payload.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise SupabaseRequestError(f"Supabase returned invalid JSON for {context}.") from None
        if not isinstance(decoded, list) or any(not isinstance(row, dict) for row in decoded):
            raise SupabaseRequestError(f"Supabase returned an unexpected row format for {context}.")
        if len(decoded) > 100:
            raise SupabaseRequestError(f"Supabase returned more than one bounded batch for {context}.")
        return decoded

    def _insert_batch(self, table: str, records: list[dict]) -> None:
        query = urllib.parse.urlencode({"on_conflict": "owner_id,event_key"})
        url = f"{self.config.base_url}/rest/v1/{table}?{query}"
        rows = [{"owner_id": self.config.owner_id, **record} for record in records]
        try:
            body = json.dumps(rows, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):
            raise SupabaseRequestError(f"Rows could not be encoded safely for {table}.") from None
        self._request(
            "POST", url, body=body,
            prefer="resolution=ignore-duplicates,return=minimal",
        )

    def _fetch_batch(self, table: str, event_keys: list[str]) -> list[dict]:
        if not event_keys:
            return []
        if table != "market_ticker_snapshots" and table not in self.GMGN_COLUMNS and table not in self.PAPER_COLUMNS:
            raise SupabaseRequestError("Table is not in the approved Supabase read allowlist.")
        if len(event_keys) > 100 or any(
            not isinstance(key, str) or not self.EVENT_KEY_PATTERN.fullmatch(key)
            for key in event_keys
        ):
            raise SupabaseRequestError("Read-back event keys must be 1–100 SHA-256 hex values.")
        # Hash-only values are constrained and safe to insert into this PostgREST
        # filter grammar. The JWT owner predicate is a second boundary; RLS remains
        # authoritative even if a client-side filter is altered.
        event_filter = "in.(" + ",".join(event_keys) + ")"
        query = urllib.parse.urlencode({
            "select": "*",
            "owner_id": "eq." + self.config.owner_id,
            "event_key": event_filter,
            "limit": "100",
        })
        url = f"{self.config.base_url}/rest/v1/{table}?{query}"
        rows = self._parse_json_rows(self._request("GET", url), table)
        requested = set(event_keys)
        seen = set()
        for row in rows:
            if row.get("owner_id") != self.config.owner_id:
                raise SupabasePolicyError(f"Supabase returned a row outside the authenticated owner scope for {table}.")
            key = row.get("event_key")
            if key not in requested or key in seen:
                raise SupabaseRequestError(f"Supabase returned an unexpected or duplicate event key for {table}.")
            seen.add(key)
        return rows

    @staticmethod
    def _equivalent(expected, actual) -> bool:
        if expected is None or actual is None:
            return expected is actual
        if isinstance(expected, bool) or isinstance(actual, bool):
            return type(expected) is bool and type(actual) is bool and expected is actual
        if isinstance(expected, dict):
            return (
                isinstance(actual, dict)
                and set(expected) == set(actual)
                and all(SupabaseRestClient._equivalent(value, actual[key]) for key, value in expected.items())
            )
        if isinstance(expected, list):
            return (
                isinstance(actual, list) and len(expected) == len(actual)
                and all(SupabaseRestClient._equivalent(left, right) for left, right in zip(expected, actual))
            )
        if isinstance(expected, (int, float, Decimal)) or isinstance(actual, (int, float, Decimal)):
            try:
                left, right = Decimal(str(expected)), Decimal(str(actual))
                return left.is_finite() and right.is_finite() and left == right
            except (InvalidOperation, ValueError, TypeError):
                return False
        if isinstance(expected, str) and isinstance(actual, str):
            # Numeric SQL values are commonly returned as JSON numbers by PostgREST.
            try:
                left, right = Decimal(expected), Decimal(actual)
                if left.is_finite() and right.is_finite():
                    return left == right
            except (InvalidOperation, ValueError):
                pass
        return type(expected) is type(actual) and expected == actual

    def _verify_rows(self, table: str, expected_records: list[dict]) -> int:
        if not expected_records:
            return 0
        by_key = {record["event_key"]: record for record in expected_records}
        if len(by_key) != len(expected_records):
            raise SupabaseRequestError(f"Duplicate source event keys were found in {table}; export stopped.")
        fetched = self._fetch_batch(table, list(by_key))
        remote_by_key = {row["event_key"]: row for row in fetched}
        missing = set(by_key) - set(remote_by_key)
        if missing:
            raise SupabaseRequestError(f"Supabase read-back is missing {len(missing)} rows from {table}.")
        for event_key, expected in by_key.items():
            remote = remote_by_key[event_key]
            for field, value in expected.items():
                if not self._equivalent(value, remote.get(field)):
                    raise SupabaseRequestError(
                        f"Supabase read-back content mismatch in {table} for event {event_key[:12]} ({field})."
                    )
        return len(fetched)

    def insert_market_ticker_snapshots(self, records: list[dict]) -> int:
        """Insert rows idempotently; return submitted rows, not newly inserted rows."""
        if not isinstance(records, list):
            raise SupabaseRequestError("Market snapshot batch must be a list.")
        if len(records) > 500:
            raise SupabaseRequestError("A single market sync is limited to 500 snapshots.")
        validated = [self._validate_market_record(row) for row in records]
        if len({row["event_key"] for row in validated}) != len(validated):
            raise SupabaseRequestError("Duplicate event keys exist in the market snapshot batch.")
        for offset in range(0, len(validated), 100):
            self._insert_batch("market_ticker_snapshots", validated[offset:offset + 100])
        return len(validated)

    def fetch_market_ticker_snapshots(self, event_keys: list[str]) -> list[dict]:
        if not isinstance(event_keys, list) or len(event_keys) > 500:
            raise SupabaseRequestError("Market read-back is limited to 500 event keys.")
        rows = []
        for offset in range(0, len(event_keys), 100):
            rows.extend(self._fetch_batch("market_ticker_snapshots", event_keys[offset:offset + 100]))
        return rows

    def verify_market_ticker_snapshots(self, records: list[dict]) -> int:
        validated = [self._validate_market_record(row) for row in records]
        verified = 0
        for offset in range(0, len(validated), 100):
            verified += self._verify_rows(
                "market_ticker_snapshots", validated[offset:offset + 100]
            )
        return verified

    def insert_gmgn_records(self, table: str, records: list[dict]) -> int:
        """Append-only insert for one allowlisted GMGN table."""
        if table not in self.GMGN_COLUMNS:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        if not isinstance(records, list) or len(records) > 500:
            raise SupabaseRequestError("A GMGN sync batch must contain 0–500 rows.")
        validated = [self._validate_gmgn_record(table, row) for row in records]
        if len({row["event_key"] for row in validated}) != len(validated):
            raise SupabaseRequestError(f"Duplicate source event keys exist in {table}.")
        for offset in range(0, len(validated), 100):
            self._insert_batch(table, validated[offset:offset + 100])
        return len(validated)

    def fetch_gmgn_records(self, table: str, event_keys: list[str]) -> list[dict]:
        if table not in self.GMGN_COLUMNS:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        if not isinstance(event_keys, list) or len(event_keys) > 500:
            raise SupabaseRequestError("GMGN read-back is limited to 500 event keys.")
        rows = []
        for offset in range(0, len(event_keys), 100):
            rows.extend(self._fetch_batch(table, event_keys[offset:offset + 100]))
        return rows

    def verify_gmgn_records(self, table: str, records: list[dict]) -> int:
        if table not in self.GMGN_COLUMNS:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        validated = [self._validate_gmgn_record(table, row) for row in records]
        verified = 0
        for offset in range(0, len(validated), 100):
            verified += self._verify_rows(table, validated[offset:offset + 100])
        return verified

    @classmethod
    def _validate_paper_record(cls, table: str, record: dict) -> dict:
        allowed = cls.PAPER_COLUMNS.get(table)
        if allowed is None:
            raise SupabaseRequestError("Paper journal table is not in the approved allowlist.")
        if not isinstance(record, dict) or set(record) != allowed:
            raise SupabaseRequestError(f"Paper journal row does not match the approved {table} schema.")
        if "owner_id" in record:
            raise SupabaseRequestError("Paper journal rows must not supply owner_id.")
        event_key = record.get("event_key")
        if not isinstance(event_key, str) or not cls.EVENT_KEY_PATTERN.fullmatch(event_key):
            raise SupabaseRequestError(f"Paper journal event key is invalid for {table}.")
        fingerprint_field = cls.PAPER_FINGERPRINT_FIELD[table]
        fingerprint = record.get(fingerprint_field)
        if not isinstance(fingerprint, str) or not cls.EVENT_KEY_PATTERN.fullmatch(fingerprint):
            raise SupabaseRequestError(f"Paper journal configuration fingerprint is invalid for {table}.")

        normalized = dict(record)
        for field in cls.PAPER_INTEGER_COLUMNS.get(table, frozenset()):
            value = normalized.get(field)
            if type(value) is not int or value < 0 or value > cls.BIGINT_MAX:
                raise SupabaseRequestError(f"Paper journal integer field {field} is invalid.")

        for field in cls.PAPER_NUMERIC_COLUMNS.get(table, frozenset()):
            value = normalized.get(field)
            if value is None:
                continue
            try:
                number = Decimal(str(value))
            except (InvalidOperation, ValueError, TypeError):
                raise SupabaseRequestError(f"Paper journal numeric field {field} is invalid.") from None
            if not number.is_finite():
                raise SupabaseRequestError(f"Paper journal numeric field {field} must be finite.")
            if field in {"entry_price", "stop_price", "take_profit_price", "leverage", "equity"} and number <= 0:
                raise SupabaseRequestError(f"Paper journal numeric field {field} must be positive.")
            if field == "daily_loss_fraction" and not Decimal("0") <= number <= Decimal("0.0075"):
                raise SupabaseRequestError("Paper journal daily_loss_fraction exceeds the approved hard cap.")
            normalized[field] = format(number.normalize(), "f")
        record = normalized

        if table.startswith("solana_paper_"):
            if table == "solana_paper_journal_events":
                if record["journal_version"] < 1 or record["source_sequence"] < 1:
                    raise SupabaseRequestError("Solana paper event sequence/version must be positive.")
                if not isinstance(record.get("intent_id"), str) or not record["intent_id"].strip() or len(record["intent_id"]) > 128:
                    raise SupabaseRequestError("Solana paper intent_id is invalid.")
                intent = record["intent_json"]
                result = record["result_json"]
                if not isinstance(intent, dict) or not isinstance(result, dict):
                    raise SupabaseRequestError("Solana paper intent/result JSON must be objects.")
                if intent.get("intent_id") != record["intent_id"] or result.get("intent_id") != record["intent_id"]:
                    raise SupabaseRequestError("Solana paper intent ID does not match its journal JSON.")
                if (
                    result.get("status") not in {"FILLED", "REJECTED"}
                    or type(result.get("accepted")) is not bool
                    or (result.get("status") == "FILLED") is not result.get("accepted")
                ):
                    raise SupabaseRequestError("Solana paper result status/accepted flag is inconsistent.")
                if result.get("can_sign") is not False or result.get("can_submit") is not False:
                    raise SupabaseRequestError("Solana paper record must prove can_sign=false and can_submit=false.")
            elif table == "solana_paper_source_events":
                if not all(isinstance(record.get(field), str) and record[field].strip()
                           for field in ("source_wallet", "source_signature", "first_intent_id")):
                    raise SupabaseRequestError("Solana paper source event identity is incomplete.")
                if len(record["first_intent_id"]) > 128:
                    raise SupabaseRequestError("Solana paper first_intent_id is invalid.")
            else:
                if type(record["kill_switch_active"]) is not bool:
                    raise SupabaseRequestError("Solana paper kill-switch state must be boolean.")
                if not isinstance(record["kill_switch_reason"], str):
                    raise SupabaseRequestError("Solana paper kill-switch reason must be text.")
                for field in ("initial_token_balances", "current_token_balances"):
                    balances = record[field]
                    if not isinstance(balances, dict):
                        raise SupabaseRequestError("Solana paper token balances must be JSON objects.")
                    for mint, amount in balances.items():
                        if not isinstance(mint, str) or not re.fullmatch(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$", mint):
                            raise SupabaseRequestError("Solana paper state contains an invalid token mint.")
                        if type(amount) is not int or amount < 0 or amount > cls.BIGINT_MAX:
                            raise SupabaseRequestError("Solana paper state contains an invalid token balance.")
                if record["kill_switch_active"] != bool(record["kill_switch_reason"].strip()):
                    raise SupabaseRequestError("Solana paper kill-switch reason/state is inconsistent.")
                if record["event_count"] > record["journal_version"] or record["source_event_count"] > record["event_count"]:
                    raise SupabaseRequestError("Solana paper state event counts are inconsistent.")
                if record["current_sol_balance_lamports"] > record["initial_sol_balance_lamports"]:
                    # The simulator only pays synthetic network fees; it cannot create SOL.
                    raise SupabaseRequestError("Solana paper current SOL balance cannot exceed its initial synthetic balance.")

        if table.startswith("bybit_paper_"):
            if record.get("execution_enabled") is not False:
                raise SupabaseRequestError("Bybit PAPER rows must set execution_enabled=false.")
            if table == "bybit_paper_risk_decisions":
                if record.get("direction") not in {"LONG", "SHORT"}:
                    raise SupabaseRequestError("Bybit PAPER decision direction is invalid.")
                if record.get("margin_mode") != "ISOLATED":
                    raise SupabaseRequestError("Bybit PAPER decisions must use ISOLATED margin.")
                if not isinstance(record.get("symbol"), str) or not re.fullmatch(r"^[A-Z0-9]{2,20}USDT$", record["symbol"]):
                    raise SupabaseRequestError("Bybit PAPER decision symbol is invalid.")
                if any(type(record.get(field)) is not int or record[field] < 0 for field in ("market_data_age_seconds", "open_positions", "pending_entry_orders")):
                    raise SupabaseRequestError("Bybit PAPER integer risk inputs are invalid.")
                if type(record.get("allowed")) is not bool or not isinstance(record.get("reason"), str) or not record["reason"].strip():
                    raise SupabaseRequestError("Bybit PAPER decision outcome is invalid.")
                if record["direction"] == "LONG" and not Decimal(str(record["stop_price"])) < Decimal(str(record["entry_price"])) < Decimal(str(record["take_profit_price"])):
                    raise SupabaseRequestError("Bybit LONG price levels are inconsistent.")
                if record["direction"] == "SHORT" and not Decimal(str(record["take_profit_price"])) < Decimal(str(record["entry_price"])) < Decimal(str(record["stop_price"])):
                    raise SupabaseRequestError("Bybit SHORT price levels are inconsistent.")
                if record.get("leverage") is None or Decimal(str(record["leverage"])) > Decimal("2"):
                    raise SupabaseRequestError("Bybit PAPER decision leverage exceeds the hard cap.")
                if record.get("market_data_age_seconds") > 15:
                    raise SupabaseRequestError("Bybit PAPER decision market data is stale.")
                if Decimal(str(record.get("daily_loss_fraction"))) > Decimal("0.0075"):
                    raise SupabaseRequestError("Bybit PAPER decision exceeds the daily loss cap.")
                if record["risk_input_json"] is None or not isinstance(record["risk_input_json"], dict):
                    raise SupabaseRequestError("Bybit PAPER risk_input_json must be an object.")
                if not isinstance(record["risk_result_json"], dict):
                    raise SupabaseRequestError("Bybit PAPER risk_result_json must be an object.")
                if type(record["risk_result_json"].get("allowed")) is not bool:
                    raise SupabaseRequestError("Bybit PAPER risk result must contain a boolean allowed flag.")
                if record["risk_result_json"].get("execution_enabled") is not False:
                    raise SupabaseRequestError("Bybit PAPER risk result must prove execution_enabled=false.")
                if record["risk_result_json"].get("decision_id") != record["decision_id"]:
                    raise SupabaseRequestError("Bybit PAPER decision ID mismatch.")
                if record["risk_result_json"].get("allowed") is not record["allowed"] or record["risk_result_json"].get("reason") != record["reason"]:
                    raise SupabaseRequestError("Bybit PAPER result fields do not match the decision columns.")
                mirrored_fields = (
                    ("symbol", "symbol"), ("direction", "direction"),
                    ("margin_mode", "margin_mode"), ("leverage", "leverage"),
                    ("entry_price", "entry_price"), ("stop_price", "stop_price"),
                    ("take_profit_price", "take_profit_price"), ("equity", "equity"),
                    ("daily_loss_fraction", "daily_loss_fraction"),
                    ("market_data_age_seconds", "market_data_age_seconds"),
                    ("open_positions", "open_positions"),
                    ("pending_entry_orders", "pending_entry_orders"),
                )
                for input_field, column in mirrored_fields:
                    if input_field not in record["risk_input_json"] or not cls._equivalent(
                        record[column], record["risk_input_json"][input_field]
                    ):
                        raise SupabaseRequestError(f"Bybit PAPER risk input differs from its {column} column.")
            else:
                if type(record["kill_switch_active"]) is not bool:
                    raise SupabaseRequestError("Bybit PAPER kill-switch state must be boolean.")
                if Decimal(str(record.get("daily_loss_fraction"))) > Decimal("0.0075"):
                    raise SupabaseRequestError("Bybit PAPER state exceeds the daily loss cap.")
                if any(type(record.get(field)) is not int or record[field] < 0 for field in ("open_positions", "pending_entry_orders")):
                    raise SupabaseRequestError("Bybit PAPER state counts are invalid.")
                if not isinstance(record["kill_switch_reason"], str):
                    raise SupabaseRequestError("Bybit PAPER kill-switch reason must be text.")
                if record["kill_switch_active"] != bool(record["kill_switch_reason"].strip()):
                    raise SupabaseRequestError("Bybit PAPER kill-switch reason/state is inconsistent.")
                if not isinstance(record["state_json"], dict) or record["state_json"].get("execution_enabled") is not False:
                    raise SupabaseRequestError("Bybit PAPER state JSON must prove execution_enabled=false.")
                if record["state_json"].get("journal_version") != record["snapshot_version"]:
                    raise SupabaseRequestError("Bybit PAPER state JSON version does not match its snapshot column.")
                if record["state_json"].get("decision_count") != record["snapshot_version"] - int(record["kill_switch_active"]):
                    raise SupabaseRequestError("Bybit PAPER decision count does not reconcile with journal version.")
                if type(record["state_json"].get("risk_context_observed")) is not bool:
                    raise SupabaseRequestError("Bybit PAPER state must label risk-context observation explicitly.")
                if record["state_json"].get("mode") != "PAPER_RISK_DECISIONS_ONLY":
                    raise SupabaseRequestError("Bybit PAPER state must be labelled as risk decisions only.")

        try:
            json.dumps(record, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise SupabaseRequestError(f"Paper journal row contains non-JSON or non-finite values for {table}.") from None
        _reject_sensitive_json_fields(record, f"Paper journal row for {table}")
        return dict(record)

    def insert_paper_records(self, table: str, records: list[dict]) -> int:
        if table not in self.PAPER_COLUMNS:
            raise SupabaseRequestError("Paper journal table is not in the approved allowlist.")
        if not isinstance(records, list) or len(records) > 500:
            raise SupabaseRequestError("A paper journal batch must contain 0–500 rows.")
        validated = [self._validate_paper_record(table, row) for row in records]
        keys = [row["event_key"] for row in validated]
        if len(set(keys)) != len(keys):
            raise SupabaseRequestError(f"Duplicate source event keys exist in {table}.")
        for offset in range(0, len(validated), 100):
            self._insert_batch(table, validated[offset:offset + 100])
        return len(validated)

    def fetch_paper_records(self, table: str, event_keys: list[str]) -> list[dict]:
        if table not in self.PAPER_COLUMNS:
            raise SupabaseRequestError("Paper journal table is not in the approved allowlist.")
        if not isinstance(event_keys, list) or len(event_keys) > 500:
            raise SupabaseRequestError("Paper journal read-back is limited to 500 event keys.")
        rows = []
        for offset in range(0, len(event_keys), 100):
            rows.extend(self._fetch_batch(table, event_keys[offset:offset + 100]))
        return rows

    def verify_paper_records(self, table: str, records: list[dict]) -> int:
        if table not in self.PAPER_COLUMNS:
            raise SupabaseRequestError("Paper journal table is not in the approved allowlist.")
        validated = [self._validate_paper_record(table, row) for row in records]
        verified = 0
        for offset in range(0, len(validated), 100):
            verified += self._verify_rows(table, validated[offset:offset + 100])
        return verified

    def _fetch_paper_audit_page(
        self, table: str, config_fingerprint: str, after_event_key: str | None
    ) -> list[dict]:
        if table not in self.PAPER_COLUMNS or not self.EVENT_KEY_PATTERN.fullmatch(config_fingerprint):
            raise SupabaseRequestError("Paper audit scope is invalid.")
        if after_event_key is not None and not self.EVENT_KEY_PATTERN.fullmatch(after_event_key):
            raise SupabaseRequestError("Paper audit cursor is invalid.")
        fingerprint_field = self.PAPER_FINGERPRINT_FIELD[table]
        params = {
            "select": "*",
            "owner_id": "eq." + self.config.owner_id,
            fingerprint_field: "eq." + config_fingerprint,
            "order": "event_key.asc",
            "limit": "100",
        }
        if after_event_key is not None:
            params["event_key"] = "gt." + after_event_key
        url = f"{self.config.base_url}/rest/v1/{table}?{urllib.parse.urlencode(params)}"
        rows = self._parse_json_rows(self._request("GET", url), table)
        previous = after_event_key or ""
        output = []
        numeric_fields = self.PAPER_NUMERIC_COLUMNS.get(table, frozenset())
        for row in rows:
            if row.get("owner_id") != self.config.owner_id:
                raise SupabasePolicyError(f"Supabase returned a paper row outside the authenticated owner scope for {table}.")
            if row.get(fingerprint_field) != config_fingerprint:
                raise SupabasePolicyError(f"Supabase returned a paper row outside the selected config partition for {table}.")
            key = row.get("event_key")
            if not isinstance(key, str) or not self.EVENT_KEY_PATTERN.fullmatch(key) or key <= previous:
                raise SupabaseRequestError(f"Paper audit pagination returned a non-increasing event key for {table}.")
            previous = key
            projected = {field: row.get(field) for field in self.PAPER_COLUMNS[table]}
            for field in numeric_fields:
                value = projected[field]
                if value is None:
                    continue
                try:
                    numeric = Decimal(str(value))
                except (InvalidOperation, ValueError, TypeError):
                    raise SupabaseRequestError(f"Paper audit numeric data is invalid for {table}.{field}.") from None
                if not numeric.is_finite():
                    raise SupabaseRequestError(f"Paper audit numeric data is non-finite for {table}.{field}.")
                projected[field] = format(numeric.normalize(), "f")
            output.append(self._validate_paper_record(table, projected))
        return output

    def audit_paper_table(self, table: str, config_fingerprint: str) -> dict:
        if table not in self.PAPER_COLUMNS or not self.EVENT_KEY_PATTERN.fullmatch(config_fingerprint):
            raise SupabaseRequestError("Paper audit scope is invalid.")
        fingerprint_field = self.PAPER_FINGERPRINT_FIELD[table]
        digest = RecordDigest()
        row_count = 0
        after_key = None
        while True:
            page = self._fetch_paper_audit_page(table, config_fingerprint, after_key)
            if not page:
                break
            for record in page:
                digest.update(record)
                row_count += 1
            after_key = page[-1]["event_key"]
            if len(page) < 100:
                break
        return {"row_count": row_count, "sha256": digest.hexdigest(), "fingerprint_field": fingerprint_field}


    def _fetch_gmgn_audit_page(self, table: str, after_event_key: str | None) -> list[dict]:
        if table not in self.GMGN_COLUMNS:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        if after_event_key is not None and not self.EVENT_KEY_PATTERN.fullmatch(after_event_key):
            raise SupabaseRequestError("GMGN audit cursor is invalid.")
        params = {
            "select": "*",
            "owner_id": "eq." + self.config.owner_id,
            "order": "event_key.asc",
            "limit": "100",
        }
        if after_event_key is not None:
            params["event_key"] = "gt." + after_event_key
        url = f"{self.config.base_url}/rest/v1/{table}?{urllib.parse.urlencode(params)}"
        rows = self._parse_json_rows(self._request("GET", url), table)
        previous = after_event_key or ""
        normalized = []
        numeric_fields = self.GMGN_NUMERIC_COLUMNS.get(table, frozenset())
        for row in rows:
            if row.get("owner_id") != self.config.owner_id:
                raise SupabasePolicyError(f"Supabase returned a row outside the authenticated owner scope for {table}.")
            key = row.get("event_key")
            if not isinstance(key, str) or not self.EVENT_KEY_PATTERN.fullmatch(key) or key <= previous:
                raise SupabaseRequestError(f"Supabase pagination returned an invalid or non-increasing key for {table}.")
            previous = key
            projected = {field: row.get(field) for field in self.GMGN_COLUMNS[table]}
            for field in numeric_fields:
                value = projected[field]
                if value is None:
                    continue
                try:
                    numeric = Decimal(str(value))
                except (InvalidOperation, ValueError, TypeError):
                    raise SupabaseRequestError(f"Supabase returned invalid numeric data for {table}.{field}.") from None
                if not numeric.is_finite():
                    raise SupabaseRequestError(f"Supabase returned non-finite data for {table}.{field}.")
                projected[field] = format(numeric.normalize(), "f")
            normalized.append(self._validate_gmgn_record(table, projected))
        return normalized

    def audit_gmgn_table(self, table: str) -> dict:
        """Stream the full authenticated owner partition and return count + content digest."""
        if table not in self.GMGN_COLUMNS:
            raise SupabaseRequestError("GMGN table is not in the approved export allowlist.")
        digest = RecordDigest()
        row_count = 0
        after_key = None
        while True:
            page = self._fetch_gmgn_audit_page(table, after_key)
            if not page:
                break
            for record in page:
                digest.update(record)
                row_count += 1
            after_key = page[-1]["event_key"]
            if len(page) < 100:
                break
        return {"row_count": row_count, "sha256": digest.hexdigest()}



class SupabaseResponseTooLargeError(SupabaseRequestError):
    """Raised when a response exceeds the configured safety limit."""
