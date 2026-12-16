"""Local SQLite persistence for PROJECT IZI's independent GMGN observations.

No network access, API secrets, wallet signing or trading is performed here.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


class ObservationStore:
    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self.initialise()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA foreign_keys=ON")
        return db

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
            return {"chain": chain, "trade_observations": int(row["n"] or 0),
                    "wallets_observed": int(row["wallets"] or 0), "tokens_observed": int(row["tokens"] or 0),
                    "refresh_runs": int(runs["n"] or 0), "first_observed_at": row["first_seen"],
                    "last_observed_at": row["last_seen"]}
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
