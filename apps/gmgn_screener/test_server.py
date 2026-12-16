import importlib.util
import unittest
import tempfile
from pathlib import Path

SERVER_PATH = Path(__file__).with_name("server.py")
SPEC = importlib.util.spec_from_file_location("izi_gmgn_server", SERVER_PATH)
SERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SERVER)


class GMGNScreenerTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000

    def trade(self, wallet, side, amount, timestamp, symbol="ALPHA", address="token-a"):
        return {
            "wallet": wallet,
            "wallet_name": "",
            "twitter": "",
            "tags": ["smart_degen"],
            "token_address": address,
            "symbol": symbol,
            "token_name": symbol,
            "token_created_at": None,
            "side": side,
            "amount_usd": amount,
            "price_usd": None,
            "timestamp": timestamp,
            "is_open_or_close": 0,
            "position_action": "OPEN_OR_ADD",
            "tx_hash": "",
            "category": "smartdegen",
        }

    def test_net_flow_is_buys_minus_sells(self):
        trades = [
            self.trade("w1", "buy", 120, self.now - 100),
            self.trade("w2", "buy", 50, self.now - 50),
            self.trade("w3", "buy", 30, self.now - 20),
            self.trade("w4", "sell", 25, self.now - 10),
            self.trade("old", "buy", 500, self.now - 7200),
        ]
        result = SERVER.aggregate_tokens(trades, self.now, 3600)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["buy_usd"], 200.0)
        self.assertEqual(result[0]["sell_usd"], 25.0)
        self.assertEqual(result[0]["net_flow_usd"], 175.0)
        self.assertEqual(result[0]["wallet_count"], 4)
        self.assertEqual(result[0]["buyer_count"], 3)
        self.assertEqual(result[0]["seller_count"], 1)
        self.assertAlmostEqual(result[0]["buy_pressure_pct"], 88.89, places=2)
        self.assertTrue(result[0]["flow_accumulation_candidate"])

    def test_accumulation_candidate_requires_three_distinct_buyers(self):
        trades = [
            self.trade("w1", "buy", 100, self.now - 100),
            self.trade("w2", "buy", 80, self.now - 80),
            self.trade("w3", "sell", 10, self.now - 60),
        ]
        result = SERVER.aggregate_tokens(trades, self.now, 3600)[0]
        self.assertEqual(result["buyer_count"], 2)
        self.assertFalse(result["flow_accumulation_candidate"])

    def test_cluster_requires_three_distinct_wallets_same_side(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
            self.trade("w3", "buy", 30, self.now - 60),
            self.trade("w1", "buy", 40, self.now - 30),
        ]
        signals = SERVER.cluster_signals(trades, self.now)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["wallet_count"], 3)
        self.assertEqual(signals[0]["strength"], "STRONG")

    def test_two_wallets_do_not_form_strong_cluster(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
        ]
        self.assertEqual(SERVER.cluster_signals(trades, self.now), [])

    def test_cluster_does_not_mix_buy_and_sell(self):
        trades = [
            self.trade("w1", "buy", 10, self.now - 100),
            self.trade("w2", "buy", 20, self.now - 80),
            self.trade("w3", "sell", 30, self.now - 60),
            self.trade("w4", "sell", 40, self.now - 50),
        ]
        self.assertEqual(SERVER.cluster_signals(trades, self.now), [])

    def test_cluster_sort_handles_missing_usd_volume(self):
        trades = [
            self.trade("a1", "buy", None, self.now - 120, address="token-a"),
            self.trade("a2", "buy", None, self.now - 100, address="token-a"),
            self.trade("a3", "buy", None, self.now - 80, address="token-a"),
            self.trade("b1", "buy", 10, self.now - 120, address="token-b"),
            self.trade("b2", "buy", 20, self.now - 100, address="token-b"),
            self.trade("b3", "buy", 30, self.now - 80, address="token-b"),
        ]
        signals = SERVER.cluster_signals(trades, self.now)
        self.assertEqual(len(signals), 2)
        self.assertEqual(signals[0]["address"], "token-b")
        self.assertEqual(signals[0]["volume_usd"], 60.0)
        self.assertIsNone(signals[1]["volume_usd"])

    def test_normalise_trade_reads_smartmoney_wallet_and_token_fields(self):
        payload = {
            "maker": "wallet123",
            "side": "buy",
            "base_address": "token123",
            "amount_usd": "19.5",
            "timestamp": self.now,
            "is_open_or_close": 0,
            "maker_info": {"name": "Trader", "tags": ["smart_degen"]},
            "base_token": {"symbol": "TEST", "token_create_time": self.now - 500},
        }
        result = SERVER.normalise_trade(payload, "smartdegen")
        self.assertEqual(result["wallet"], "wallet123")
        self.assertEqual(result["token_address"], "token123")
        self.assertEqual(result["symbol"], "TEST")
        self.assertEqual(result["amount_usd"], 19.5)
        self.assertEqual(result["tags"], ["smart_degen"])

    def test_missing_amount_is_not_fabricated(self):
        trade = self.trade("w1", "buy", None, self.now - 20)
        result = SERVER.aggregate_tokens([trade], self.now, 3600)
        self.assertIsNone(result[0]["buy_usd"])
        self.assertIsNone(result[0]["net_flow_usd"])
        self.assertEqual(result[0]["unpriced_trade_count"], 1)

    def test_summary_uses_selected_flow_window(self):
        trades = [
            self.trade("w1", "buy", 120, self.now - 100),
            self.trade("w2", "sell", 25, self.now - 10),
            self.trade("old", "buy", 500, self.now - 7200),
        ]
        result = SERVER.summarise_window(trades, self.now, 3600)
        self.assertEqual(result["wallets_observed"], 2)
        self.assertEqual(result["trades_observed"], 2)
        self.assertEqual(result["buy_volume_usd"], 120.0)
        self.assertEqual(result["sell_volume_usd"], 25.0)
        self.assertEqual(result["net_flow_usd"], 95.0)

    def test_wallet_quality_score_is_transparent_and_covered(self):
        profile = {
            "pnl": 0.5,
            "winrate": 0.6,
            "realized_profit": 100,
            "buy_count": 15,
            "sell_count": 15,
        }
        created_at = int(SERVER.time.time()) - 200 * 86400
        result = SERVER.wallet_quality(profile, 20, created_at)
        self.assertEqual(result["grade"], "A")
        self.assertEqual(result["coverage_pct"], 100.0)
        self.assertEqual(result["score"], 82.5)
        self.assertIn("not GMGN score", result["method"])

    def test_wallet_quality_withholds_score_when_data_coverage_is_low(self):
        result = SERVER.wallet_quality({"realized_profit": 10}, 0, None)
        self.assertIsNone(result["score"])
        self.assertEqual(result["grade"], "INSUFFICIENT")
        self.assertEqual(result["coverage_pct"], 25.0)

    def test_local_daily_budget_blocks_second_full_refresh(self):
        original_path = SERVER.QUOTA_STATE_PATH
        original_limit = SERVER.DAILY_BUDGET_UNITS
        with tempfile.TemporaryDirectory() as directory:
            SERVER.QUOTA_STATE_PATH = Path(directory) / "quota.json"
            SERVER.DAILY_BUDGET_UNITS = 4
            try:
                first = SERVER.reserve_daily_budget(4)
                self.assertEqual(first["used_units"], 4)
                self.assertEqual(first["remaining_units"], 0)
                with self.assertRaises(SERVER.GMGNError) as raised:
                    SERVER.reserve_daily_budget(4)
                self.assertEqual(raised.exception.code, "GMGN_LOCAL_DAILY_BUDGET")
            finally:
                SERVER.QUOTA_STATE_PATH = original_path
                SERVER.DAILY_BUDGET_UNITS = original_limit

    def test_smartdegen_category_requires_explicit_tag(self):
        original = SERVER.cli_json
        SERVER.cli_json = lambda args: {
            "list": [
                {
                    "maker": "wallet-smart",
                    "side": "buy",
                    "base_address": "token-1",
                    "amount_usd": "10",
                    "timestamp": self.now,
                    "maker_info": {"tags": ["smart_degen"]},
                    "base_token": {"symbol": "SMART"},
                },
                {
                    "maker": "wallet-whale",
                    "side": "buy",
                    "base_address": "token-2",
                    "amount_usd": "20",
                    "timestamp": self.now,
                    "maker_info": {"tags": ["whale"]},
                    "base_token": {"symbol": "WHALE"},
                },
                {
                    "maker": "wallet-untagged",
                    "side": "buy",
                    "base_address": "token-3",
                    "amount_usd": "30",
                    "timestamp": self.now,
                    "maker_info": {"tags": []},
                    "base_token": {"symbol": "UNVERIFIED"},
                },
            ]
        }
        try:
            result = SERVER.smartmoney_trades("sol", "smartdegen", limit=10)
        finally:
            SERVER.cli_json = original
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["wallet"], "wallet-smart")



    def test_wallet_stats_single_object_does_not_parse_common_as_wallet(self):
        payload = {"realized_profit": "3", "winrate": "0.6", "pnl": "0.1",
                   "common": {"name": "Wallet"}}
        result = SERVER.normalise_wallet_stats(payload, ["wallet-a"])
        self.assertEqual(list(result), ["wallet-a"])
        self.assertEqual(result["wallet-a"]["common"]["name"], "Wallet")

    def test_wallet_stats_batch_list_maps_by_order(self):
        result = SERVER.normalise_wallet_stats(
            [{"realized_profit": "3"}, {"realized_profit": "-1"}], ["wallet-a", "wallet-b"])
        self.assertEqual(result["wallet-a"]["realized_profit"], "3")
        self.assertEqual(result["wallet-b"]["realized_profit"], "-1")

    def test_stats_command_keeps_period_flag(self):
        self.assertEqual(SERVER.wallet_stats_command("sol", ["wallet-a"], "7d"),
            ["portfolio", "stats", "--chain", "sol", "--wallet", "wallet-a", "--period", "7d", "--raw"])

    def test_accumulation_requires_opening_buy_wallets_and_complete_usd(self):
        trades = [self.trade("a", "buy", 100, self.now - 10),
                  self.trade("b", "buy", 80, self.now - 20),
                  self.trade("c", "buy", 50, self.now - 30)]
        self.assertTrue(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])
        trades[2]["position_action"] = None
        self.assertFalse(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])
        trades[2]["position_action"] = "OPEN_OR_ADD"
        trades[2]["amount_usd"] = None
        self.assertFalse(SERVER.aggregate_tokens(trades, self.now, 3600)[0]["flow_accumulation_candidate"])

    def test_wallet_common_created_at_is_labeled_first_funded(self):
        trade = self.trade("w1", "buy", 10, self.now - 10)
        wallet = SERVER.build_wallets([trade], {
            "w1": {"realized_profit": 10, "common": {"created_at": self.now - 1000}}
        }, "30d")[0]
        self.assertEqual(wallet["wallet_first_funded_at"], self.now - 1000)
        self.assertEqual(wallet["stats_period"], "30d")
        self.assertNotIn("wallet_created_at", wallet)

    def test_sqlite_store_deduplicates_trade_and_records_snapshots(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "izi.sqlite3")
            trade = self.trade("wallet-a", "buy", 100, self.now - 60)
            trade["tx_hash"] = "tx-1"
            wallet = {"address": "wallet-a", "stats_period": "7d", "quality_score": 80,
                      "quality_grade": "A", "quality_coverage_pct": 100,
                      "realized_profit_usd": 10, "observed_buys": 1, "observed_sells": 0}
            token = {"address": "token-a", "symbol": "ALPHA", "buy_usd": 100, "sell_usd": 0,
                     "net_flow_usd": 100, "buyer_count": 1, "seller_count": 0,
                     "buy_pressure_pct": 100, "buy_count": 1, "sell_count": 0,
                     "flow_accumulation_candidate": False}
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now, [trade], [wallet], [token])
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now + 1, [trade], [wallet], [token])
            summary = store.summary("sol")
            self.assertEqual(summary["trade_observations"], 1)
            self.assertEqual(summary["refresh_runs"], 2)
            self.assertEqual(len(store.wallet_history("sol", "WALLET-A")), 2)
            self.assertEqual(len(store.token_history("sol", "TOKEN-A")), 2)

    def test_historical_accumulation_requires_three_open_position_wallets(self):
        from observation_store import ObservationStore
        with tempfile.TemporaryDirectory() as directory:
            store = ObservationStore(Path(directory) / "izi.sqlite3")
            trades = [self.trade("a", "buy", 100, self.now - 120),
                      self.trade("b", "buy", 80, self.now - 90),
                      self.trade("c", "buy", 60, self.now - 60)]
            store.record_snapshot("sol", "smartdegen", "7d", "1h", self.now, trades, [], [])
            signals = store.accumulation_candidates("sol", "smartdegen", now=self.now)
            self.assertEqual(len(signals), 1)
            self.assertEqual(signals[0]["opening_buyer_count"], 3)

if __name__ == "__main__":
    unittest.main()
