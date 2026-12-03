"""Zero-cost local market-data collector. Public endpoints only; no trading path."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Iterable

from izi_bybit_market import BybitMarketConfig, BybitPublicMarketDataClient, MarketTicker

MIN_INTERVAL_SECONDS = 60
DEFAULT_INTERVAL_SECONDS = 300


def open_database(path: str | Path) -> sqlite3.Connection:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(target)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS market_ticker_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            captured_at_utc TEXT NOT NULL,
            symbol TEXT NOT NULL,
            last_price TEXT NOT NULL,
            turnover_24h TEXT NOT NULL,
            volume_24h TEXT NOT NULL,
            price_change_24h_pct TEXT NOT NULL,
            funding_rate TEXT,
            open_interest_value TEXT,
            bid_price TEXT,
            ask_price TEXT,
            next_funding_time_ms INTEGER
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_market_ticker_symbol_time "
        "ON market_ticker_snapshots(symbol, captured_at_utc)"
    )
    connection.commit()
    return connection


def save_snapshot(
    connection: sqlite3.Connection,
    tickers: Iterable[MarketTicker],
    *,
    captured_at_utc: str | None = None,
) -> int:
    timestamp = captured_at_utc or datetime.now(timezone.utc).isoformat()
    rows = [
        (
            timestamp,
            ticker.symbol,
            str(ticker.last_price),
            str(ticker.turnover_24h),
            str(ticker.volume_24h),
            str(ticker.price_change_24h_pct),
            str(ticker.funding_rate) if ticker.funding_rate is not None else None,
            str(ticker.open_interest_value) if ticker.open_interest_value is not None else None,
            str(ticker.bid_price) if ticker.bid_price is not None else None,
            str(ticker.ask_price) if ticker.ask_price is not None else None,
            ticker.next_funding_time_ms,
        )
        for ticker in tickers
    ]
    if not rows:
        raise RuntimeError("Bybit returned no eligible USDT linear tickers; nothing saved")
    connection.executemany(
        """
        INSERT INTO market_ticker_snapshots (
            captured_at_utc, symbol, last_price, turnover_24h, volume_24h,
            price_change_24h_pct, funding_rate, open_interest_value,
            bid_price, ask_price, next_funding_time_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    connection.commit()
    return len(rows)


def collect_once(client: BybitPublicMarketDataClient, database_path: str | Path) -> int:
    tickers = client.get_linear_tickers()
    with closing(open_database(database_path)) as connection:
        return save_snapshot(connection, tickers)


def build_public_client() -> BybitPublicMarketDataClient:
    # Indonesia's public API hostname is the default; override only after
    # confirming the correct regional host in the user's official Bybit docs.
    domain = os.environ.get("BYBIT_DOMAIN", "bybit").strip()
    tld = os.environ.get("BYBIT_TLD", "id").strip()
    if not domain or not tld:
        raise ValueError("BYBIT_DOMAIN and BYBIT_TLD must not be empty")
    config = BybitMarketConfig(
        testnet=False,
        domain=domain,
        tld=tld,
        timeout_seconds=10,
    )
    return BybitPublicMarketDataClient.from_config(config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect public Bybit USDT perpetual ticker snapshots to local SQLite."
    )
    parser.add_argument("--db", default="data/izi-market.sqlite3")
    parser.add_argument("--interval-seconds", type=int, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--once", action="store_true", help="collect one snapshot and exit")
    args = parser.parse_args(argv)

    if not args.once and args.interval_seconds < MIN_INTERVAL_SECONDS:
        parser.error(f"--interval-seconds must be at least {MIN_INTERVAL_SECONDS}")
    if args.interval_seconds < MIN_INTERVAL_SECONDS:
        parser.error(f"--interval-seconds must be at least {MIN_INTERVAL_SECONDS}")

    try:
        client = build_public_client()
        while True:
            count = collect_once(client, args.db)
            now = datetime.now(timezone.utc).isoformat()
            print(f"{now} saved {count} public USDT perpetual tickers to {args.db}", flush=True)
            if args.once:
                return 0
            time.sleep(args.interval_seconds)
    except KeyboardInterrupt:
        print("Stopped cleanly; no trading actions were available.", file=sys.stderr)
        return 0
    except Exception as exc:
        print(f"PROJECT IZI collector stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
