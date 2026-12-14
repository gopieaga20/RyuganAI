"""Today's pivots (premarket.day_levels), the watchlist message, and the strategies a symbol's chart shows."""
import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import premarket
import strategy_live as sl

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.date(2026, 11, 5)


def day(d, h, l, c):
    return {"t": int(dt.datetime(2026, 11, d, tzinfo=IST).timestamp()), "o": c, "h": h, "l": l, "c": c, "v": 1}


def test_the_levels_come_from_the_last_session_before_today():
    asked = []

    async def history(sym, days, interval):
        asked.append((sym, interval))
        return [day(3, 90, 80, 85), day(4, 110, 90, 100), day(5, 200, 100, 150)]       # today's forming candle is left out
    premarket._levels_cache.clear()
    got = asyncio.run(premarket.day_levels("X.NS", TODAY, history))
    assert (got["date"], got["P"], got["R1"], got["S1"], got["R2"], got["S2"]) == ("04 Nov", 100.0, 110.0, 90.0, 120.0, 80.0)
    asyncio.run(premarket.day_levels("X.NS", TODAY, history))
    assert asked == [("X.NS", "1d")]                                                  # once a day


def test_a_long_watchlist_is_split_into_messages_telegram_accepts():
    row = {"date": "04 Nov", "c": 100.0, "P": 100.0, "R1": 110.0, "S1": 90.0, "R2": 120.0, "S2": 80.0}
    got = premarket.levels_messages([(f"STOCK{i}", row) for i in range(80)] + [("NODATA", None)], TODAY)
    assert len(got) > 1 and all(len(m) <= premarket.MAX_LEN for m in got)
    assert "S2 80.0 · S1 90.0 · P 100.0 · R1 110.0 · R2 120.0" in got[0] and "NODATA: n/a" in got[-1]
    assert sum(m.count("STOCK LEVELS") for m in got) == len(got) and premarket.levels_messages([], TODAY) == []


def test_a_stocks_chart_shows_every_approved_strategy_and_the_chosen_ones(monkeypatch):
    state = {"strategies": [{"name": "A", "settings": "sa", "tf": 5, "approved": True}, {"name": "B", "settings": "sb", "tf": 1, "approved": False}], "symbols": {}}

    async def load(pool):
        return state
    monkeypatch.setattr(sl, "load", load)
    monkeypatch.setattr(sl, "pickable", lambda e, und: True)
    assert asyncio.run(sl.chart_runs(None, "RELIANCE")) == [("A", "sa", 5)]
    state["symbols"] = {"RELIANCE": {"strategies": ["B"], "paper": False, "alert": True}}
    assert asyncio.run(sl.chart_runs(None, "RELIANCE")) == [("A", "sa", 5), ("B", "sb", 1)]
    state["symbols"] = {"RELIANCE": {"strategies": [], "paper": False, "alert": False}}
    assert asyncio.run(sl.chart_runs(None, "RELIANCE")) == [("A", "sa", 5)]
