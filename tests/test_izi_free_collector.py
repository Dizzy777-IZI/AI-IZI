from contextlib import closing
import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from izi_bybit_market import MarketTicker
from izi_runtime.free_collector import MIN_INTERVAL_SECONDS, collect_once, open_database, save_snapshot


class FakePublicClient:
    def get_linear_tickers(self):
        return [FreeCollectorTests().ticker()]


class FreeCollectorTests(unittest.TestCase):
    def ticker(self, symbol="BTCUSDT"):
        return MarketTicker(
            symbol=symbol,
            last_price=Decimal("90000"),
            turnover_24h=Decimal("123456"),
            volume_24h=Decimal("1.25"),
            price_change_24h_pct=Decimal("1.5"),
            funding_rate=Decimal("0.0001"),
            open_interest_value=Decimal("500000"),
            bid_price=Decimal("89999"),
            ask_price=Decimal("90001"),
            next_funding_time_ms=1800000000000,
        )

    def test_creates_local_database_and_saves_public_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "nested" / "market.sqlite3"
            with closing(open_database(db)) as connection:
                count = save_snapshot(
                    connection,
                    [self.ticker(), self.ticker("ETHUSDT")],
                    captured_at_utc="2026-12-03T00:00:00+00:00",
                )
                self.assertEqual(count, 2)
                rows = connection.execute(
                    "SELECT symbol, last_price, funding_rate "
                    "FROM market_ticker_snapshots ORDER BY symbol"
                ).fetchall()
            self.assertEqual(rows, [
                ("BTCUSDT", "90000", "0.0001"),
                ("ETHUSDT", "90000", "0.0001"),
            ])

    def test_collect_once_persists_public_client_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "market.sqlite3"
            self.assertEqual(collect_once(FakePublicClient(), db), 1)
            with closing(sqlite3.connect(db)) as connection:
                count = connection.execute(
                    "SELECT COUNT(*) FROM market_ticker_snapshots"
                ).fetchone()[0]
            self.assertEqual(count, 1)

    def test_rejects_empty_snapshot_instead_of_faking_data(self):
        with tempfile.TemporaryDirectory() as folder:
            with closing(open_database(Path(folder) / "market.sqlite3")) as connection:
                with self.assertRaises(RuntimeError):
                    save_snapshot(connection, [])

    def test_minimum_poll_interval_is_at_least_one_minute(self):
        self.assertGreaterEqual(MIN_INTERVAL_SECONDS, 60)

    def test_database_uses_wal_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            with closing(open_database(Path(folder) / "market.sqlite3")) as connection:
                mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(mode.lower(), "wal")


if __name__ == "__main__":
    unittest.main()
