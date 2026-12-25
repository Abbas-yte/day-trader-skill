"""The gold (XAUUSD) path, and the US-equity path it must not disturb.

Three skills ship instruments.py: trader-entry, trader-exit and trader-alerts.
The profiles decide which clock a symbol trades on and which Yahoo ticker
answers for it. Everything here runs offline on the fixtures cut for it.
"""

import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import FIX, ROOT, load

entry = load("trader-entry", "entry")
exit_ = load("trader-exit", "exit")
alerts = load("trader-alerts", "alerts")
instruments = entry._instruments()

GOLD_CHART = os.path.join(FIX, "trader-entry", "XAUUSD-2026-12-22-5m.json")
ALERT_FIX = os.path.join(FIX, "trader-alerts")
DT = datetime.datetime
D = datetime.date


def run(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class Copies(unittest.TestCase):
    def test_the_three_skills_ship_the_same_file(self):
        paths = [os.path.join(ROOT, s, "instruments.py") for s in
                 ("trader-entry", "trader-exit", "trader-alerts")]
        for p in paths:
            self.assertTrue(os.path.exists(p), p)
        texts = []
        for p in paths:
            with open(p, "rb") as fh:
                texts.append(fh.read())
        for p, t in zip(paths[1:], texts[1:]):
            self.assertEqual(t, texts[0], "%s has drifted from trader-entry" % p)

    def test_every_skill_tool_loads_its_own_copy(self):
        for mod in (entry, exit_, alerts):
            got = mod._instruments()
            self.assertEqual(got.GOLD_TICKERS, instruments.GOLD_TICKERS)
            self.assertEqual(got.CME_GOLD_CLOSED, instruments.CME_GOLD_CLOSED)

    def test_it_stays_python_3_8(self):
        with open(os.path.join(ROOT, "trader-entry", "instruments.py"), encoding="utf-8") as fh:
            src = fh.read()
        for bad in ("import zoneinfo", "from zoneinfo", ".removeprefix(", ".removesuffix(", "list[", "dict["):
            self.assertNotIn(bad, src)


class Symbols(unittest.TestCase):
    def test_gold_tickers_map_to_yahoo(self):
        gold = instruments.gold()
        self.assertEqual(gold.ticker("XAUUSD"), "XAUUSD=X")
        self.assertEqual(gold.ticker("xau"), "XAUUSD=X")
        self.assertEqual(gold.ticker("GC=F"), "GC=F")
        self.assertEqual(gold.ticker("SI=F"), "SI=F")
        self.assertEqual(gold.canonical("XAU"), "XAUUSD")
        self.assertEqual(gold.canonical("XAUUSD=X"), "XAUUSD")

    def test_equities_are_untouched(self):
        eq = entry.equity_market()
        self.assertEqual(eq.ticker("TSLA"), "TSLA")
        self.assertEqual(eq.ticker("brk.b"), "BRK-B")
        self.assertEqual(eq.canonical("BRK-B"), "BRK-B")
        self.assertEqual(entry.yahoo_symbol("brk.b"), "BRK-B")
        self.assertIn("/chart/TSLA?", entry.chart_path("tsla", "1d", "5m"))

    def test_auto_picks_the_clock_from_the_ticker(self):
        self.assertEqual(entry.market_for("XAUUSD").kind, "xauusd")
        self.assertEqual(entry.market_for("gc=f").kind, "xauusd")
        self.assertEqual(entry.market_for("TSLA").kind, "equity")
        self.assertEqual(entry.market_for("GLD").kind, "equity")      # an ETF on the NYSE, not gold
        self.assertEqual(entry.market_for("XAUUSD", "equity").kind, "equity")
        self.assertEqual(entry.market_for("TSLA", "xauusd").kind, "xauusd")

    def test_a_bad_instrument_is_a_plain_error(self):
        with self.assertRaises(entry.EntryError) as cm:
            entry.market_for("TSLA", "bitcoin")
        self.assertIn("auto, equity or xauusd", str(cm.exception))


class Sessions(unittest.TestCase):
    def test_gold_runs_0800_to_1700_new_york(self):
        g = instruments.gold()
        self.assertEqual(g.session(D(2026, 12, 22)), (datetime.time(8, 0), datetime.time(17, 0)))
        self.assertIsNone(g.session(D(2026, 12, 26)))                 # Saturday
        self.assertIsNone(g.session(D(2026, 12, 27)))                 # Sunday, before 18:00

    def test_gold_closes_on_cme_holidays_not_nyse_ones(self):
        g = instruments.gold()
        self.assertIsNone(g.session(D(2026, 12, 25)))                 # Christmas
        self.assertIsNone(g.session(D(2026, 4, 3)))                   # Good Friday
        self.assertIsNotNone(g.session(D(2026, 11, 26)))              # Thanksgiving: NYSE shut, gold open
        ok, why = g.trading_day(D(2026, 12, 25))
        self.assertFalse(ok)
        self.assertEqual(why, "CME metals holiday: Christmas Day")

    def test_equity_keeps_the_nyse_calendar(self):
        eq = entry.equity_market()
        self.assertEqual(eq.session(D(2026, 11, 27)), (datetime.time(9, 30), datetime.time(13, 0)))
        self.assertIsNone(eq.session(D(2026, 11, 26)))
        self.assertEqual(eq.trading_day(D(2026, 11, 26))[1], "NYSE holiday: Thanksgiving Day")

    def test_next_open_uses_the_profiles_own_hour(self):
        self.assertEqual(instruments.gold().next_open(D(2026, 12, 25)), "2026-12-28 08:00")
        self.assertEqual(entry.equity_market().next_open(D(2026, 10, 17)), "2026-10-19 09:30")

    def test_the_session_can_be_moved_for_one_run(self):
        g = entry.market_for("XAUUSD", "auto", "03:00", "12:00")
        self.assertEqual(g.session(D(2026, 12, 22)), (datetime.time(3, 0), datetime.time(12, 0)))
        with self.assertRaises(entry.EntryError) as cm:
            entry.market_for("XAUUSD", "auto", "18:00", "08:00")
        self.assertIn("before", str(cm.exception))


class EntryOnGold(unittest.TestCase):
    def check(self, now, extra=None):
        return run(entry, ["check", "XAUUSD", "--offline", GOLD_CHART, "--now", now] + (extra or []))

    def test_it_triggers_on_the_gold_opening_range(self):
        code, out, err = self.check("2026-12-22 08:45")
        self.assertEqual(code, 0, err)
        self.assertIn("TRIGGERED 8:40 AM at $3644.20", out)
        self.assertIn("high $3642.00, low $3629.20", out)
        self.assertIn("XAUUSD on CME metals: session 08:00 to 17:00 ET", out)
        self.assertIn("nothing was placed".lower(), out.lower())

    def test_the_range_uses_the_gold_open(self):
        r = entry.evaluate(entry.get_chart("XAUUSD", "5m", offline=GOLD_CHART,
                                          market=entry.market_for("XAUUSD")),
                          entry.parse_now("2026-12-22 08:45"), market=entry.market_for("XAUUSD"))
        self.assertEqual(r["opens"], "08:00")
        self.assertEqual(r["closes"], "17:00")
        self.assertEqual(r["instrument"], "xauusd")
        self.assertEqual(r["no_entries_after"], "16:30")      # gold's own cutoff
        self.assertTrue(r["calendar_known"])

    def test_before_the_open_it_says_which_session(self):
        code, out, _ = self.check("2026-12-22 07:50")
        self.assertEqual(code, 1)
        self.assertIn("gold's New York session opens at 8:00", out)
        self.assertIn("15-minute range is set at 8:15", out)

    def test_a_weekend_and_a_holiday_are_refused_plainly(self):
        code, out, _ = self.check("2026-12-26 10:00")
        self.assertEqual(code, 1)
        self.assertIn("gold does not trade today (weekend)", out)
        self.assertIn("Next open: 2026-12-28 08:00 New York", out)
        code, out, _ = self.check("2026-12-25 10:00")
        self.assertEqual(code, 1)
        self.assertIn("CME metals holiday: Christmas Day", out)

    def test_the_equity_clock_refuses_the_gold_chart(self):
        code, out, err = self.check("2026-12-22 08:45", ["--instrument", "equity"])
        self.assertEqual(code, 1)
        self.assertIn("the chart file holds XAUUSD=X, not XAUUSD", err)

    def test_the_gold_defaults_yield_to_a_config_file(self):
        d = tempfile.mkdtemp()
        try:
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w") as fh:
                json.dump({"no_entries_after": "12:00"}, fh)
            chart = entry.get_chart("XAUUSD", "5m", offline=GOLD_CHART, market=entry.market_for("XAUUSD"))
            r = entry.evaluate(chart, entry.parse_now("2026-12-22 08:45"),
                               cfg=entry.read_config(cfg), market=entry.market_for("XAUUSD"))
            self.assertEqual(r["no_entries_after"], "12:00")
        finally:
            shutil.rmtree(d)

    def test_entry_json_carries_the_instrument(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "entry.json")
            code, _, err = run(entry, ["check", "XAUUSD", "--offline", GOLD_CHART, "--now",
                                       "2026-12-22 08:45", "--write", path])
            self.assertEqual(code, 0, err)
            with open(path) as fh:
                doc = json.load(fh)
            self.assertEqual(doc["symbol"], "XAUUSD")
            self.assertEqual(doc["instrument"], "xauusd")
            self.assertEqual(doc["session"], {"open": "08:00", "close": "17:00"})
        finally:
            shutil.rmtree(d)

    def test_a_us_equity_entry_json_is_unchanged(self):
        tsla = os.path.join(FIX, "trader-entry", "TSLA-2026-10-19-5m.json")
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "entry.json")
            run(entry, ["check", "TSLA", "--offline", tsla, "--now", "2026-10-19 10:15", "--write", path])
            with open(path) as fh:
                doc = json.load(fh)
            self.assertNotIn("instrument", doc)
            self.assertNotIn("session", doc)
        finally:
            shutil.rmtree(d)


class ExitOnGold(unittest.TestCase):
    def plan(self, extra=None, entry_doc=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        argv = ["plan", "--offline", GOLD_CHART, "--now", "2026-12-22 08:45", "--write",
                os.path.join(d, "plan.json")] + (extra or [])
        code, out, err = run(exit_, argv)
        return code, out, err, os.path.join(d, "plan.json")

    def test_the_plan_comes_off_the_gold_range_and_is_flat_by_1645(self):
        code, out, err, path = self.plan(["--symbol", "XAUUSD", "--entry", "3644.20",
                                          "--or-high", "3642.00", "--or-low", "3629.20",
                                          "--date", "2026-12-22", "--time", "8:40 AM"])
        self.assertEqual(code, 0, err)
        self.assertIn("Flat by       16:45 ET", out)
        self.assertIn("Instrument    XAUUSD on CME metals, session 08:00 to 17:00 ET", out)
        with open(path) as fh:
            plan = json.load(fh)
        self.assertEqual(plan["flat_by"], "16:45")
        self.assertEqual(plan["instrument"], "xauusd")
        self.assertEqual(plan["session"], {"open": "08:00", "close": "17:00"})
        self.assertEqual(plan["stop"], 3635.6)          # the range midpoint
        self.assertEqual(plan["target"], 3661.4)        # 2R

    def test_a_flat_by_after_the_gold_close_is_refused(self):
        code, _, err, _ = self.plan(["--symbol", "XAUUSD", "--entry", "3644.20",
                                     "--or-high", "3642.00", "--or-low", "3629.20",
                                     "--date", "2026-12-22", "--flat-by", "17:15"])
        self.assertEqual(code, 1)
        self.assertIn("at or after the 5:00 PM close", err)

    def test_us_equity_plans_keep_1555(self):
        code, out, err, _ = self.plan(["--symbol", "TSLA", "--entry", "364.18",
                                       "--or-high", "362.18", "--or-low", "354.47",
                                       "--date", "2026-10-19"])
        self.assertEqual(code, 0, err)
        self.assertIn("Flat by       15:55 ET", out)
        self.assertNotIn("Instrument", out)


class AlertsOnGold(unittest.TestCase):
    def test_the_clock_is_the_gold_clock(self):
        code, out, _ = run(alerts, ["clock", "--instrument", "xauusd", "--now", "2026-12-22 10:00"])
        self.assertEqual(code, 0)
        self.assertIn("CME metals OPEN", out)
        self.assertIn("Today's session: 08:00 to 17:00", out)
        code, out, _ = run(alerts, ["clock", "--instrument", "xauusd", "--now", "2026-12-22 17:30"])
        self.assertEqual(code, 1)
        self.assertIn("Next open: 2026-12-23 08:00", out)

    def test_the_clock_says_nyse_by_default(self):
        code, out, _ = run(alerts, ["clock", "--now", "2026-12-22 10:00"])
        self.assertEqual(code, 0)
        self.assertIn("NYSE OPEN", out)

    def test_a_gold_quote_maps_to_the_yahoo_ticker(self):
        self.assertIn("chart/XAUUSD=X?", alerts.yahoo_url("XAUUSD"))
        self.assertIn("chart/BRK-B?", alerts.yahoo_url("BRK.B"))
        code, out, err = run(alerts, ["quote", "XAUUSD", "--offline", ALERT_FIX,
                                      "--now", "2026-12-22 10:00"])
        self.assertEqual(code, 0, err)
        self.assertIn("XAUUSD $3665.10", out)

    def test_the_plan_alert_is_flat_by_the_gold_close(self):
        plan = {"symbol": "XAUUSD", "instrument": "xauusd", "date": "2026-12-22",
                "stop": 3635.6, "target": 3661.4, "flat_by": "16:45", "stop_label": "opening-range midpoint"}
        rules = alerts.rules_from_plan(plan)
        flat = [r for r in rules if r["type"] == "time"][0]
        self.assertEqual(flat["at"], "16:45")
        self.assertEqual([r["type"] for r in rules], ["stop", "target", "time"])

    def test_check_rings_the_target_on_the_gold_clock(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        rules = os.path.join(d, "alerts.json")
        plan = os.path.join(d, "plan.json")
        with open(plan, "w") as fh:
            json.dump({"symbol": "XAUUSD", "instrument": "xauusd", "date": "2026-12-22",
                       "stop": 3635.6, "target": 3661.4, "flat_by": "16:45"}, fh)
        run(alerts, ["add", "--from-plan", "--plan", plan, "--rules", rules, "--state",
                     os.path.join(d, "state.json")])
        code, out, err = run(alerts, ["check", "--rules", rules, "--state", os.path.join(d, "state.json"),
                                      "--prices-out", os.path.join(d, "prices.json"),
                                      "--offline", ALERT_FIX, "--now", "2026-12-22 10:05"])
        self.assertEqual(code, 0, err)
        self.assertIn("CME metals OPEN", out)
        self.assertIn("at or above your target $3661.40", out)


if __name__ == "__main__":
    unittest.main()
