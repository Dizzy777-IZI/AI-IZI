import unittest
from decimal import Decimal

from izi_risk import RiskConfig, RiskInput, evaluate_trade


class RiskEngineTests(unittest.TestCase):
    def base(self, **overrides):
        values = dict(
            equity=Decimal("1000"),
            entry_price=Decimal("100"),
            stop_price=Decimal("99"),
            take_profit_price=Decimal("102"),
            leverage=Decimal("2"),
            direction="LONG",
            margin_mode="ISOLATED",
            open_positions=0,
            pending_entry_orders=0,
            daily_loss_fraction=Decimal("0"),
            market_data_age_seconds=1,
            symbol="BTCUSDT",
        )
        values.update(overrides)
        return RiskInput(**values)

    def test_sizes_to_quarter_percent_risk(self):
        result = evaluate_trade(self.base())
        self.assertTrue(result.allowed)
        self.assertEqual(result.risk_budget, Decimal("2.5000"))
        self.assertEqual(result.quantity, Decimal("2.5000"))
        self.assertFalse(result.execution_enabled)

    def test_rejects_cross_margin(self):
        self.assertFalse(evaluate_trade(self.base(margin_mode="CROSS")).allowed)

    def test_rejects_high_leverage(self):
        self.assertFalse(evaluate_trade(self.base(leverage=Decimal("3"))).allowed)

    def test_rejects_second_position(self):
        self.assertFalse(evaluate_trade(self.base(open_positions=1)).allowed)

    def test_rejects_pending_entry_order(self):
        self.assertFalse(evaluate_trade(self.base(pending_entry_orders=1)).allowed)

    def test_daily_loss_halts_at_limit(self):
        result = evaluate_trade(self.base(daily_loss_fraction=Decimal("0.0075")))
        self.assertFalse(result.allowed)

    def test_remaining_daily_loss_headroom_caps_position_size(self):
        result = evaluate_trade(
            self.base(daily_loss_fraction=Decimal("0.0065"))
        )
        self.assertTrue(result.allowed)
        # Only 0.10% daily headroom remains, not the normal 0.25% allocation.
        self.assertEqual(result.risk_budget, Decimal("1.0000"))
        self.assertEqual(result.quantity, Decimal("1.0000"))

    def test_nearly_exhausted_daily_limit_uses_only_remaining_headroom(self):
        result = evaluate_trade(
            self.base(daily_loss_fraction=Decimal("0.0074"))
        )
        self.assertTrue(result.allowed)
        self.assertEqual(result.risk_budget, Decimal("0.1000"))

    def test_negative_daily_loss_rejected(self):
        self.assertFalse(
            evaluate_trade(self.base(daily_loss_fraction=Decimal("-0.001"))).allowed
        )

    def test_stale_data_rejected(self):
        self.assertFalse(
            evaluate_trade(self.base(market_data_age_seconds=16)).allowed
        )

    def test_market_data_age_cap_is_owned_by_risk_config(self):
        with self.assertRaises(TypeError):
            self.base(max_market_data_age_seconds=999)

    def test_config_cannot_loosen_market_data_freshness_cap(self):
        with self.assertRaises(ValueError):
            RiskConfig(max_market_data_age_seconds=16)
        stricter = RiskConfig(max_market_data_age_seconds=5)
        self.assertFalse(
            evaluate_trade(
                self.base(market_data_age_seconds=6),
                config=stricter,
            ).allowed
        )

    def test_bad_long_stop_rejected(self):
        self.assertFalse(
            evaluate_trade(self.base(stop_price=Decimal("101"))).allowed
        )

    def test_short_direction(self):
        result = evaluate_trade(
            self.base(
                direction="SHORT",
                stop_price=Decimal("101"),
                take_profit_price=Decimal("98"),
            )
        )
        self.assertTrue(result.allowed)

    def test_leverage_notional_cap(self):
        result = evaluate_trade(self.base(stop_price=Decimal("99.99")))
        self.assertTrue(result.allowed)
        self.assertLessEqual(result.notional, Decimal("2000"))

    def test_config_rejects_looser_risk_limits(self):
        with self.assertRaises(ValueError):
            RiskConfig(max_risk_fraction=Decimal("0.003"))
        with self.assertRaises(ValueError):
            RiskConfig(max_daily_loss_fraction=Decimal("0.008"))
        with self.assertRaises(ValueError):
            RiskConfig(max_leverage=Decimal("3"))


if __name__ == "__main__":
    unittest.main()
