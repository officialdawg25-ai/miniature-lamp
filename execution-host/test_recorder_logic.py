"""Tests for the read-only MT5 recorder. No MetaTrader5 terminal or numpy needed: a fake MT5 module stands in for the terminal."""
import datetime as dt
import gzip
import csv
import json
import os
import sys
import tempfile
import time
import unittest
from collections import Counter
from types import SimpleNamespace as NS
from unittest import mock

import recorder_logic as rl

HERE = os.path.dirname(os.path.abspath(__file__))
UTC = dt.timezone.utc


class Offset(unittest.TestCase):
    def test_fresh_tick_gives_quarter_hour_offset(self):
        now = 1_760_000_000.0
        r = rl.estimate_server_offset(int(now) + 7200 - 4, now)
        self.assertEqual(r["offset_seconds"], 7200)
        self.assertEqual(rl.estimate_server_offset(int(now) - 3, now)["offset_seconds"], 0)

    def test_stale_tick_is_not_trusted(self):
        now = 1_760_000_000.0
        r = rl.estimate_server_offset(int(now) + 7200 - 600, now)   # last tick 10 minutes old (market closed)
        self.assertIsNone(r["offset_seconds"])
        self.assertIsNone(rl.estimate_server_offset(None, now)["offset_seconds"])

    def test_utc_conversion_subtracts_offset(self):
        self.assertEqual(rl.to_utc_ms(10_000_000, 3600), 10_000_000 - 3_600_000)
        self.assertIsNone(rl.to_utc_ms(10_000_000, None))


class Spreads(unittest.TestCase):
    def test_spread_points_rounds_float_noise(self):
        self.assertEqual(rl.spread_points(2000.00, 2000.20, 0.01), 20)
        self.assertEqual(rl.spread_points(2650.11, 2650.27, 0.01), 16)

    def test_nearest_rank_percentiles(self):
        c = Counter({10: 90, 50: 9, 200: 1})
        self.assertEqual(rl.nearest_rank(c, 0.5), 10)
        self.assertEqual(rl.nearest_rank(c, 0.9), 10)
        self.assertEqual(rl.nearest_rank(c, 0.99), 50)
        self.assertEqual(rl.nearest_rank(c, 1.0), 200)
        self.assertIsNone(rl.nearest_rank(Counter(), 0.5))

    def test_histogram_summary_in_price_units(self):
        h = rl.SpreadHistogram()
        h.add(13, 20, 3)
        h.add(13, 40, 1)
        row = h.summary(0.01)[0]
        self.assertEqual(row["utc_hour"], 13)
        self.assertEqual(row["n"], 4)
        self.assertAlmostEqual(row["mean_price"], 0.25)
        self.assertAlmostEqual(row["p50_price"], 0.20)
        self.assertAlmostEqual(row["max_price"], 0.40)


class Quality(unittest.TestCase):
    def test_tick_checks(self):
        c = rl.TickChecker()
        self.assertTrue(c.add(1000, 2000.0, 2000.2))
        self.assertTrue(c.add(1000, 2000.1, 2000.3))       # same millisecond: counted, allowed
        self.assertTrue(c.add(900, 2000.0, 1999.9))        # out of order and negative spread
        self.assertFalse(c.add(1100, 0.0, 2000.0))         # invalid price
        self.assertTrue(c.add(1200, 2000.0, 2000.0))       # zero spread
        d = c.as_dict()
        self.assertEqual((d["n"], d["same_time"], d["out_of_order"], d["negative_spread"], d["invalid_price"], d["zero_spread"]), (5, 1, 1, 1, 1, 1))
        self.assertEqual((d["first_ms"], d["last_ms"]), (1000, 1200))

    def test_rate_checks(self):
        r = rl.RateChecker()
        r.add(0, 1, 2, 0.5, 1.5)
        r.add(60, 1, 2, 0.5, 1.5)
        r.add(60, 1, 2, 0.5, 1.5)          # duplicate
        r.add(1260, 1, 0.9, 0.5, 1.5)      # 20-minute gap and high below open
        r.add(1200, 1, 2, 0.5, 1.5)        # out of order
        d = r.as_dict()
        self.assertEqual((d["duplicate"], d["out_of_order"], d["invalid_ohlc"], d["gaps_over_5_min"]), (1, 1, 1, 1))
        self.assertEqual(d["longest_gaps"][0]["seconds"], 1200)

    def test_one_missing_minute_is_not_a_reported_gap(self):
        r = rl.RateChecker()
        r.add(0, 1, 2, 0.5, 1.5)
        r.add(120, 1, 2, 0.5, 1.5)
        self.assertEqual(r.as_dict()["gaps_over_5_min"], 0)

    def test_daily_break_spans_server_midnight_and_ignores_weekends(self):
        b = rl.DailyBreakFinder()
        base = int(dt.datetime(2026, 11, 2, tzinfo=UTC).timestamp())   # Monday, server clock
        for t in (base + 23 * 3600 + 58 * 60, base + 86400 + 61 * 60):  # 23:58 -> 01:01 next day: 63 minutes
            b.add(t)
        b.add(base + 86400 + 3 * 86400)                                  # a multi-day closure is not a daily break
        s = b.summary()
        self.assertEqual(s["days_with_break"], 1)
        self.assertEqual(s["by_day"][0], {"server_date": "2026-11-02", "break_start_server": "23:58", "break_minutes": 63})

    def test_calc_checks(self):
        spec = {"trade_contract_size": 100, "trade_tick_size": 0.01, "trade_tick_value": 1.0, "currency_profit": "USD", "swap_long": -40.0, "swap_short": 10.0}
        self.assertEqual(rl.calc_checks(spec, "USD", 4.0, 1.0), [])
        w = rl.calc_checks({**spec, "trade_tick_value": 0.1, "swap_long": None}, "USD", None, 10.0)
        self.assertEqual(len(w), 4)

    def test_extract_fields_records_missing_as_none(self):
        out = rl.extract_fields(NS(spread=12, swap_long=float("nan")), ("spread", "swap_long", "swap_short"))
        self.assertEqual(out, {"spread": 12, "swap_long": None, "swap_short": None})


class ReadOnly(unittest.TestCase):
    def test_recorder_contains_no_order_operations(self):
        for name in ("record_market_data.py", "recorder_logic.py"):
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                src = f.read()
            for forbidden in ("order_send", "order_check", "TRADE_ACTION", "positions_get", "urlopen", "HOST_TOKEN\"", "requests."):
                self.assertNotIn(forbidden, src, f"{name} must stay read-only and local ({forbidden})")


# ---- end-to-end with a fake terminal --------------------------------------------------------------------------------------
OFFSET = 7200


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    COPY_TICKS_ALL, TIMEFRAME_M1, ORDER_TYPE_BUY = -1, 1, 0
    __version__ = "fake"

    def __init__(self, trade_mode=0):
        self.trade_mode = trade_mode
        self.now = int(time.time())

    def initialize(self): return True
    def shutdown(self): return True
    def last_error(self): return (1, "Success")
    def account_info(self):
        return NS(trade_mode=self.trade_mode, server="Broker-Demo", company="Broker", currency="USD", leverage=2000,
                  margin_so_mode=0, margin_so_call=60.0, margin_so_so=0.0, limit_orders=1024, login=987654, name="Private Person")
    def symbol_info(self, name):
        return NS(name=name, point=0.01, digits=2, spread=20, spread_float=True, trade_contract_size=100.0, trade_tick_size=0.01,
                  trade_tick_value=1.0, currency_profit="USD", currency_base="XAU", currency_margin="XAU", volume_min=0.01, volume_step=0.01,
                  volume_max=200.0, swap_mode=1, swap_long=-55.2, swap_short=21.1, swap_rollover3days=3, trade_stops_level=0)
    def symbol_select(self, name, enable): return True
    def symbol_info_tick(self, name): return NS(time=self.now + OFFSET - 3, bid=2650.00, ask=2650.20)
    def order_calc_margin(self, action, name, volume, price): return 1.33
    def order_calc_profit(self, action, name, volume, p0, p1): return round((p1 - p0) * 100 * volume, 6)
    def terminal_info(self): return NS(build=5000, name="MetaTrader 5", company="Broker", connected=True, path="C:\\Users\\private")

    def copy_ticks_range(self, name, frm, to, flags):
        day = int(frm.timestamp())
        out = []
        for hh, mm in ((9, 0), (9, 1), (21, 0), (22, 5), (22, 10)):   # 21:00 -> 22:05 is the daily break
            ms = (day + hh * 3600 + mm * 60) * 1000
            out.append({"time_msc": ms, "bid": 2650.00, "ask": 2650.20 if hh != 22 else 2650.50, "flags": 6})
        out.append({"time_msc": int(to.timestamp()) * 1000, "bid": 2650.0, "ask": 2650.2, "flags": 6})   # inclusive upper bound: belongs to next day
        return out

    def copy_rates_range(self, name, tf, frm, to):
        t0 = int(frm.timestamp())
        return [{"time": t0 + 60 * i, "open": 2650.0, "high": 2651.0, "low": 2649.5, "close": 2650.5, "tick_volume": 10, "spread": 18, "real_volume": 0}
                for i in range(3)]


class EndToEnd(unittest.TestCase):
    def run_recorder(self, fake):
        import record_market_data as rec
        tmp = tempfile.mkdtemp()
        with mock.patch.dict(sys.modules, {"MetaTrader5": fake}):
            rec.main(["--tick-days", "2", "--m1-days", "40", "--out", tmp])
        (run,) = os.listdir(tmp)
        return os.path.join(tmp, run)

    def test_records_terms_ticks_bars_and_manifest(self):
        out = self.run_recorder(FakeMT5())
        with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        text = json.dumps(m)
        self.assertNotIn("987654", text)              # no login number
        self.assertNotIn("Private Person", text)      # no account holder name
        self.assertNotIn("private", text)             # no local terminal path
        self.assertEqual(m["time_convention"]["server_offset"]["offset_seconds"], OFFSET)
        self.assertEqual(m["symbol_terms"]["swap_long"], -55.2)
        self.assertEqual(m["profit_0_01_lot_per_1_00_move"], 1.0)
        self.assertEqual(m["consistency_warnings"], [])
        self.assertEqual(m["ticks"]["quality"]["n"], 3 * 5)          # 3 server days x 5 ticks; boundary ticks not double counted
        self.assertEqual(m["ticks"]["daily_break"]["break_start_hour_counts_server"], {"21": 3})
        hours = {r["utc_hour"]: r for r in m["ticks"]["spread_by_hour"]}
        self.assertAlmostEqual(hours[20]["p50_price"], 0.50)          # 22:05 and 22:10 server = 20:xx UTC, spread 0.50
        for f in m["files"]:
            self.assertEqual(f["sha256"], rl.sha256_file(os.path.join(out, f["path"])))
        tick_file = next(f["path"] for f in m["files"] if f["path"].startswith("ticks"))
        with gzip.open(os.path.join(out, tick_file), "rt", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 5)
        for r in rows:
            self.assertEqual(int(r["server_time_msc"]) - int(r["utc_time_msc"]), OFFSET * 1000)
        self.assertGreater(m["m1"]["quality"]["n"], 0)

    def test_refuses_non_demo_account(self):
        with self.assertRaises(SystemExit) as e:
            self.run_recorder(FakeMT5(trade_mode=FakeMT5.ACCOUNT_TRADE_MODE_REAL))
        self.assertIn("not a demo account", str(e.exception))


if __name__ == "__main__":
    unittest.main()
