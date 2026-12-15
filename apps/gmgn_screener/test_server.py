import importlib.util
import unittest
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
        self.assertEqual(result[0]["buy_usd"], 0.0)
        self.assertEqual(result[0]["net_flow_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
