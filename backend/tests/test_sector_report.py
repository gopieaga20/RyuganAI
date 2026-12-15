"""The 09:15 sector report (sector_report.py)."""
import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import candle_source
import daily_jobs
import notify
import premarket
import sector_report as sr

DAY = dt.date(2026, 12, 15)
MS = str(int(dt.datetime(2026, 12, 15, 9, 15, tzinfo=candle_source.IST).timestamp() * 1000))


def q(price, pct):
    return {"price": price, "change_pct": pct, "day": DAY}


def test_a_quote_gives_the_change_from_yesterdays_close():
    out = sr.quote_of({"last_price": 101.0, "net_change": 1.0, "last_trade_time": MS})
    assert out["change_pct"] == pytest.approx(1.0) and out["day"] == DAY
    assert sr.quote_of({"last_price": None, "net_change": 1.0}) is None


def test_sectors_are_ranked_with_yesterday_and_five_days():
    text = sr.build({"date": DAY, "nifty": q(25000, 0.2), "vix": None,
                     "sectors": [("Metal", q(99, -1.0), [100, 100, 100, 100, 100]), ("IT", q(110, 2.0), [100, 101, 102, 103, 104, 105])],
                     "stocks": [("TCS", 1.5), ("SBIN", -0.5), ("ITC", 0.0)]})
    assert text.index("IT: +2.00%") < text.index("Metal: -1.00%")
    assert "IT: +2.00% | +0.96% | +8.91%" in text and "1 of 2 sectors up." in text
    assert "1 up, 1 down" in text and "Top up: TCS +1.50%" in text and "Top down: SBIN -0.50%" in text
    assert "not advice" in text and len(text) < premarket.MAX_LEN


def test_old_prices_are_not_sent(monkeypatch):
    monkeypatch.setenv("UPSTOX_ANALYTICS_TOKEN", "test-token")
    monkeypatch.setattr(candle_source, "instrument_key", lambda s: None)
    monkeypatch.setattr(sr, "_quotes", lambda keys: {sr.NIFTY: {"price": 1, "change_pct": 0, "day": DAY - dt.timedelta(days=1)}})
    with pytest.raises(RuntimeError, match="no prices of today"):
        sr._collect(DAY, fresh=True)


def test_it_is_sent_only_when_wanted_and_not_on_a_holiday(monkeypatch):
    sent, flags = [], {"wanted": False, "open": True}

    async def wanted(_pool, kind):
        return flags["wanted"]

    async def should_send(today):
        return flags["open"], ""

    async def report(_pool, kind, text):
        sent.append((kind, text))
        return daily_jobs.SENT

    async def collect(today, fresh=True):
        return {"date": today, "sectors": [], "stocks": []}

    monkeypatch.setattr(notify, "wanted", wanted)
    monkeypatch.setattr(notify, "report", report)
    monkeypatch.setattr(premarket, "should_send", should_send)
    monkeypatch.setattr(sr, "collect", collect)
    assert asyncio.run(sr.daily(None, DAY)) == daily_jobs.OFF
    flags.update(wanted=True, open=False)
    assert asyncio.run(sr.daily(None, DAY)) == daily_jobs.HOLIDAY and not sent
    flags["open"] = True
    assert asyncio.run(sr.daily(None, DAY)) == daily_jobs.SENT and sent[0][0] == "sector"
    assert daily_jobs.JOBS["sector"][1] == (9, 15)
