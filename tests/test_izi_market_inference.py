import unittest
from decimal import Decimal

from izi_market import Candle, MarketDataError, validate_candles
from izi_inference import SignalProposal, validate_signal


class MarketContractTests(unittest.TestCase):
    def rows(self, count=50):
        return [
            Candle.from_values(i * 60000, "100", "102", "99", "101", "10")
            for i in range(1, count + 1)
        ]

    def test_accepts_valid_candles(self):
        self.assertEqual(
            len(validate_candles(self.rows(), now_ms=3000000, max_age_ms=60000)),
            50,
        )

    def test_rejects_stale_candles(self):
        with self.assertRaises(MarketDataError):
            validate_candles(self.rows(), now_ms=4000000, max_age_ms=60000)

    def test_rejects_duplicate_or_unordered_timestamps(self):
        rows = self.rows()
        rows[-1] = rows[-2]
        with self.assertRaises(MarketDataError):
            validate_candles(rows, now_ms=3000000, max_age_ms=60000)

    def test_rejects_invalid_ohlc(self):
        rows = self.rows()
        rows[-1] = Candle.from_values(3000000, "100", "98", "99", "101", "10")
        with self.assertRaises(MarketDataError):
            validate_candles(rows, now_ms=3000000, max_age_ms=60000)

    def test_no_trade_is_valid_and_non_executable(self):
        proposal = SignalProposal("BTCUSDT", "NO_TRADE", Decimal("0.9"), 1000, "model-test")
        self.assertTrue(validate_signal(proposal, now_ms=2000).accepted)

    def test_low_confidence_trade_rejected(self):
        proposal = SignalProposal(
            "BTCUSDT", "LONG", Decimal("0.5"), 1000, "model-test",
            Decimal("100"), Decimal("99"), Decimal("102")
        )
        self.assertFalse(validate_signal(proposal, now_ms=2000).accepted)

    def test_stale_inference_rejected(self):
        proposal = SignalProposal(
            "BTCUSDT", "LONG", Decimal("0.9"), 1000, "model-test",
            Decimal("100"), Decimal("99"), Decimal("102")
        )
        self.assertFalse(validate_signal(proposal, now_ms=20000).accepted)

    def test_valid_proposal_still_requires_risk_gate(self):
        proposal = SignalProposal(
            "BTCUSDT", "SHORT", Decimal("0.9"), 1000, "model-test",
            Decimal("100"), Decimal("101"), Decimal("98")
        )
        result = validate_signal(proposal, now_ms=2000)
        self.assertTrue(result.accepted)
        self.assertIn("risk engine", result.reason)

    def test_rejects_invalid_trade_geometry(self):
        proposal = SignalProposal(
            "BTCUSDT", "LONG", Decimal("0.9"), 1000, "model-test",
            Decimal("100"), Decimal("101"), Decimal("102")
        )
        self.assertFalse(validate_signal(proposal, now_ms=2000).accepted)

    def test_rejects_non_positive_prices(self):
        proposal = SignalProposal(
            "BTCUSDT", "SHORT", Decimal("0.9"), 1000, "model-test",
            Decimal("100"), Decimal("101"), Decimal("0")
        )
        self.assertFalse(validate_signal(proposal, now_ms=2000).accepted)

    def test_callers_cannot_loosen_inference_freshness(self):
        proposal = SignalProposal(
            "BTCUSDT", "LONG", Decimal("0.9"), 1000, "model-test",
            Decimal("100"), Decimal("99"), Decimal("102")
        )
        result = validate_signal(proposal, now_ms=20000, max_age_ms=30000)
        self.assertFalse(result.accepted)

    def test_callers_cannot_lower_confidence_floor(self):
        proposal = SignalProposal(
            "BTCUSDT", "LONG", Decimal("0.6"), 1000, "model-test",
            Decimal("100"), Decimal("99"), Decimal("102")
        )
        result = validate_signal(
            proposal, now_ms=2000, min_confidence=Decimal("0.5")
        )
        self.assertFalse(result.accepted)


if __name__ == "__main__":
    unittest.main()
