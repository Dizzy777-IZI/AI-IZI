import unittest
from decimal import Decimal
from izi_risk import RiskInput, evaluate_trade
class RiskEngineTests(unittest.TestCase):
    def base(self, **overrides):
        values=dict(equity=Decimal("1000"),entry_price=Decimal("100"),stop_price=Decimal("99"),take_profit_price=Decimal("102"),leverage=Decimal("2"),direction="LONG",margin_mode="ISOLATED",open_positions=0,daily_loss_fraction=Decimal("0"),market_data_age_seconds=1,symbol="BTCUSDT")
        values.update(overrides); return RiskInput(**values)
    def test_sizes_to_quarter_percent_risk(self):
        r=evaluate_trade(self.base()); self.assertTrue(r.allowed); self.assertEqual(r.risk_budget,Decimal("2.5000")); self.assertEqual(r.quantity,Decimal("2.5000")); self.assertFalse(r.execution_enabled)
    def test_rejects_cross_margin(self): self.assertFalse(evaluate_trade(self.base(margin_mode="CROSS")).allowed)
    def test_rejects_high_leverage(self): self.assertFalse(evaluate_trade(self.base(leverage=Decimal("3"))).allowed)
    def test_rejects_second_position(self): self.assertFalse(evaluate_trade(self.base(open_positions=1)).allowed)
    def test_daily_loss_halts(self): self.assertFalse(evaluate_trade(self.base(daily_loss_fraction=Decimal("0.0075"))).allowed)
    def test_stale_data_rejected(self): self.assertFalse(evaluate_trade(self.base(market_data_age_seconds=16)).allowed)
    def test_bad_long_stop_rejected(self): self.assertFalse(evaluate_trade(self.base(stop_price=Decimal("101"))).allowed)
    def test_short_direction(self): self.assertTrue(evaluate_trade(self.base(direction="SHORT",stop_price=Decimal("101"),take_profit_price=Decimal("98"))).allowed)
    def test_leverage_notional_cap(self):
        r=evaluate_trade(self.base(stop_price=Decimal("99.99")) ); self.assertTrue(r.allowed); self.assertLessEqual(r.notional,Decimal("2000"))
if __name__=="__main__": unittest.main()
