"""Pure, defensive analysis helpers for GMGN wallet activity and token dossiers.

No API calls are made here. The caller owns explicit quota reservation before any
provider request. Missing fields remain unknown; partial provider samples are
never promoted to complete chain-wide history.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any


ACTIVITY_PAGE_LIMIT = 100
ACTIVITY_MAX_PAGES_PER_SCAN = 3

_SOLANA_ADDRESS = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
SUPPORTED_CHAINS = {"sol", "bsc", "base", "eth"}


def validate_chain_address(chain: str, address: str) -> str:
    """Validate public wallet/token address syntax before passing it to a CLI.

    This is a format/argument-safety check, not proof that the address exists.
    """
    selected_chain = str(chain or "").strip().lower()
    value = str(address or "").strip()
    if selected_chain not in SUPPORTED_CHAINS:
        raise ValueError("unsupported chain")
    valid = (
        bool(_SOLANA_ADDRESS.fullmatch(value))
        if selected_chain == "sol"
        else bool(_EVM_ADDRESS.fullmatch(value))
    )
    if not valid:
        raise ValueError("address format does not match selected chain")
    return value


def decimal_value(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def finite_float(value: Decimal | None) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (OverflowError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def timestamp_seconds(value: Any) -> int | None:
    parsed = decimal_value(value)
    if parsed is None:
        return None
    if parsed > Decimal("10000000000"):
        parsed /= Decimal(1000)
    try:
        return int(parsed)
    except (ValueError, OverflowError):
        return None


def unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def activity_command(chain: str, wallet: str, cursor: str | None = None,
                     limit: int = ACTIVITY_PAGE_LIMIT) -> list[str]:
    wallet = validate_chain_address(chain, wallet)
    safe_limit = max(1, min(int(limit), ACTIVITY_PAGE_LIMIT))
    command = ["portfolio", "activity", "--chain", chain, "--wallet", wallet,
               "--limit", str(safe_limit), "--raw"]
    if cursor:
        if (
            len(cursor) > 1024
            or cursor.startswith("-")
            or any(ord(char) <= 32 or ord(char) == 127 for char in cursor)
        ):
            raise ValueError("cursor is invalid")
        command.extend(["--cursor", cursor])
    return command


def normalise_activity_event(item: dict, chain: str, wallet: str) -> dict | None:
    token = item.get("token") or {}
    if not isinstance(token, dict):
        token = {}
    raw_type = str(item.get("event_type") or item.get("type") or "").strip()
    kind = raw_type.lower().replace("-", "").replace("_", "")
    event_type = {
        "buy": "buy",
        "sell": "sell",
        "transferin": "transfer_in",
        "transferout": "transfer_out",
        "add": "add",
        "remove": "remove",
    }.get(kind, "unknown")
    token_address = token.get("address") or token.get("token_address")
    timestamp = timestamp_seconds(item.get("timestamp"))
    tx_hash = item.get("tx_hash") or ""
    if not token_address or timestamp is None:
        return None
    return {
        "chain": chain,
        "wallet": wallet,
        "token_address": str(token_address),
        "symbol": str(token.get("symbol") or "UNKNOWN"),
        "event_type": event_type,
        "raw_event_type": raw_type,
        "token_amount": decimal_value(item.get("token_amount")),
        "cost_usd": decimal_value(item.get("cost_usd")),
        "buy_cost_usd": decimal_value(item.get("buy_cost_usd")),
        "gas_usd": decimal_value(item.get("gas_usd")),
        "price_usd": decimal_value(item.get("price_usd")),
        "timestamp": timestamp,
        "tx_hash": str(tx_hash),
        "is_trade": event_type in {"buy", "sell"},
    }


def parse_activity_page(payload: Any, chain: str, wallet: str) -> dict:
    value = unwrap(payload)
    if not isinstance(value, dict) or not isinstance(value.get("activities"), list):
        raise ValueError("portfolio activity response must contain an activities array")
    events = []
    rejected_rows = 0
    for item in value["activities"]:
        if not isinstance(item, dict):
            rejected_rows += 1
            continue
        normalised = normalise_activity_event(item, chain, wallet)
        if normalised is None:
            rejected_rows += 1
            continue
        events.append(normalised)
    next_cursor = value.get("next")
    if next_cursor in (None, "", False):
        next_cursor = None
    else:
        next_cursor = str(next_cursor)
        if len(next_cursor) > 1024:
            raise ValueError("activity cursor is too long")
    return {
        "events": events,
        "next_cursor": next_cursor,
        "rows_returned": len(value["activities"]),
        "rows_rejected": rejected_rows,
    }


def daily_realized_pnl(events: list[dict]) -> dict:
    """Compute dated gross realized P&L from sell proceeds minus GMGN sell cost basis.

    Transfers are excluded. Gas is reported separately because the activity
    reference does not guarantee that buy-side and sell-side fee allocation is
    complete enough to call the resulting figure net P&L.
    """
    grouped: dict[str, dict] = defaultdict(lambda: {
        "buy_events": 0, "sell_events": 0, "transfer_events": 0, "other_events": 0,
        "known_gross_pnl": Decimal(0), "incomplete_sell_events": 0,
        "known_sell_gas": Decimal(0), "missing_sell_gas_events": 0,
        "token_count": set(),
    })
    for event in events:
        ts = timestamp_seconds(event.get("timestamp", event.get("upstream_timestamp")))
        if ts is None:
            continue
        day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
        row = grouped[day]
        event_type = str(event.get("event_type") or "unknown").lower()
        if event_type == "buy":
            row["buy_events"] += 1
        elif event_type == "sell":
            row["sell_events"] += 1
            proceeds = decimal_value(event.get("cost_usd"))
            basis = decimal_value(event.get("buy_cost_usd"))
            if proceeds is None or basis is None:
                row["incomplete_sell_events"] += 1
            else:
                row["known_gross_pnl"] += proceeds - basis
            gas = decimal_value(event.get("gas_usd"))
            if gas is None:
                row["missing_sell_gas_events"] += 1
            else:
                row["known_sell_gas"] += gas
        elif event_type in {"transfer_in", "transfer_out"}:
            row["transfer_events"] += 1
        else:
            row["other_events"] += 1
        token_address = event.get("token_address")
        if token_address:
            row["token_count"].add(str(token_address))

    daily = []
    cumulative = Decimal(0)
    cumulative_complete = True
    for day in sorted(grouped):
        row = grouped[day]
        known_gross_float = finite_float(row["known_gross_pnl"])
        numeric_range_error = known_gross_float is None
        pnl_complete = row["incomplete_sell_events"] == 0 and not numeric_range_error
        gross_pnl = row["known_gross_pnl"] if pnl_complete else None
        gross_float = finite_float(gross_pnl)
        if gross_float is not None and cumulative_complete:
            cumulative += gross_pnl
            cumulative_value = finite_float(cumulative)
            if cumulative_value is None:
                cumulative_complete = False
        else:
            cumulative_complete = False
            cumulative_value = None
        fees_complete = row["missing_sell_gas_events"] == 0
        daily.append({
            "date_utc": day,
            "buy_events": row["buy_events"],
            "sell_events": row["sell_events"],
            "transfer_events_excluded": row["transfer_events"],
            "other_events_excluded": row["other_events"],
            "gross_realized_pnl_usd": gross_float,
            "known_gross_realized_pnl_usd": known_gross_float,
            "incomplete_sell_events": row["incomplete_sell_events"],
            "numeric_range_error": numeric_range_error,
            "gas_usd_on_sell_events": finite_float(row["known_sell_gas"]) if fees_complete else None,
            "missing_sell_gas_events": row["missing_sell_gas_events"],
            "cumulative_gross_realized_pnl_usd": cumulative_value,
            "cumulative_complete": cumulative_complete,
            "distinct_tokens": len(row["token_count"]),
            "coverage": (
                "INCOMPLETE_NUMERIC_RANGE" if numeric_range_error
                else "COMPLETE_FOR_RETURNED_SELL_EVENTS" if pnl_complete
                else "INCOMPLETE"
            ),
        })
    total_decimal = (
        sum((decimal_value(item["gross_realized_pnl_usd"]) for item in daily), Decimal(0))
        if daily and all(item["gross_realized_pnl_usd"] is not None for item in daily)
        else None
    )
    return {
        "days": daily,
        "gross_realized_pnl_total_usd": finite_float(total_decimal),
        "sell_events": sum(item["sell_events"] for item in daily),
        "transfer_events_excluded": sum(item["transfer_events_excluded"] for item in daily),
        "incomplete_sell_events": sum(item["incomplete_sell_events"] for item in daily),
        "coverage_note": (
            "Reconstructed from returned activity sell rows only. Gross realized P&L is cost_usd - "
            "buy_cost_usd. Transfers are excluded. This is not net P&L, not an equity curve, and "
            "not complete beyond the paginated sample received from GMGN."
        ),
    }


def _nested(mapping: Any, *keys: str) -> dict:
    current = mapping if isinstance(mapping, dict) else {}
    for key in keys:
        current = current.get(key) if isinstance(current, dict) else None
    return current if isinstance(current, dict) else {}


def normalise_token_dossier(info_payload: Any, security_payload: Any,
                            pool_payload: Any, holders_payload: Any) -> dict:
    info = unwrap(info_payload)
    security = unwrap(security_payload)
    pool = unwrap(pool_payload)
    holders_root = unwrap(holders_payload)
    if not isinstance(info, dict):
        info = {}
    if not isinstance(security, dict):
        security = {}
    if not isinstance(pool, dict):
        pool = {}
    holder_rows = holders_root.get("list", []) if isinstance(holders_root, dict) else []
    if not isinstance(holder_rows, list):
        holder_rows = []

    price = info.get("price") if isinstance(info.get("price"), dict) else {}
    info_pool = _nested(info, "pool")
    dev = _nested(info, "dev")
    stat = _nested(info, "stat")
    top10_security = security.get("top_10_holder_rate")
    if top10_security is None:
        top10_security = stat.get("top_10_holder_rate")
    top10_security = decimal_value(top10_security)
    current_price = decimal_value(price.get("price"))
    circulating_supply = decimal_value(info.get("circulating_supply"))
    derived_current_market_cap = (
        current_price * circulating_supply
        if current_price is not None and circulating_supply is not None
        else None
    )

    holders = []
    for row in holder_rows:
        if not isinstance(row, dict):
            continue
        pct = decimal_value(row.get("amount_percentage"))
        addr_type = row.get("addr_type")
        try:
            addr_type = int(addr_type) if addr_type is not None else None
        except (TypeError, ValueError):
            addr_type = None
        holders.append({
            "address": str(row.get("address") or ""),
            "addr_type": addr_type,
            "exchange": row.get("exchange"),
            "amount_percentage": pct,
            "usd_value": decimal_value(row.get("usd_value")),
            "is_new": row.get("is_new") if isinstance(row.get("is_new"), bool) else None,
            "is_suspicious": row.get("is_suspicious") if isinstance(row.get("is_suspicious"), bool) else None,
            "transfer_in": row.get("transfer_in") if isinstance(row.get("transfer_in"), bool) else None,
        })

    regular = [row for row in holders if row["addr_type"] == 0 and row["address"]]
    unclassified_holder_rows = sum(1 for row in holders if row["addr_type"] not in {0, 2})
    known_regular = [row for row in regular if row["amount_percentage"] is not None]
    known_regular.sort(key=lambda row: row["amount_percentage"], reverse=True)
    top10 = known_regular[:10]
    top10_value = sum((row["amount_percentage"] for row in top10), Decimal(0)) if len(top10) >= 10 else None
    top_sample_value = sum(
        (row["amount_percentage"] for row in holders if row["amount_percentage"] is not None),
        Decimal(0),
    )
    all_holder_pct_known = bool(holders) and all(row["amount_percentage"] is not None for row in holders)
    has_holder_percentages = any(row["amount_percentage"] is not None for row in holders)
    has_suspicious_flags = any(row["is_suspicious"] is not None for row in regular)

    def ratio_value(mapping: dict, key: str):
        value = decimal_value(mapping.get(key))
        return finite_float(value)

    # Zero is a meaningful risk value. Only fall back when the primary field
    # is absent/invalid, never when it is explicitly 0.
    dev_team_hold_rate = ratio_value(security, "dev_team_hold_rate")
    if dev_team_hold_rate is None:
        dev_team_hold_rate = ratio_value(stat, "dev_team_hold_rate")
    creator_hold_rate = ratio_value(security, "creator_balance_rate")
    if creator_hold_rate is None:
        creator_hold_rate = ratio_value(stat, "creator_hold_rate")

    return {
        "address": str(info.get("address") or ""),
        "symbol": str(info.get("symbol") or "UNKNOWN"),
        "name": str(info.get("name") or ""),
        "price_usd": ratio_value(price, "price"),
        "market_cap_usd": finite_float(derived_current_market_cap),
        "market_cap_source": (
            "derived_current_price_times_circulating_supply"
            if derived_current_market_cap is not None else "unavailable"
        ),
        "circulating_supply": finite_float(circulating_supply),
        "migration_market_cap_usd": ratio_value(info, "migration_market_cap"),
        "liquidity_usd": (
            ratio_value(pool, "liquidity")
            if pool.get("liquidity") is not None
            else ratio_value(info_pool, "liquidity")
            if info_pool.get("liquidity") is not None
            else ratio_value(info, "liquidity")
        ),
        "holder_count": info.get("holder_count") if info.get("holder_count") is not None else stat.get("holder_count"),
        "locked_supply_ratio": ratio_value(info, "locked_ratio"),
        "lp_burn_status": security.get("burn_status"),
        "lp_lock_status": "NOT_CONFIRMED_BY_DOCUMENTED_FIELDS",
        "top_10_holder_rate_security": finite_float(top10_security),
        "dev_team_hold_rate": dev_team_hold_rate,
        "creator_hold_rate": creator_hold_rate,
        "suspected_insider_hold_rate": ratio_value(security, "suspected_insider_hold_rate"),
        "is_honeypot": security.get("is_honeypot"),
        "open_source": security.get("open_source"),
        "owner_renounced": security.get("owner_renounced"),
        "renounced_mint": security.get("renounced_mint"),
        "renounced_freeze_account": security.get("renounced_freeze_account"),
        "buy_tax": ratio_value(security, "buy_tax"),
        "sell_tax": ratio_value(security, "sell_tax"),
        "rug_ratio": ratio_value(security, "rug_ratio"),
        "is_wash_trading": security.get("is_wash_trading"),
        "burn_status": security.get("burn_status"),
        "creator_address": dev.get("creator_address"),
        "creator_token_status": dev.get("creator_token_status") or security.get("creator_token_status"),
        "creator_open_count": dev.get("creator_open_count"),
        "creator_funder_address": dev.get("fund_from"),
        "creator_funded_at": timestamp_seconds(dev.get("fund_from_ts")),
        "main_pool_address": info.get("biggest_pool_address") or info_pool.get("pool_address") or pool.get("address"),
        "main_pool_exchange": info_pool.get("exchange") or pool.get("exchange"),
        "top_holder_rows_returned": len(holders),
        "regular_wallet_rows_returned": len(regular),
        "unclassified_holder_rows": unclassified_holder_rows,
        "top_10_available_wallets": len(top10),
        "top_10_wallet_concentration_pct": finite_float(top10_value * 100) if top10_value is not None else None,
        "top_holder_sample_supply_pct": finite_float(top_sample_value * 100) if has_holder_percentages else None,
        "top_holder_sample_percentages_complete": all_holder_pct_known,
        "sampled_suspicious_wallets": (sum(1 for row in regular if row["is_suspicious"] is True)\n                                       if has_suspicious_flags else None),
        "sampled_fresh_wallets": sum(1 for row in regular if row["is_new"] is True),
        "sampled_transfer_in_wallets": sum(1 for row in regular if row["transfer_in"] is True),
        "holder_distribution_status": "NO_DATA" if not holders else (
            "TOP_10_COMPLETE_IN_RETURNED_SAMPLE" if len(top10) == 10 else "PARTIAL_TOP_HOLDER_SAMPLE"
        ),
        "holders": [
            {
                **row,
                "amount_percentage": finite_float(row["amount_percentage"]),
                "usd_value": finite_float(row["usd_value"]),
            }
            for row in holders
        ],
    }


def shared_funder_clusters(wallet_profiles: list[dict], minimum_wallets: int = 3) -> list[dict]:
    """Detect shared funding sources; never claim that addresses share one controller."""
    groups: dict[str, set[str]] = defaultdict(set)
    for profile in wallet_profiles:
        address = str(profile.get("address") or "")
        funder = str(profile.get("funding_source_address") or "").strip()
        if address and funder and address.lower() != funder.lower():
            groups[funder].add(address)
    clusters = []
    for funder, wallets in groups.items():
        if len(wallets) >= minimum_wallets:
            clusters.append({
                "funding_source_address": funder,
                "wallet_count": len(wallets),
                "wallets": sorted(wallets),
                "interpretation": "SHARED_FUNDING_SOURCE_PATTERN_NOT_PROOF_OF_COMMON_CONTROL",
            })
    return sorted(clusters, key=lambda item: item["wallet_count"], reverse=True)


def created_tokens_command(chain: str, wallet: str) -> list[str]:
    wallet = validate_chain_address(chain, wallet)
    return [
        "portfolio", "created-tokens", "--chain", chain, "--wallet", wallet,
        "--order-by", "token_ath_mc", "--direction", "desc", "--raw",
    ]


def parse_created_tokens(payload: Any) -> dict:
    """Parse the documented bare-object/data-wrapped created-tokens envelope.

    The returned tokens array can be capped at 100; use aggregate counts for
    creator history totals, never len(tokens) as a total launch count.
    """
    value = unwrap(payload)
    if not isinstance(value, dict):
        raise ValueError("portfolio created-tokens response must be an object")
    rows = value.get("tokens")
    if not isinstance(rows, list):
        rows = []
    tokens = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        tokens.append({
            "token_address": str(row.get("token_address") or ""),
            "symbol": str(row.get("token_symbol") or row.get("symbol") or "UNKNOWN"),
            "name": str(row.get("token_name") or row.get("name") or ""),
            "is_open": row.get("is_open") if isinstance(row.get("is_open"), bool) else None,
            "pool_liquidity_usd": finite_float(decimal_value(row.get("pool_liquidity")))
                if decimal_value(row.get("pool_liquidity")) is not None else None,
            "created_at": timestamp_seconds(row.get("create_timestamp")),
            "market_cap_usd": finite_float(decimal_value(row.get("market_cap")))
                if decimal_value(row.get("market_cap")) is not None else None,
            "ath_market_cap_usd": finite_float(decimal_value(row.get("token_ath_mc")))
                if decimal_value(row.get("token_ath_mc")) is not None else None,
            "migration_state": row.get("migrate_state"),
        })
    open_count = decimal_value(value.get("open_count"))
    inner_count = decimal_value(value.get("inner_count"))
    declared_total = (
        int(open_count + inner_count)
        if open_count is not None and inner_count is not None else None
    )
    return {
        "open_count": int(open_count) if open_count is not None else None,
        "inner_count": int(inner_count) if inner_count is not None else None,
        "open_ratio": finite_float(decimal_value(value.get("open_ratio")))
            if decimal_value(value.get("open_ratio")) is not None else None,
        "declared_total_created": declared_total,
        "tokens_returned": len(tokens),
        "token_rows_may_be_truncated": bool(declared_total is not None and len(tokens) < declared_total),
        "creator_ath_info": value.get("creator_ath_info") if isinstance(value.get("creator_ath_info"), dict) else {},
        "tokens": tokens,
        "coverage_note": (
            "Creator aggregate counts are authoritative when present. The tokens array is capped at 100 "
            "and must not be treated as the total launch history."
        ),
    }
