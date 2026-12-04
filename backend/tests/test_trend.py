import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import notify
import trend as tr

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.date(2026, 12, 7)


def ts(d, h=0, m=0):
    return int(dt.datetime(d.year, d.month, d.day, h, m, tzinfo=IST).timestamp())


def daily(step, n=80):
    out = []
    for i in range(n):
        d = TODAY - dt.timedelta(days=n - i)
        c = 100 + step * i
        out.append({"t": ts(d), "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 10})
    return out


def five(prices, prev=100.0):
    cs = [{"t": ts(dt.date(2026, 12, 4), 15, 25), "o": prev, "h": prev, "l": prev, "c": prev, "v": 5}]
    for k, p in enumerate(prices):
        cs.append({"t": ts(TODAY, 9, 15) + 300 * k, "o": prices[0] if k == 0 else p, "h": p + 0.1, "l": p - 0.1, "c": p, "v": 10})
    return cs


def test_daily_trend_up_down_and_ignores_todays_candle():
    assert tr.daily_trend(daily(1), TODAY)["trend"] == "Up"
    assert tr.daily_trend(daily(-0.5), TODAY)["trend"] == "Down"
    assert tr.daily_trend(daily(0), TODAY)["trend"] == "Sideways"
    with_today = daily(1) + [{"t": ts(TODAY), "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]
    r = tr.daily_trend(with_today, TODAY)
    assert r["price"] == 179 and r["asof"] == "2026-12-06"
    assert tr.daily_trend(daily(1, 20), TODAY) is None


def test_open_trend_and_the_945_cutoff():
    up = tr.open_trend(five([101, 101.5, 102, 102.5, 103, 103.5, 90, 90]), TODAY, 9 * 60 + 45)
    assert up["trend"] == "Up" and up["price"] == 103.5 and up["asof"] == "09:45"          # candles after 09:45 are ignored
    assert round(up["gap"], 2) == 1.0 and round(up["change"], 2) == 3.5
    assert tr.open_trend(five([99, 98.5, 98]), TODAY)["trend"] == "Down"
    assert tr.open_trend(five([101, 103, 101.5]), TODAY)["trend"] == "Sideways"            # above the open but under VWAP
    assert tr.open_trend(five([]), TODAY) is None                                            # nothing traded today (holiday / before open)


def rows(trends):
    return [{"symbol": s, "weight": w, "data": None if t is None else {"trend": t, "change": 1.0}}
            for (s, w), t in zip(tr.STOCKS.items(), trends)]


def test_overall_is_weighted_by_index_share():
    # only HDFC Bank, ICICI and Reliance up (30 of 55.2 weight), the other seven down -> balance slightly positive, still Mixed
    o = tr.overall(rows(["Up"] * 3 + ["Down"] * 7))
    assert o["counts"] == {"Up": 3, "Down": 7, "Sideways": 0} and o["lean"] == "Mixed" and o["score"] > 0
    assert tr.overall(rows(["Up"] * 10))["lean"] == "Bullish"
    assert tr.overall(rows(["Down"] * 10))["lean"] == "Bearish"
    o = tr.overall(rows([None] * 8 + ["Up", "Up"]))
    assert o["lean"] == "Not enough data" and len(o["missing"]) == 8


def test_points_and_report_text():
    r = rows(["Up"] * 10)
    assert round(tr.points_from(r, 20000)) == round(sum(tr.STOCKS.values()) * 20000 / 10000)
    assert tr.points_from(r, None) is None
    full = [{"symbol": "HDFCBANK", "weight": 13, "data": {"trend": "Up", "price": 800, "change": 1.2, "vwap": 795, "week": 2}}, {"symbol": "M&M", "weight": 2.5, "data": None}]
    d = {"mode": "intraday", "date": TODAY, "cutoff": 585, "asof": "09:45", "rows": full, "overall": tr.overall(full), "points": 12.0,
         "nifty": {"price": 25000, "change": 0.4, "trend": "Up"}}
    text = tr.build_report(d)
    assert "30 MINUTES AFTER OPEN" in text and "HDFCBANK 800.00 (+1.20%) · above VWAP" in text and "M&M: n/a" in text and "+12 points" in text
    d.update(mode="daily", cutoff=None, points=None)
    assert "PRE-MARKET TREND" in tr.build_report(d) and "week +2.00%" in tr.build_report(d)


def test_collect_survives_a_failing_stock(monkeypatch):
    monkeypatch.setattr(tr, "CALL_GAP", 0)

    def fetch(sym, interval, days):
        if sym == "SBIN.NS":
            raise RuntimeError("throttled")
        assert interval == "1d" and (sym == "^NSEI" or sym.endswith(".NS"))
        return daily(1)
    d = asyncio.run(tr.collect("daily", now=dt.datetime(2026, 12, 7, 9, 0, tzinfo=IST), fetch=fetch))
    assert d["overall"]["missing"] == ["SBIN"] and d["overall"]["lean"] == "Bullish" and d["nifty"]["trend"] == "Up" and len(d["rows"]) == 10


def test_next_run_picks_900_then_945_and_skips_the_weekend():
    at = lambda d, h, m: dt.datetime(2026, 12, d, h, m, tzinfo=IST)
    assert tr.next_run(at(7, 8, 0)) == (3600, "pre")
    assert tr.next_run(at(7, 9, 1)) == (44 * 60, "open")
    wait, kind = tr.next_run(at(4, 10, 0))                       # Friday 10:00 -> Monday 09:00
    assert kind == "pre" and wait == (at(7, 9, 0) - at(4, 10, 0)).total_seconds()


def test_nothing_is_sent_without_data(monkeypatch):
    sent = []

    async def collect(*a, **k):
        return {"rows": rows([None] * 10)}

    async def note(*a, **k):
        sent.append(a)
        return True
    monkeypatch.setattr(tr, "collect", collect)
    monkeypatch.setattr(tr.notify, "notify", note)
    assert asyncio.run(tr.send(None, "open", TODAY)) is False and sent == []


def test_alert_kind_exists_and_is_on():
    assert "trend" in notify.KINDS and notify.DEFAULTS["trend"] is True


def mv(symbol, weight, change):
    return {"symbol": symbol, "weight": weight, "data": None if change is None else {"trend": "Up", "change": change, "price": 1, "vwap": 1}}


def test_movers_are_ordered_by_nifty_points():
    r = tr.add_points([mv("A", 2.0, 1.0), mv("B", 10.0, -1.0), mv("C", 5.0, None), mv("D", 5.0, 1.0)], 20000)
    assert [x["symbol"] for x in r] == ["B", "D", "A", "C"]
    assert [x["points"] for x in r] == [-20.0, 10.0, 4.0, None]
    d = {"mode": "intraday", "date": TODAY, "cutoff": 585, "asof": "09:45", "rows": r[:3], "overall": tr.overall(r), "points": -6.0, "nifty": None,
         "flag": "Nifty is up but 7 of 10 heavyweights are down."}
    text = tr.build_report(d)
    assert text.index("B -20 pts") < text.index("D +10 pts") and "\u26a0 Nifty is up but 7 of 10" in text


def test_disagreement_flag():
    down7 = [mv(str(i), 1, -1.0) for i in range(7)] + [mv("x", 1, 1.0) for _ in range(3)]
    up = {"change": 0.4}
    assert tr.disagreement(down7, up, -5) == "Nifty is up but 7 of 10 heavyweights are down."
    assert tr.disagreement(down7, {"change": -0.4}, -5) is None                    # they agree
    assert tr.disagreement(down7, {"change": 0.05}, -50) is None                   # the Nifty is flat: nothing to flag
    mixed = [mv("a", 1, 1.0), mv("b", 1, -1.0)]
    assert "pulled it down by about 30 points" in tr.disagreement(mixed, up, -30)
    assert "pulled it up by about 30 points" in tr.disagreement(mixed, {"change": -0.4}, 30)
    assert tr.disagreement(mixed, up, -10) is None and tr.disagreement(mixed, up, 40) is None and tr.disagreement(mixed, None, -40) is None
