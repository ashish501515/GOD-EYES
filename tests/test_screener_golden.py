import datetime as dt
import unittest
from screener_engine import (
    _find_recent_cross,
    _in_intraday_window,
    _is_results_blocked,
    apply_sector_cap,
    calc_session_vwap,
)

class TestGoldenCrossUpdates(unittest.TestCase):
    def test_recent_cross_3bar_and_1bar(self):
        ef = [9.0, 9.5, 10.2, 10.5, 10.8]
        es = [10.0, 10.0, 10.0, 10.0, 10.0]
        self.assertIsNone(_find_recent_cross(ef, es, lookback=1, direction="golden"))
        self.assertEqual(_find_recent_cross(ef, es, lookback=3, direction="golden"), 2)

    def test_intraday_window(self):
        self.assertFalse(_in_intraday_window("2026-12-24T09:30:00+05:30"))
        self.assertTrue(_in_intraday_window("2026-12-24T09:45:00+05:30"))
        self.assertTrue(_in_intraday_window("2026-12-24T14:30:00+05:30"))
        self.assertFalse(_in_intraday_window("2026-12-24T14:45:00+05:30"))

    def test_results_date_block(self):
        rd = {"RELIANCE": "2026-12-29"}
        self.assertTrue(_is_results_blocked("RELIANCE", dt.date(2026, 12, 27), rd, block_days=3))
        self.assertFalse(_is_results_blocked("RELIANCE", dt.date(2026, 12, 20), rd, block_days=3))

    def test_sector_cap(self):
        rows = [{"symbol": "A", "sector": "IT"}, {"symbol": "B", "sector": "IT"}, {"symbol": "C", "sector": "IT"}, {"symbol": "D", "sector": "BANK"}]
        kept, capped = apply_sector_cap(rows, max_per_sector=2)
        self.assertEqual([r["symbol"] for r in kept], ["A", "B", "D"])
        self.assertEqual(capped, 1)

    def test_session_vwap_resets_daily(self):
        c15 = [
            {"time": "2026-12-23T15:15:00+05:30", "high": 500, "low": 500, "close": 500, "volume": 999999},
            {"time": "2026-12-24T09:15:00+05:30", "high": 100, "low": 100, "close": 100, "volume": 1000},
            {"time": "2026-12-24T09:30:00+05:30", "high": 110, "low": 110, "close": 110, "volume": 1000},
        ]
        self.assertAlmostEqual(calc_session_vwap(c15), 105.0, places=2)

if __name__ == "__main__":
    unittest.main()
