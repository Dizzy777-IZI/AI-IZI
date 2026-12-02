import unittest
from izi_market import Candle
from izi_features import build_feature_rows, build_supervised_dataset
class FeatureTests(unittest.TestCase):
    def candles(self,n=60,extra=0):
        return [Candle.from_values((i+1)*60000,100+i,102+i,99+i,101+i,10+(i%5)+extra) for i in range(n)]
    def test_features_start_after_warmup(self): self.assertEqual(len(build_feature_rows(self.candles(60))),40)
    def test_feature_values_are_finite_and_have_expected_keys(self):
        row=build_feature_rows(self.candles(60))[0]
        self.assertIn("rsi_14",row.values); self.assertTrue(all(abs(v)<1e9 for v in row.values.values()))
    def test_future_candles_do_not_change_past_features(self):
        base=self.candles(60); changed=base[:]
        changed.extend([Candle.from_values((i+1)*60000,500,510,490,505,999) for i in range(60,70)])
        a=build_feature_rows(base)[-1]; b=build_feature_rows(changed)[-11]
        self.assertEqual(a.timestamp_ms,b.timestamp_ms); self.assertEqual(a.values,b.values)
    def test_labels_use_forward_return_and_drop_unlabelled_tail(self):
        rows=self.candles(60); data=build_supervised_dataset(rows,horizon_bars=3)
        self.assertEqual(len(data),37)
        self.assertAlmostEqual(data[0].forward_return, (104/101)-1)
    def test_invalid_horizon_rejected(self):
        with self.assertRaises(ValueError): build_supervised_dataset(self.candles(),horizon_bars=0)
if __name__=="__main__": unittest.main()
