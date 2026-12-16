#!/usr/bin/env python3
"""Local, read-only GMGN smart-wallet screener for PROJECT IZI.

The server binds to loopback by default. It invokes the official gmgn-cli;
it never accepts or stores private keys and exposes no trading endpoints.
"""
from __future__ import annotations

import getpass
import hmac
import ipaddress
import json
import math
import os
import shutil
import sys
import subprocess
import time
import threading
from observation_store import ObservationStore, ObservationStoreError
from gmgn_analysis import (
    ACTIVITY_MAX_PAGES_PER_SCAN,
    activity_command,
    normalise_token_dossier,
    parse_activity_page,
    created_tokens_command,
    parse_created_tokens,
    shared_funder_clusters,
    validate_chain_address,
)
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, urlsplit

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
CLI = os.environ.get("GMGN_CLI_BIN", "gmgn-cli")
TIMEOUT = int(os.environ.get("GMGN_TIMEOUT_SECONDS", "35"))
CACHE_TTL = int(os.environ.get("GMGN_CACHE_TTL_SECONDS", "900"))
# Conservative local budget: one full refresh (track=1 + wallet_stats=3)
# per UTC day by default. This is a local safety ceiling, NOT GMGN's published
# daily quota. Override only after checking the active GMGN plan.
DAILY_BUDGET_UNITS = max(1, int(os.environ.get("GMGN_DAILY_BUDGET_UNITS", "4")))
QUOTA_STATE_PATH = ROOT / ".gmgn_quota_state.json"
QUOTA_LOCK = threading.Lock()
OBSERVATION_DB_PATH = os.environ.get("IZI_GMGN_DB_PATH", str(ROOT / "izi_observations.sqlite3"))
# Deliberately lazy: the encrypted store must not be opened before a hidden
# passphrase has been entered interactively by the local operator.
OBSERVATION_STORE: ObservationStore | None = None
CACHE: dict[str, tuple[float, dict]] = {}
WINDOWS = {"1m": 60, "5m": 300, "1h": 3600, "6h": 21600, "24h": 86400}
CHAINS = {"sol", "bsc", "base", "eth"}
CATEGORIES = {"smartdegen": "smartmoney", "kol": "kol"}
PERIODS = {"7d", "30d"}


class GMGNError(RuntimeError):
    def __init__(self, message: str, code: str = "GMGN_ERROR", status: int = 502):
        super().__init__(message)
        self.code = code
        self.status = status


def validate_loopback_bind_host(host: str) -> str:
    """Fail closed: the unauthenticated local dashboard must never bind publicly."""
    try:
        address = ipaddress.ip_address(str(host))
    except ValueError as exc:
        raise ValueError("IZI_GMGN_HOST must be a loopback IP address such as 127.0.0.1") from exc
    if not isinstance(address, ipaddress.IPv4Address) or not address.is_loopback:
        raise ValueError("IZI GMGN server only supports an IPv4 loopback bind; public interfaces are blocked")
    return str(address)


def allow_local_api_request(headers, server_port: int, require_origin: bool = False) -> bool:
    """Block cross-origin requests and DNS-rebinding Host headers on local API routes."""
    try:
        host_header = str(headers.get("Host") or "")
        authority = urlsplit("//" + host_header)
        hostname = authority.hostname
        if not hostname or authority.username or authority.password or authority.port != int(server_port):
            return False
        host_ip = ipaddress.ip_address(hostname)
        if not isinstance(host_ip, ipaddress.IPv4Address) or not host_ip.is_loopback:
            return False

        origin = headers.get("Origin")
        if require_origin and not origin:
            return False
        if origin:
            parsed_origin = urlsplit(str(origin))
            if (
                parsed_origin.scheme != "http"
                or parsed_origin.hostname != hostname
                or parsed_origin.port != int(server_port)
                or parsed_origin.username
                or parsed_origin.password
                or parsed_origin.path not in ("", "/")
                or parsed_origin.query
                or parsed_origin.fragment
            ):
                return False

        fetch_site = str(headers.get("Sec-Fetch-Site") or "").lower()
        if fetch_site and fetch_site not in {"same-origin", "none"}:
            return False
        return True
    except (TypeError, ValueError):
        return False


def query_only_environment(environment=None) -> dict[str, str]:
    """Remove GMGN signing/private-key environment variables from every CLI subprocess."""
    source = os.environ if environment is None else environment
    blocked = {
        "GMGN_PRIVATE_KEY",
        "GMGN_PRIVATE_KEY_PATH",
        "GMGN_API_KEY",
        "GMGN_API_SECRET",
        "GMGN_AUTH_KEY",
        "GMGN_AUTH_TOKEN",
        "GMGN_ACCESS_TOKEN",
    }
    return {str(key): str(value) for key, value in source.items() if key not in blocked}


def dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def number(value) -> float | None:
    parsed = dec(value)
    if parsed is None:
        return None
    converted = float(parsed)
    return converted if math.isfinite(converted) else None


def parse_finite_json_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number")
    return parsed


def reject_nonstandard_json_constant(value: str):
    raise ValueError(f"non-standard JSON constant: {value}")


def first(mapping: dict, *keys, default=None):
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return default


def unwrap(payload):
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def rows(payload, *keys) -> list[dict]:
    value = unwrap(payload)
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        for key in keys:
            candidate = value.get(key)
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
    return []


def cli_json(arguments: list[str]) -> object:
    if not shutil.which(CLI):
        raise GMGNError(
            "GMGN CLI belum terpasang. Jalankan: npm install -g gmgn-cli",
            "GMGN_CLI_MISSING", 503
        )
    try:
        completed = subprocess.run(
            [CLI, *arguments],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
            shell=False,
            # Keep query-only subprocesses isolated from any trading key that
            # might exist in the caller's environment.
            env=query_only_environment(),
        )
    except subprocess.TimeoutExpired:
        raise GMGNError("Permintaan GMGN melewati batas waktu. Coba lagi nanti.", "GMGN_TIMEOUT", 504)
    except OSError:
        raise GMGNError("GMGN CLI tidak dapat dijalankan.", "GMGN_CLI_ERROR", 503)

    if completed.returncode != 0:
        # Do not return raw stderr: provider messages may contain configuration details.
        text = (completed.stderr or completed.stdout or "").lower()
        if "rate_limit" in text or "429" in text:
            raise GMGNError(
                "GMGN membatasi frekuensi permintaan. Hentikan refresh dan tunggu cooldown provider.",
                "GMGN_RATE_LIMIT", 429
            )
        if "api_key" in text or "config" in text or "auth_key" in text:
            raise GMGNError(
                "GMGN API Key belum terkonfigurasi atau tidak valid. Konfigurasikan lewat gmgn-cli config --apply pada mesin ini.",
                "GMGN_NOT_CONFIGURED", 503
            )
        raise GMGNError("GMGN menolak permintaan. Periksa konfigurasi CLI dan coba lagi.", "GMGN_UPSTREAM_ERROR", 502)

    output = completed.stdout.strip()
    if not output:
        raise GMGNError("GMGN mengembalikan respons kosong.", "GMGN_EMPTY_RESPONSE", 502)
    # CLI --raw should produce JSON. Accept leading CLI banners without logging them.
    start_candidates = [i for i in (output.find("{"), output.find("[")) if i >= 0]
    if not start_candidates:
        raise GMGNError("Respons GMGN bukan JSON yang dikenali.", "GMGN_BAD_JSON", 502)
    try:
        return json.loads(
            output[min(start_candidates):],
            parse_float=parse_finite_json_float,
            parse_constant=reject_nonstandard_json_constant,
        )
    except (json.JSONDecodeError, ValueError, OverflowError):
        raise GMGNError("Respons GMGN bukan JSON numerik yang valid.", "GMGN_BAD_JSON", 502)


def timestamp_seconds(value) -> int | None:
    parsed = number(value)
    if parsed is None:
        return None
    if parsed > 10_000_000_000:
        parsed /= 1000
    return int(parsed)


def normalise_trade(item: dict, category: str) -> dict | None:
    maker_info = item.get("maker_info") or {}
    token = item.get("base_token") or item.get("token") or {}
    address = first(item, "maker", "wallet_address") or first(maker_info, "address")
    token_address = first(item, "base_address", "token_address") or first(token, "address", "token_address")
    if not address or not token_address:
        return None
    side = str(item.get("side", "")).lower()
    if side not in {"buy", "sell"}:
        return None
    tags = maker_info.get("tags") or []
    if not isinstance(tags, list):
        tags = []
    position_flag = number(item.get("is_open_or_close"))
    position_action = "OPEN_OR_ADD" if position_flag == 0 else ("CLOSE_OR_REDUCE" if position_flag == 1 else None)
    token_created_at = timestamp_seconds(first(token, "token_create_time", "token_open_time"))
    if token_created_at == 0:
        token_created_at = None
    return {
        "wallet": str(address),
        "wallet_name": first(maker_info, "name", "twitter_name", default=""),
        "twitter": first(maker_info, "twitter_username", default=""),
        "tags": [str(tag) for tag in tags],
        "token_address": str(token_address),
        "symbol": str(first(token, "symbol", default="UNKNOWN")),
        "token_name": str(first(token, "name", default="")),
        "token_created_at": token_created_at,
        "side": side,
        "amount_usd": number(first(item, "amount_usd", "cost_usd")),
        "price_usd": number(item.get("price_usd")),
        "timestamp": timestamp_seconds(item.get("timestamp")),
        "is_open_or_close": item.get("is_open_or_close"),
        "position_action": position_action,
        "tx_hash": first(item, "transaction_hash", "tx_hash", default=""),
        "category": category,
    }


def smartmoney_trades(chain: str, category: str, limit: int = 200) -> list[dict]:
    route = CATEGORIES[category]
    payload = cli_json(["track", route, "--chain", chain, "--limit", str(limit), "--raw"])
    raw_rows = rows(payload, "list", "records", "trades")
    result = []
    for item in raw_rows:
        trade = normalise_trade(item, category)
        if not trade:
            continue
        try:
            # Treat provider fields as untrusted too; never pass malformed
            # wallet/token values into later CLI commands or explorer links.
            validate_chain_address(chain, trade["wallet"])
            validate_chain_address(chain, trade["token_address"])
        except ValueError:
            continue
        if category == "smartdegen":
            # The GMGN public smart-money feed can carry multiple wallet tags.
            # Keep this tab specific to the explicit smart_degen classification.
            tags = {tag.lower().replace("-", "_") for tag in trade["tags"]}
            if "smart_degen" not in tags:
                continue
        result.append(trade)
    return result


def side_flow_usd(items: list[dict]) -> float | None:
    """Return exact-side USD flow; None means at least one row lacks a USD amount."""
    if not items:
        return 0.0
    amounts = [dec(item.get("amount_usd")) for item in items]
    if any(amount is None for amount in amounts):
        return None
    try:
        total = float(sum(amounts, Decimal(0)))
    except (OverflowError, ValueError):
        return None
    return total if math.isfinite(total) else None


def summarise_window(trades: list[dict], now: int, window_seconds: int) -> dict:
    recent = [
        trade for trade in trades
        if trade.get("timestamp") is not None
        and now - window_seconds <= trade["timestamp"] <= now
    ]
    buys = [trade for trade in recent if trade["side"] == "buy"]
    sells = [trade for trade in recent if trade["side"] == "sell"]
    buy_usd = side_flow_usd(buys)
    sell_usd = side_flow_usd(sells)
    net_usd = buy_usd - sell_usd if buy_usd is not None and sell_usd is not None else None
    return {
        "wallets_observed": len({trade["wallet"] for trade in recent}),
        "trades_observed": len(recent),
        "buy_volume_usd": buy_usd,
        "sell_volume_usd": sell_usd,
        "net_flow_usd": net_usd,
        "unpriced_trades": sum(1 for trade in recent if dec(trade.get("amount_usd")) is None),
    }


def aggregate_tokens(trades: list[dict], now: int, window_seconds: int) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for trade in trades:
        ts = trade.get("timestamp")
        if ts is not None and now - window_seconds <= ts <= now:
            grouped[trade["token_address"]].append(trade)

    output = []
    for address, items in grouped.items():
        buys = [item for item in items if item["side"] == "buy"]
        sells = [item for item in items if item["side"] == "sell"]
        buy_usd = side_flow_usd(buys)
        sell_usd = side_flow_usd(sells)
        net = buy_usd - sell_usd if buy_usd is not None and sell_usd is not None else None
        makers = {item["wallet"] for item in items}
        buy_makers = {item["wallet"] for item in buys}
        sell_makers = {item["wallet"] for item in sells}
        opening_buyers = {item["wallet"] for item in buys if item.get("position_action") == "OPEN_OR_ADD"}
        closing_sellers = {item["wallet"] for item in sells if item.get("position_action") == "CLOSE_OR_REDUCE"}
        first_item = items[0]
        gross_flow = (buy_usd + sell_usd) if buy_usd is not None and sell_usd is not None else None
        buy_pressure_pct = (buy_usd / gross_flow * 100.0) if gross_flow and gross_flow > 0 else None
        flow_accumulation = bool(
            len(opening_buyers) >= 3 and net is not None and net > 0
            and buy_pressure_pct is not None and buy_pressure_pct >= 70.0
            and all(dec(item.get("amount_usd")) is not None for item in items)
        )
        output.append({
            "address": address,
            "symbol": first_item["symbol"],
            "name": first_item["token_name"],
            "token_created_at": first_item["token_created_at"],
            "buy_usd": buy_usd,
            "sell_usd": sell_usd,
            "net_flow_usd": net,
            "unpriced_trade_count": sum(1 for item in items if dec(item.get("amount_usd")) is None),
            "buy_count": len(buys),
            "sell_count": len(sells),
            "wallet_count": len(makers),
            "buyer_count": len(buy_makers),
            "seller_count": len(sell_makers),
            "opening_buyer_count": len(opening_buyers),
            "closing_seller_count": len(closing_sellers),
            "position_action_unknown_count": sum(1 for item in items if item.get("position_action") is None),
            "buy_pressure_pct": round(buy_pressure_pct, 2) if buy_pressure_pct is not None else None,
            "flow_accumulation_candidate": flow_accumulation,
            "last_trade_at": max((item["timestamp"] or 0) for item in items),
        })
    return sorted(
        output,
        key=lambda item: (
            item["net_flow_usd"] is not None,
            item["net_flow_usd"] if item["net_flow_usd"] is not None else float("-inf"),
        ),
        reverse=True,
    )


def cluster_signals(trades: list[dict], now: int, window_seconds: int = 1800) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for trade in trades:
        ts = trade.get("timestamp")
        if ts is not None and now - window_seconds <= ts <= now:
            grouped[(trade["token_address"], trade["side"])].append(trade)

    signals = []
    for (address, side), items in grouped.items():
        makers = {item["wallet"] for item in items}
        if len(makers) >= 3:
            signals.append({
                "address": address,
                "symbol": items[0]["symbol"],
                "side": side,
                "wallet_count": len(makers),
                "trade_count": len(items),
                "volume_usd": side_flow_usd(items),
                "first_trade_at": min(item["timestamp"] for item in items),
                "last_trade_at": max(item["timestamp"] for item in items),
                "strength": "STRONG",
            })
    return sorted(
        signals,
        key=lambda item: (
            item["wallet_count"],
            item["volume_usd"] is not None,
            item["volume_usd"] if item["volume_usd"] is not None else float("-inf"),
        ),
        reverse=True,
    )


WALLET_STATS_FIELDS = {
    "realized_profit", "unrealized_profit", "winrate", "total_cost",
    "buy_count", "sell_count", "pnl",
}


def wallet_stats_command(chain: str, wallets: list[str], period: str) -> list[str]:
    if period not in PERIODS:
        raise ValueError("Unsupported wallet stats period")
    if len(wallets) > 40:
        raise ValueError("wallet stats batch is limited to 40 addresses")
    safe_wallets = [validate_chain_address(chain, wallet) for wallet in wallets]
    command = ["portfolio", "stats", "--chain", chain]
    for wallet in safe_wallets:
        command.extend(["--wallet", wallet])
    command.extend(["--period", period, "--raw"])
    return command


def normalise_wallet_stats(payload, requested_wallets: list[str]) -> dict[str, dict]:
    """Handle documented GMGN single-object and batch-array responses."""
    value = unwrap(payload)
    candidates: list[tuple[str | None, dict]] = []
    if isinstance(value, list):
        candidates = [(None, row) for row in value if isinstance(row, dict)]
    elif isinstance(value, dict):
        if WALLET_STATS_FIELDS.intersection(value):
            candidates = [(None, value)]
        else:
            for address, row in value.items():
                if str(address) in requested_wallets and isinstance(row, dict) and WALLET_STATS_FIELDS.intersection(row):
                    candidates.append((str(address), row))
            if not candidates:
                nested = first(value, "list", "wallets", "results")
                if isinstance(nested, list):
                    candidates = [(None, row) for row in nested if isinstance(row, dict)]

    mapped: dict[str, dict] = {}
    for index, (key_address, row) in enumerate(candidates):
        address = key_address or first(row, "wallet_address", "address")
        if not address and len(requested_wallets) == 1 and len(candidates) == 1:
            address = requested_wallets[0]
        elif not address and len(candidates) == len(requested_wallets):
            address = requested_wallets[index]
        if address and str(address) in requested_wallets:
            mapped[str(address)] = row
    return mapped


def query_wallet_stats(chain: str, wallets: list[str], period: str) -> dict[str, dict]:
    if not wallets:
        return {}
    stats_by_wallet: dict[str, dict] = {}
    for offset in range(0, min(len(wallets), 40), 40):
        batch = wallets[offset:offset + 40]
        payload = cli_json(wallet_stats_command(chain, batch, period))
        stats_by_wallet.update(normalise_wallet_stats(payload, batch))
    return stats_by_wallet


def wallet_quality(profile: dict, observed_trade_count: int, wallet_created_at: int | None) -> dict:
    """Transparent IZI heuristic; never presented as GMGN's proprietary score.

    Missing components are excluded from the denominator and reported through
    coverage. Scores with less than 50% data coverage are withheld.
    """
    components: dict[str, float] = {}
    weights = {"pnl_cost": 30.0, "winrate": 25.0, "realized_pnl_sign": 15.0,
               "period_trade_sample": 10.0, "observed_trade_sample": 10.0,
               "wallet_age": 10.0}

    pnl_ratio = number(profile.get("pnl"))
    if pnl_ratio is not None:
        components["pnl_cost"] = max(0.0, min(30.0, (pnl_ratio + 1.0) * 15.0))

    winrate = number(profile.get("winrate"))
    if winrate is not None:
        if winrate > 1.0 and winrate <= 100.0:
            winrate /= 100.0
        components["winrate"] = max(0.0, min(25.0, winrate * 25.0))

    realized = number(profile.get("realized_profit"))
    if realized is not None:
        components["realized_pnl_sign"] = 15.0 if realized > 0 else (7.5 if realized == 0 else 0.0)

    period_count_values = [number(profile.get("buy_count")), number(profile.get("sell_count"))]
    if all(value is not None for value in period_count_values):
        components["period_trade_sample"] = min(10.0, (sum(period_count_values) / 30.0) * 10.0)

    if observed_trade_count is not None:
        components["observed_trade_sample"] = min(10.0, (max(0, observed_trade_count) / 20.0) * 10.0)

    if wallet_created_at is not None:
        age_days = max(0.0, (time.time() - wallet_created_at) / 86400.0)
        components["wallet_age"] = min(10.0, (age_days / 180.0) * 10.0)

    available_weight = sum(weights[key] for key in components)
    coverage = available_weight
    score = (sum(components.values()) / available_weight * 100.0) if available_weight else None
    if coverage < 50.0:
        grade = "INSUFFICIENT"
        score = None
    elif score >= 80:
        grade = "A"
    elif score >= 65:
        grade = "B"
    elif score >= 50:
        grade = "C"
    else:
        grade = "D"
    return {
        "score": round(score, 1) if score is not None else None,
        "grade": grade,
        "coverage_pct": round(coverage, 1),
        "components": {key: round(value, 2) for key, value in components.items()},
        "method": "IZI heuristic v1; not GMGN score; missing fields excluded",
    }


def build_wallets(trades: list[dict], stats: dict[str, dict], period: str = "7d") -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for trade in trades:
        grouped[trade["wallet"]].append(trade)

    wallets = []
    for address, items in grouped.items():
        profile = stats.get(address, {})
        common = profile.get("common") or {}
        if not isinstance(common, dict):
            common = {}
        first_funded_at = timestamp_seconds(common.get("created_at"))
        buys = [item for item in items if item["side"] == "buy"]
        sells = [item for item in items if item["side"] == "sell"]
        observed_trade_count = len(items)
        quality = wallet_quality(profile, observed_trade_count, first_funded_at)
        wallets.append({
            "quality_score": quality["score"],
            "quality_grade": quality["grade"],
            "quality_coverage_pct": quality["coverage_pct"],
            "quality_components": quality["components"],
            "quality_method": quality["method"],
            "address": address,
            "name": items[0]["wallet_name"] or first(common, "name", "twitter_username", default=""),
            "twitter": items[0]["twitter"] or common.get("twitter_username", ""),
            "tags": sorted({tag for item in items for tag in item["tags"]} or set(common.get("tags") or [])),
            "wallet_first_funded_at": first_funded_at,
            "funding_source_address": common.get("fund_from_address") or "",
            "observed_buys": len(buys),
            "observed_sells": len(sells),
            "observed_volume_usd": side_flow_usd(items),
            "last_active_at": max((item["timestamp"] or 0) for item in items),
            "winrate": number(profile.get("winrate")),
            "pnl_ratio": number(profile.get("pnl")),
            "realized_profit_usd": number(profile.get("realized_profit")),
            "unrealized_profit_usd": number(profile.get("unrealized_profit")),
            "total_cost_usd": number(profile.get("total_cost")),
            "buy_count_7d_or_period": number(profile.get("buy_count")),
            "sell_count_7d_or_period": number(profile.get("sell_count")),
            "stats_period": period if profile else "unavailable",
        })
    wallets.sort(
        key=lambda item: (
            item["realized_profit_usd"] is not None,
            item["realized_profit_usd"] if item["realized_profit_usd"] is not None else -1e30,
            item["winrate"] if item["winrate"] is not None else -1,
        ),
        reverse=True,
    )
    return wallets


def reserve_daily_budget(units: int = 4) -> dict:
    """Reserve estimated GMGN route-weight units once per UTC day.

    Local conservative guard only; it does not know the provider's account usage.
    Reserve before network calls so failures/429s cannot cause retry storms.
    """
    today = datetime.now(timezone.utc).date().isoformat()
    with QUOTA_LOCK:
        state = {"date_utc": today, "used_units": 0}
        try:
            loaded = json.loads(QUOTA_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded.get("date_utc") == today:
                state["used_units"] = max(0, int(loaded.get("used_units", 0)))
        except (OSError, ValueError, TypeError):
            pass
        remaining = DAILY_BUDGET_UNITS - state["used_units"]
        if units > remaining:
            raise GMGNError(
                "Batas aman lokal GMGN untuk hari UTC ini sudah tercapai. "
                "Tunggu reset harian atau tinjau paket/kuota GMGN sebelum menaikkan batas.",
                "GMGN_LOCAL_DAILY_BUDGET", 429
            )
        state["used_units"] += units
        temporary = QUOTA_STATE_PATH.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(QUOTA_STATE_PATH)
        return {"date_utc": today, "used_units": state["used_units"],
                "limit_units": DAILY_BUDGET_UNITS,
                "remaining_units": DAILY_BUDGET_UNITS - state["used_units"]}


def get_monitor(chain: str, category: str, period: str, window: str) -> dict:
    budget = reserve_daily_budget(4)
    now = int(time.time())
    trades = smartmoney_trades(chain, category)
    stats_error = None
    wallet_addresses = list(dict.fromkeys(trade["wallet"] for trade in trades))[:40]
    try:
        stats = query_wallet_stats(chain, wallet_addresses, period)
    except GMGNError as exc:
        stats = {}
        stats_error = {"code": exc.code, "message": str(exc)}
    wallets = build_wallets(trades, stats, period)
    token_rows = aggregate_tokens(trades, now, WINDOWS[window])
    clusters = cluster_signals(trades, now)
    funding_clusters = shared_funder_clusters(wallets)
    summary = summarise_window(trades, now, WINDOWS[window])
    recent = sorted(
        [
            trade for trade in trades
            if trade.get("timestamp") is not None
            and now - WINDOWS[window] <= trade["timestamp"] <= now
        ],
        key=lambda item: item["timestamp"],
        reverse=True,
    )[:100]
    result = {
        "source": "GMGN official CLI/OpenAPI",
        "read_only": True,
        "chain": chain,
        "category": category,
        "period": period,
        "window": window,
        "window_seconds": WINDOWS[window],
        "updated_at": now,
        "local_quota_guard": budget,
        "coverage": {
            "trade_records_returned": len(trades),
            "wallet_profiles_enriched": len(stats),
            "wallet_profile_cap": 40,
            "note": "Flows are derived from the returned GMGN trade sample and selected window; missing USD amounts are not treated as zero. This is not a complete chain-wide ledger.",
        },
        "summary": {
            **summary,
            "strong_clusters": len(clusters),
            "shared_funding_clusters": len(funding_clusters),
        },
        "wallets": wallets,
        "tokens": token_rows,
        "clusters": clusters,
        "shared_funder_clusters": funding_clusters,
        "activity": recent,
        "stats_error": stats_error,
    }
    try:
        result["database"] = OBSERVATION_STORE.record_snapshot(
            chain, category, period, window, now, trades, wallets, token_rows
        )
        result["database"]["summary"] = OBSERVATION_STORE.summary(chain)
    except Exception:
        result["database"] = {"ok": False, "error": "IZI local observation database could not save this snapshot."}
    return result


def ensure_cli_configured() -> None:
    if not shutil.which(CLI):
        raise GMGNError("GMGN CLI belum terpasang.", "GMGN_CLI_MISSING", 503)
    try:
        check = subprocess.run(
            [CLI, "config", "--check"],
            capture_output=True, text=True, timeout=8, check=False, shell=False,
            env=query_only_environment(),
        )
    except (OSError, subprocess.TimeoutExpired):
        raise GMGNError("GMGN CLI tidak dapat memverifikasi konfigurasi lokal.", "GMGN_CONFIG_CHECK_FAILED", 503)
    if check.returncode != 0:
        raise GMGNError(
            "GMGN belum dikonfigurasi. Jalankan gmgn-cli config --apply di terminal lokal; jangan kirim API Key ke chat.",
            "GMGN_NOT_CONFIGURED", 503,
        )


def sync_wallet_activity_page(chain: str, wallet: str, restart_sample: bool = False) -> dict:
    wallet = validate_chain_address(chain, wallet)
    ensure_cli_configured()
    state = OBSERVATION_STORE.activity_sync_state(chain, wallet)

    if not restart_sample:
        if int(state.get("pages_read", 0)) >= ACTIVITY_MAX_PAGES_PER_SCAN:
            raise GMGNError("Batas sampel activity tiga halaman (maksimum 300 baris) telah tercapai; mulai sampel baru untuk lanjut memantau.", "ACTIVITY_SAMPLE_CAP", 409)
        if int(state.get("pages_read", 0)) > 0 and not state.get("has_more"):
            raise GMGNError("Sampel activity saat ini sudah mencapai halaman terakhir; mulai sampel baru untuk mengambil snapshot terbaru.", "ACTIVITY_SYNC_COMPLETE", 409)

    # Validate the stored opaque cursor before reserving quota. One explicit
    # user click still requests exactly one provider page. Restarting a sample
    # keeps old events but deliberately begins from the first page.
    cursor = None if restart_sample else state.get("next_cursor")
    command = activity_command(chain, wallet, cursor=cursor, limit=100)

    # Reserve weight 3 immediately before the provider call. A failed request
    # consumes the reservation to prevent automated retry storms.
    budget = reserve_daily_budget(3)
    if restart_sample:
        OBSERVATION_STORE.restart_activity_sample(chain, wallet, int(time.time()))
    payload = cli_json(command)
    parsed = parse_activity_page(payload, chain, wallet)
    observed_at = int(time.time())
    sync = OBSERVATION_STORE.record_activity_page(
        chain, wallet, observed_at, parsed["events"], parsed["next_cursor"],
        parsed["rows_returned"], parsed["rows_rejected"], cursor,
    )
    result = OBSERVATION_STORE.wallet_activity_history(chain, wallet, 300)
    result["page"] = {
        "rows_returned": parsed["rows_returned"],
        "rows_rejected": parsed["rows_rejected"],
        "events_normalised": len(parsed["events"]),
        "local_quota_guard": budget,
        "sync_state": sync,
    }
    return result


def inspect_token_base(chain: str, address: str) -> dict:
    address = validate_chain_address(chain, address)
    ensure_cli_configured()
    # token info/security/pool are each weight 1. Reserve all 3 units atomically
    # before any of the three provider calls is made.
    budget = reserve_daily_budget(3)
    info = cli_json(["token", "info", "--chain", chain, "--address", address, "--raw"])
    security = cli_json(["token", "security", "--chain", chain, "--address", address, "--raw"])
    pool = cli_json(["token", "pool", "--chain", chain, "--address", address, "--raw"])
    dossier = normalise_token_dossier(info, security, pool, {"list": []})
    dossier["provider_raw"] = {
        "info": info.get("data", info) if isinstance(info, dict) else info,
        "security": security.get("data", security) if isinstance(security, dict) else security,
        "pool": pool.get("data", pool) if isinstance(pool, dict) else pool,
        "holders": {"list": []},
    }
    dossier["observation_scope"] = "TOKEN_INFO_SECURITY_POOL; HOLDERS_NOT_YET_FETCHED"
    observed_at = int(time.time())
    OBSERVATION_STORE.record_token_intelligence(chain, address, observed_at, dossier)
    dossier["observed_at"] = observed_at
    dossier["local_quota_guard"] = budget
    return dossier


def inspect_token_creator_history(chain: str, address: str) -> dict:
    address = validate_chain_address(chain, address)
    ensure_cli_configured()
    history = OBSERVATION_STORE.token_intelligence_history(chain, address, 1)
    if not history:
        raise GMGNError(
            "Inspect token info terlebih dahulu agar alamat creator tersedia.",
            "TOKEN_INFO_REQUIRED", 409,
        )
    dossier = history[0]["dossier"]
    creator = str(dossier.get("creator_address") or "").strip()
    if not creator:
        raise GMGNError(
            "GMGN tidak mengembalikan creator address untuk token ini.",
            "CREATOR_ADDRESS_UNAVAILABLE", 409,
        )
    creator = validate_chain_address(chain, creator)
    # Official portfolio created-tokens route weight is 2. Reserve before
    # the provider call; no loop or wallet fan-out is permitted here.
    budget = reserve_daily_budget(2)
    payload = cli_json(created_tokens_command(chain, creator))
    creator_history = parse_created_tokens(payload)
    dossier["creator_history"] = creator_history
    dossier["creator_history_wallet"] = creator
    dossier["creator_history_observed_at"] = int(time.time())
    dossier["creator_history_quota_guard"] = budget
    OBSERVATION_STORE.record_token_intelligence(
        chain, address, dossier["creator_history_observed_at"], dossier
    )
    dossier["observed_at"] = dossier["creator_history_observed_at"]
    return dossier


def inspect_token_holders(chain: str, address: str) -> dict:
    address = validate_chain_address(chain, address)
    ensure_cli_configured()
    # GMGN documents token holders at route weight 5. The default local budget
    # is 4, so this operation is deliberately blocked unless the user has
    # explicitly set a compatible local ceiling and unused budget remains.
    budget = reserve_daily_budget(5)
    payload = cli_json(["token", "holders", "--chain", chain, "--address", address,
                        "--limit", "100", "--raw"])
    history = OBSERVATION_STORE.token_intelligence_history(chain, address, 1)
    prior = history[0]["dossier"] if history else {}
    raw = prior.get("provider_raw") if isinstance(prior.get("provider_raw"), dict) else {}
    info = raw.get("info") or {}
    security = raw.get("security") or {}
    pool = raw.get("pool") or {}
    dossier = normalise_token_dossier(info, security, pool, payload)
    dossier["provider_raw"] = {
        "info": info, "security": security, "pool": pool,
        "holders": payload.get("data", payload) if isinstance(payload, dict) else payload,
    }
    dossier["observation_scope"] = "TOKEN_INFO_SECURITY_POOL_AND_TOP_HOLDER_SAMPLE"
    observed_at = int(time.time())
    OBSERVATION_STORE.record_token_intelligence(chain, address, observed_at, dossier)
    dossier["observed_at"] = observed_at
    dossier["local_quota_guard"] = budget
    return dossier


def cached_monitor(chain: str, category: str, period: str, window: str) -> dict:
    key = f"{chain}:{category}:{period}:{window}"
    now = time.time()
    cached = CACHE.get(key)
    if cached and now - cached[0] < CACHE_TTL:
        response = dict(cached[1])
        response["cached"] = True
        return response
    response = get_monitor(chain, category, period, window)
    response["cached"] = False
    CACHE[key] = (now, response)
    return response


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, fmt, *args):
        # Keep wallet/token query parameters out of local access logs.
        super().log_message("%s %s", self.command, urlparse(self.path).path)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        super().end_headers()

    def send_json(self, data: dict, status: int = 200):
        body = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        if not allow_local_api_request(self.headers, self.server.server_port, require_origin=True):
            return self.send_json({"error": "Permintaan API lintas-origin atau Host tidak diizinkan."}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.send_json({"error": "Content-Type harus application/json."}, 415)
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_json({"error": "Content-Length tidak valid."}, 400)
        if content_length < 1 or content_length > 8192:
            return self.send_json({"error": "Ukuran request tidak valid."}, 413)
        try:
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self.send_json({"error": "Body harus berupa JSON yang valid."}, 400)
        if not isinstance(body, dict):
            return self.send_json({"error": "Body request tidak valid."}, 400)

        chain = str(body.get("chain") or "sol").lower()
        if chain not in CHAINS:
            return self.send_json({"error": "Chain tidak valid."}, 400)

        try:
            if parsed.path == "/api/history/wallet/activity/sync":
                try:
                    wallet = validate_chain_address(chain, str(body.get("wallet") or ""))
                except ValueError:
                    return self.send_json({"error": "Format alamat wallet tidak cocok dengan chain."}, 400)
                restart_sample = body.get("restart_sample", False)
                if not isinstance(restart_sample, bool):
                    return self.send_json({"error": "restart_sample must be boolean."}, 400)
                return self.send_json(sync_wallet_activity_page(chain, wallet, restart_sample))

            if parsed.path == "/api/history/token/inspect":
                try:
                    address = validate_chain_address(chain, str(body.get("address") or ""))
                except ValueError:
                    return self.send_json({"error": "Format alamat token tidak cocok dengan chain."}, 400)
                return self.send_json(inspect_token_base(chain, address))

            if parsed.path == "/api/history/token/creator-history":
                try:
                    address = validate_chain_address(chain, str(body.get("address") or ""))
                except ValueError:
                    return self.send_json({"error": "Format alamat token tidak cocok dengan chain."}, 400)
                return self.send_json(inspect_token_creator_history(chain, address))

            if parsed.path == "/api/history/token/holders":
                try:
                    address = validate_chain_address(chain, str(body.get("address") or ""))
                except ValueError:
                    return self.send_json({"error": "Format alamat token tidak cocok dengan chain."}, 400)
                return self.send_json(inspect_token_holders(chain, address))

            return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        except GMGNError as exc:
            return self.send_json({"error": str(exc), "code": exc.code, "read_only": True}, exc.status)
        except ValueError as exc:
            return self.send_json({"error": str(exc), "code": "INVALID_REQUEST"}, 409)
        except Exception:
            return self.send_json({"error": "Kesalahan internal saat membaca data GMGN.", "code": "INTERNAL_ERROR"}, 500)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/") and not allow_local_api_request(
            self.headers, self.server.server_port, require_origin=False
        ):
            return self.send_json({"error": "Permintaan API lintas-origin atau Host tidak diizinkan."}, 403)
        if parsed.path == "/api/health":
            configured = False
            cli_available = shutil.which(CLI) is not None
            if cli_available:
                try:
                    check = subprocess.run(
                        [CLI, "config", "--check"], capture_output=True, text=True,
                        timeout=8, check=False, shell=False, env=query_only_environment(),
                    )
                    configured = check.returncode == 0
                except (OSError, subprocess.TimeoutExpired):
                    configured = False
            return self.send_json({
                "ok": True,
                "read_only": True,
                "cli_available": cli_available,
                "gmgn_configured": configured,
                "private_key_required": False,
                "message": "Query-only access uses GMGN API Key. No private key or trading permission is required."
            })

        if parsed.path == "/api/history/summary":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            if chain not in CHAINS:
                return self.send_json({"error": "Chain tidak valid."}, 400)
            return self.send_json(OBSERVATION_STORE.summary(chain))

        if parsed.path == "/api/history/wallet/activity":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            wallet = query.get("wallet", [""])[0].strip()
            if chain not in CHAINS:
                return self.send_json({"error": "Chain tidak valid."}, 400)
            try:
                wallet = validate_chain_address(chain, wallet)
            except ValueError:
                return self.send_json({"error": "Format alamat wallet tidak cocok dengan chain."}, 400)
            try:
                limit = max(1, min(300, int(query.get("limit", ["300"])[0])))
            except ValueError:
                return self.send_json({"error": "Limit tidak valid."}, 400)
            return self.send_json(OBSERVATION_STORE.wallet_activity_history(chain, wallet, limit))

        if parsed.path == "/api/history/token/intelligence":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            address = query.get("address", [""])[0].strip()
            if chain not in CHAINS:
                return self.send_json({"error": "Chain tidak valid."}, 400)
            try:
                address = validate_chain_address(chain, address)
            except ValueError:
                return self.send_json({"error": "Format alamat token tidak cocok dengan chain."}, 400)
            return self.send_json({
                "chain": chain,
                "address": address,
                "observations": OBSERVATION_STORE.token_intelligence_history(chain, address, 10),
            })

        if parsed.path == "/api/history/wallet":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            wallet = query.get("wallet", [""])[0].strip()
            if chain not in CHAINS:
                return self.send_json({"error": "Chain tidak valid."}, 400)
            try:
                wallet = validate_chain_address(chain, wallet)
            except ValueError:
                return self.send_json({"error": "Format alamat wallet tidak cocok dengan chain."}, 400)
            try:
                limit = max(1, min(100, int(query.get("limit", ["30"])[0])))
            except ValueError:
                return self.send_json({"error": "Limit tidak valid."}, 400)
            return self.send_json({"chain": chain, "wallet": wallet,
                "observations": OBSERVATION_STORE.wallet_history(chain, wallet, limit)})

        if parsed.path == "/api/history/token":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            address = query.get("address", [""])[0].strip()
            if chain not in CHAINS:
                return self.send_json({"error": "Chain tidak valid."}, 400)
            try:
                address = validate_chain_address(chain, address)
            except ValueError:
                return self.send_json({"error": "Format alamat token tidak cocok dengan chain."}, 400)
            try:
                limit = max(1, min(100, int(query.get("limit", ["30"])[0])))
            except ValueError:
                return self.send_json({"error": "Limit tidak valid."}, 400)
            return self.send_json({"chain": chain, "address": address,
                "observations": OBSERVATION_STORE.token_history(chain, address, limit)})

        if parsed.path == "/api/history/accumulation":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            category = query.get("category", ["smartdegen"])[0].lower()
            if chain not in CHAINS or category not in CATEGORIES:
                return self.send_json({"error": "Filter tidak valid."}, 400)
            return self.send_json({"chain": chain, "category": category, "lookback_days": 7,
                "candidates": OBSERVATION_STORE.accumulation_candidates(chain, category, 7),
                "basis": "Persisted GMGN feed observations only; no complete on-chain coverage."})

        if parsed.path == "/api/monitor":
            query = parse_qs(parsed.query)
            chain = query.get("chain", ["sol"])[0].lower()
            category = query.get("category", ["smartdegen"])[0].lower()
            period = query.get("period", ["7d"])[0].lower()
            window = query.get("window", ["1h"])[0].lower()
            if chain not in CHAINS or category not in CATEGORIES or period not in PERIODS or window not in WINDOWS:
                return self.send_json({"error": "Parameter tidak valid."}, 400)
            try:
                return self.send_json(cached_monitor(chain, category, period, window))
            except GMGNError as exc:
                return self.send_json({"error": str(exc), "code": exc.code, "read_only": True}, exc.status)
            except Exception:
                return self.send_json({"error": "Kesalahan internal saat membaca data GMGN.", "code": "INTERNAL_ERROR"}, 500)

        if parsed.path.startswith("/api/"):
            return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()


def _database_passphrase(database_path: str) -> str:
    path = Path(database_path).expanduser()
    is_existing = path.exists() and path.stat().st_size > 0
    is_legacy_plaintext = False
    if is_existing:
        try:
            with path.open("rb") as handle:
                is_legacy_plaintext = handle.read(16) == b"SQLite format 3\x00"
        except OSError:
            raise RuntimeError("Local observation database cannot be inspected.") from None

    if not sys.stdin.isatty():
        raise RuntimeError(
            "Encrypted database requires an interactive terminal. "
            "Start the screener in a local terminal; do not put its passphrase in an environment variable."
        )

    if is_existing and not is_legacy_plaintext:
        passphrase = getpass.getpass("Enter IZI database passphrase (input hidden): ")
        if len(passphrase) < ObservationStore.MIN_PASSPHRASE_LENGTH:
            raise RuntimeError("Database passphrase is too short; minimum is 20 characters.")
        return passphrase

    if is_legacy_plaintext:
        print("Existing plaintext database detected. It will be migrated to encrypted SQLCipher storage.")
        first_prompt = "Create a new IZI database passphrase (20+ characters, hidden): "
        confirm_prompt = "Confirm new IZI database passphrase (hidden): "
    else:
        first_prompt = "Create IZI database passphrase (20+ characters, hidden): "
        confirm_prompt = "Confirm IZI database passphrase (hidden): "

    passphrase = getpass.getpass(first_prompt)
    confirmation = getpass.getpass(confirm_prompt)
    if len(passphrase) < ObservationStore.MIN_PASSPHRASE_LENGTH:
        raise RuntimeError("Database passphrase is too short; minimum is 20 characters.")
    if not hmac.compare_digest(passphrase, confirmation):
        raise RuntimeError("Database passphrases do not match; no database was opened or changed.")
    return passphrase


def main():
    global OBSERVATION_STORE
    host = validate_loopback_bind_host(os.environ.get("IZI_GMGN_HOST", "127.0.0.1"))
    port = int(os.environ.get("IZI_GMGN_PORT", "8787"))
    if not 1024 <= port <= 65535:
        raise ValueError("IZI_GMGN_PORT must be between 1024 and 65535")

    passphrase = _database_passphrase(OBSERVATION_DB_PATH)
    try:
        OBSERVATION_STORE = ObservationStore(OBSERVATION_DB_PATH, passphrase=passphrase)
    except ObservationStoreError:
        raise RuntimeError(
            "Encrypted observation database could not be opened or migrated. "
            "Check the passphrase and ensure no other IZI process is using this database."
        ) from None
    finally:
        # The store retains the passphrase in-process to open each encrypted
        # connection. Do not print it or place it in the child process environment.
        del passphrase

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"IZI Smart Wallet Radar: http://{host}:{port}")
    print("Read-only mode. No swap, copy-trade or wallet-signing routes are exposed.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
