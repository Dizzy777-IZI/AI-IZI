import unittest
from decimal import Decimal
from izi_bybit_market import BybitPublicMarketDataClient, MarketDataAPIError
class FakeSession:
    def __init__(self): self.calls=[]
    def get_tickers(self,**kwargs):
        self.calls.append(("tickers",kwargs)); return {"retCode":0,"result":{"list":[{"symbol":"BTCUSDT","lastPrice":"50000","turnover24h":"1000000","volume24h":"20","price24hPcnt":"0.01","fundingRate":"0.0001","openInterestValue":"500000","bid1Price":"49999","ask1Price":"50001","nextFundingTime":"1800000000000"},{"symbol":"DOGEUSDT","lastPrice":"0.1","turnover24h":"100","volume24h":"1000","price24hPcnt":"-0.02"},{"symbol":"BTCUSD","lastPrice":"50000","turnover24h":"9999999","volume24h":"1","price24hPcnt":"0"}]}}
    def get_kline(self,**kwargs):
        self.calls.append(("kline",kwargs)); rows=[[str(i*60000),"100","102","99","101","12","1200"] for i in range(101,0,-1)]; return {"retCode":0,"result":{"list":rows}}
    def get_open_interest(self,**kwargs):
        self.calls.append(("oi",kwargs)); return {"retCode":0,"result":{"list":[{"timestamp":"2000","openInterest":"123.4"},{"timestamp":"1000","openInterest":"100"}]}}
    def get_funding_rate_history(self,**kwargs):
        self.calls.append(("funding",kwargs)); return {"retCode":0,"result":{"list":[{"fundingRateTimestamp":"2000","fundingRate":"0.0002"}]}}
class BybitMarketTests(unittest.TestCase):
    def setUp(self): self.session=FakeSession(); self.client=BybitPublicMarketDataClient(self.session)
    def test_tickers_filter_and_convert(self):
        rows=self.client.get_linear_tickers(); self.assertEqual([r.symbol for r in rows],["BTCUSDT","DOGEUSDT"]); self.assertEqual(rows[0].price_change_24h_pct,1)
    def test_liquidity_rank_only(self):
        rows=self.client.rank_liquid_usdt_perpetuals(min_turnover_24h=1000,limit=5); self.assertEqual(rows[0].symbol,"BTCUSDT")
    def test_closed_candles_sorted_and_partial_excluded(self):
        rows=self.client.get_closed_candles(symbol="BTCUSDT",interval="1",now_ms=6060000,limit=101); self.assertEqual(len(rows),100); self.assertLess(rows[0].timestamp_ms,rows[-1].timestamp_ms)
    def test_oi_sorted(self):
        rows=self.client.get_open_interest(symbol="BTCUSDT"); self.assertEqual([x.timestamp_ms for x in rows],[1000,2000])
    def test_funding_history_parsed(self):
        rows=self.client.get_funding_history(symbol="BTCUSDT"); self.assertEqual(rows[0].funding_rate,Decimal("0.0002"))
    def test_api_error_fails_closed(self):
        self.session.get_tickers=lambda **kwargs: {"retCode":10001,"retMsg":"bad request","result":{}}
        with self.assertRaises(MarketDataAPIError): self.client.get_linear_tickers()
    def test_malformed_ticker_row_fails_closed(self):
        self.session.get_tickers=lambda **kwargs: {"retCode":0,"result":{"list":[None]}}
        with self.assertRaises(MarketDataAPIError): self.client.get_linear_tickers()
    def test_missing_ticker_list_fails_closed(self):
        self.session.get_tickers=lambda **kwargs: {"retCode":0,"result":{}}
        with self.assertRaises(MarketDataAPIError): self.client.get_linear_tickers()
    def test_no_auth_methods_or_key_arguments(self):
        self.client.get_linear_tickers(); self.assertEqual(self.session.calls[0],("tickers",{"category":"linear"}))
if __name__=="__main__": unittest.main()
