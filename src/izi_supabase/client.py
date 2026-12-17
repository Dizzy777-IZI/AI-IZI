"""Narrow, authenticated Supabase REST client for PROJECT IZI.

This client is insert-only. It refuses service-role keys and uses an authenticated
user JWT. Supabase verifies the JWT and enforces row-level security. Local claim
parsing is only a configuration sanity check, not cryptographic verification.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation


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
        raise SupabaseConfigurationError("A Supabase secret/service key is not accepted by this local client.")
    if key.startswith("sb_publishable_"):
        return
    if key.count(".") == 2:
        claims = _decode_jwt_claims(key)
        if claims.get("role") != "anon":
            raise SupabaseConfigurationError("Use a Supabase publishable key or legacy anon key, never a service-role key.")
        return
    raise SupabaseConfigurationError("Use a Supabase publishable key (or legacy anon key).")


def _validate_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise SupabaseConfigurationError("SUPABASE_URL is required.")
    try:
        parsed = urllib.parse.urlsplit(value.strip())
        port = parsed.port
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
    """Insert-only REST client for the approved market snapshot table."""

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
    SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
    EVENT_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")
    BIGINT_MAX = (1 << 63) - 1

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
            raise SupabaseRequestError(f"Market snapshot field {field} is not a valid decimal.") from None
        if not parsed.is_finite():
            raise SupabaseRequestError(f"Market snapshot field {field} must be finite.")
        if positive and parsed <= 0:
            raise SupabaseRequestError(f"Market snapshot field {field} must be positive.")
        if nonnegative and parsed < 0:
            raise SupabaseRequestError(f"Market snapshot field {field} must not be negative.")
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
            "captured_at_utc": parsed_timestamp.isoformat(),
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

    @staticmethod
    def _raise_http_error(status: int):
        if status == 401:
            raise SupabaseAuthenticationError("Supabase rejected the user access token. Sign in again and retry.")
        if status == 403:
            raise SupabasePolicyError("Supabase denied this write. Check authenticated-user grants and row-level security.")
        if status == 404:
            raise SupabaseSchemaError("Supabase table or REST schema is missing. Apply the PROJECT IZI migration first.")
        if status == 429 or status >= 500:
            raise SupabaseTransientError(f"Supabase returned HTTP {status}. No automatic retry was attempted.")
        raise SupabaseRequestError(f"Supabase rejected the request with HTTP {status}.")

    def _insert_batch(self, records: list[dict]) -> None:
        query = urllib.parse.urlencode({"on_conflict": "owner_id,event_key"})
        url = f"{self.config.base_url}/rest/v1/market_ticker_snapshots?{query}"
        rows = [{"owner_id": self.config.owner_id, **record} for record in records]
        body = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            url, data=body,
            headers={
                "apikey": self.config.publishable_key,
                "Authorization": f"Bearer {self.config.access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Prefer": "resolution=ignore-duplicates,return=minimal",
            },
            method="POST",
        )
        try:
            with self._open(request, timeout=self.config.timeout_seconds) as response:
                status = response.getcode()
                if status is None or not 200 <= int(status) < 300:
                    self._raise_http_error(int(status or 0))
        except urllib.error.HTTPError as exc:
            self._raise_http_error(int(exc.code))
        except (urllib.error.URLError, TimeoutError, OSError):
            raise SupabaseTransientError("Supabase could not be reached. Local source data was not modified; check connectivity before retrying.") from None

    def insert_market_ticker_snapshots(self, records: list[dict]) -> int:
        """Return rows submitted, not rows newly inserted (duplicates are ignored)."""
        if not isinstance(records, list):
            raise SupabaseRequestError("Market snapshot batch must be a list.")
        if len(records) > 500:
            raise SupabaseRequestError("A single sync is limited to 500 market snapshots.")
        validated = [self._validate_market_record(row) for row in records]
        for offset in range(0, len(validated), 100):
            self._insert_batch(validated[offset:offset + 100])
        return len(validated)
