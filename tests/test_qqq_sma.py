import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from qqq_sma import levels

NY = ZoneInfo("America/New_York")


def fixture(monday, days, quote_hour=16, count=120):
    first = monday - timedelta(weeks=count)
    hist = [(first + timedelta(weeks=i, days=4), 100, 99) for i in range(count)]
    rows = hist + [(monday + timedelta(days=i), price, low) for i, (price, low) in enumerate(days)]
    def ts(d, h): return int(datetime(d.year,d.month,d.day,h,tzinfo=NY).timestamp())
    d, price, low = rows[-1]
    meta = {"symbol":"QQQ","currency":"USD","regularMarketTime":ts(d,quote_hour),
            "regularMarketPrice":price,"regularMarketDayLow":low,
            "currentTradingPeriod":{"regular":{"end":ts(d,16)}}}
    return {"chart":{"result":[{"meta":meta,"timestamp":[ts(d,10) for d,_,_ in rows],
             "indicators":{"quote":[{"close":[p for _,p,_ in rows],"low":[l for _,_,l in rows]}]}}]}}, datetime.fromtimestamp(ts(d,17),NY)


class TestQQQ(unittest.TestCase):
    def test_near_then_touch_then_confirmed_recovery(self):
        p, t = fixture(date(2026,12,14), [(103,102),(102,101),(99,98),(101,100)])
        r = levels(p,t)
        self.assertEqual(r["sma120"],100)
        self.assertEqual(r["weekly_through"],"2026-12-11")
        self.assertEqual([e["stage"] for e in r["events"]],["near","touch","recovery"])
        self.assertEqual(r["gap_pct"],1)
        self.assertFalse(r["below_cycle"])

    def test_intraday_rebound_is_not_recovery(self):
        p,t=fixture(date(2026,12,14), [(100,100),(101,100.5)],quote_hour=13)
        r=levels(p,t)
        self.assertEqual([e["stage"] for e in r["events"]],["touch"])
        self.assertTrue(r["below_cycle"])
        self.assertFalse(r["session_closed"])

    def test_missing_history_or_stale_quote_rejected(self):
        p,t=fixture(date(2026,12,14),[(103,102)],count=119)
        with self.assertRaises(ValueError): levels(p,t)
        p,t=fixture(date(2026,12,14),[(103,102)])
        with self.assertRaises(ValueError): levels(p,t+timedelta(days=6))

    def test_same_session_touch_and_close_recovery(self):
        p,t=fixture(date(2026,12,14),[(101,100)])
        self.assertEqual([e["stage"] for e in levels(p,t)["events"]],["touch","recovery"])


    def test_weekly_chart_uses_prior_weeks_and_aggregates_ohlc(self):
        p,t=fixture(date(2026,12,14),[(101,98),(105,100),(104,103)],count=146)
        q=p["chart"]["result"][0]["indicators"]["quote"][0]
        q["open"]=[100]*146+[100,101,105]
        q["high"]=[101]*146+[103,106,106]
        r=levels(p,t)
        self.assertEqual(len(r["weekly_chart"]),26)
        self.assertEqual(r["weekly_chart"][-1],["2026-12-16",100,106,98,104,100])
        self.assertEqual(r["weekly_chart"][-2][-1],100)
        self.assertEqual(r["price"],104)
