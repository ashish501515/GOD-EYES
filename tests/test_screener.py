import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from screener_engine import (
    filter_completed_daily_candles,
    is_death_cross,
    is_golden_cross,
    size_trade,
)

IST = ZoneInfo("Asia/Kolkata")


class TestScreenerEngine(unittest.TestCase):
    def test_cross_detection(self):
        self.assertTrue(is_golden_cross(99.0, 100.0, 101.0, 100.0))
        self.assertTrue(is_golden_cross(100.0, 100.0, 100.5, 100.0))
        self.assertFalse(is_golden_cross(101.0, 100.0, 102.0, 100.0))

        self.assertTrue(is_death_cross(101.0, 100.0, 99.0, 100.0))
        self.assertTrue(is_death_cross(100.0, 100.0, 99.5, 100.0))
        self.assertFalse(is_death_cross(99.0, 100.0, 98.0, 100.0))

    def test_no_lookahead_drops_incomplete_today_candle(self):
        candles = [
            {"date": "2026-12-23", "close": 100},
            {"date": "2026-12-24", "close": 101},
            {"date": "2026-12-25", "close": 102},
        ]
        during_market = dt.datetime(2026, 12, 25, 11, 0, tzinfo=IST)
        res_open = filter_completed_daily_candles(candles, now_ist=during_market)
        self.assertEqual([c["date"] for c in res_open], ["2026-12-23", "2026-12-24"])

        after_close = dt.datetime(2026, 12, 25, 16, 0, tzinfo=IST)
        res_closed = filter_completed_daily_candles(candles, now_ist=after_close)
        self.assertEqual([c["date"] for c in res_closed], ["2026-12-23", "2026-12-24", "2026-12-25"])

    def test_position_sizing_cash_and_futures_too_large(self):
        # Risk = 1,000,000 * 0.005 = 5,000. Stop dist = 1.5 * 20 = 30. Raw qty = floor(5000/30) = 166.
        cash = size_trade("LONG", signal_high=1000.0, signal_low=980.0, atr14=20.0, capital=1_000_000.0, use_futures=False)
        self.assertEqual(cash["entry"], 1000.0)
        self.assertEqual(cash["stop"], 970.0)
        self.assertEqual(cash["target2R"], 1060.0)
        self.assertEqual(cash["qty"], 166)
        self.assertEqual(cash["status"], "OK")

        # Futures with lot_size=250: 1 lot risk = 250*30 = 7,500 > 5,000 -> Too large
        fut_big = size_trade("SHORT", signal_high=1000.0, signal_low=980.0, atr14=20.0, capital=1_000_000.0, lot_size=250, use_futures=True)
        self.assertEqual(fut_big["qty"], 0)
        self.assertEqual(fut_big["status"], "Too large")

        # Futures with lot_size=50: floor(166/50) = 3 lots -> 150 qty
        fut_ok = size_trade("SHORT", signal_high=1000.0, signal_low=980.0, atr14=20.0, capital=1_000_000.0, lot_size=50, use_futures=True)
        self.assertEqual(fut_ok["qty"], 150)
        self.assertIn("3 lots", fut_ok["status"])


if __name__ == "__main__":
    unittest.main()
