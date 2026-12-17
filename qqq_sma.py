from datetime import datetime, timedelta, timezone
from math import fsum, isfinite
from zoneinfo import ZoneInfo

URL = "https://query2.finance.yahoo.com/v8/finance/chart/QQQ?range=3y&interval=1d"
NY = ZoneInfo("America/New_York")


def week(d):
    return d - timedelta(days=d.weekday())


def positive(x):
    return type(x) in (int, float) and isfinite(x) and x > 0


def levels(payload, now):
    result = payload["chart"]["result"][0]
    m = result["meta"]
    if m["symbol"] != "QQQ" or m["currency"] != "USD":
        raise ValueError("unexpected instrument")
    q = result["indicators"]["quote"][0]
    market_time = datetime.fromtimestamp(m["regularMarketTime"], timezone.utc)
    if market_time > now + timedelta(minutes=2) or now - market_time > timedelta(days=5):
        raise ValueError("stale or future quote")
    quote_day = market_time.astimezone(NY).date()
    regular = m["currentTradingPeriod"]["regular"]
    session_day = datetime.fromtimestamp(regular["end"], NY).date()
    rows = {}
    for ts, close, low in zip(result["timestamp"], q["close"], q["low"], strict=True):
        d = datetime.fromtimestamp(ts, NY).date()
        if d <= quote_day and d.weekday() < 5 and positive(close) and positive(low):
            rows[d] = (close, low)
    if quote_day not in rows or not positive(m["regularMarketPrice"]):
        raise ValueError("latest session missing")
    last_close = m["regularMarketPrice"]
    day_low = m.get("regularMarketDayLow")
    if not positive(day_low):
        day_low = rows[quote_day][1]
    rows[quote_day] = (last_close, min(last_close, day_low))
    weekly = {}
    active, prior_near, events = False, False, []
    for d, (price, low) in sorted(rows.items()):
        w = week(d)
        earlier = sorted(k for k in weekly if k < w)[-120:]
        if len(earlier) == 120 and (w - earlier[0]).days == 840:
            baseline = fsum(weekly[k] for k in earlier) / 120
            distance = (price / baseline - 1) * 100
            closed = d < session_day or (d == session_day and market_time.timestamp() >= regular["end"])
            def emit(stage):
                events.append({"date": d.isoformat(), "stage": stage, "price": round(price, 4),
                               "sma120": round(baseline, 4), "gap_pct": round(distance, 4)})
            if not active and low <= baseline:
                active = True
                emit("touch")
            if active and closed and price > baseline:
                active = False
                emit("recovery")
            near = 0 < distance <= 3 + 1e-10
            if not active and near and not prior_near and (not events or events[-1]["date"] != d.isoformat()):
                emit("near")
            prior_near = near
            if d == quote_day:
                return {"status": "ok", "currency": "USD", "price": round(price, 4),
                        "sma120": round(baseline, 4), "gap_pct": round(distance, 4),
                        "day_low": round(low, 4), "quote_at": market_time.isoformat(),
                        "date": d.isoformat(), "weekly_through": max(x for x in rows if week(x) == earlier[-1]).isoformat(),
                        "session_closed": closed, "below_cycle": active,
                        "events": events[-12:], "source": "Yahoo Finance chart"}
        weekly[w] = price
    raise ValueError("requires 120 consecutive prior completed weeks")

