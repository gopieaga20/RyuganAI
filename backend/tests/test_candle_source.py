"""Which broker a candle fetch goes to (candle_source.py), Upstox's answers, the fallback limit, and the indices' place in Angel's queue."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import angel_broker as ab
import candle_source as cs

ROW = ["2026-12-15T09:20:00+05:30", 10, 11, 9, 10.5, 1000, 0]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setenv("UPSTOX_ANALYTICS_TOKEN", "test-token")
    monkeypatch.setattr(cs, "_bad_until", 0.0)
    monkeypatch.setattr(cs, "_problem", None)
    monkeypatch.setattr(cs, "_past", {})
    monkeypatch.setattr(cs, "_keys", {})
    monkeypatch.setattr(cs, "MIN_GAP_S", 0)
    cs._fallbacks.clear()
    cs.set_instruments([{"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TCS", "instrument_key": "NSE_EQ|INE1"},
                        {"segment": "NSE_FO", "instrument_type": "CE", "trading_symbol": "X", "instrument_key": "NSE_FO|1"}])


def angel(calls):
    return lambda *a: calls.append(a) or ["angel"]


def test_indices_and_no_token_go_to_angel_stocks_to_upstox(monkeypatch):
    calls = []
    monkeypatch.setattr(cs, "upstox_candles", lambda *a: ["upstox"])
    fetch = cs.fetcher(angel(calls))
    assert fetch("TCS.NS", "5m", 15) == ["upstox"] and fetch("^NSEI", "5m", 15) == ["angel"] and fetch("^BSESN", "1m", 9) == ["angel"]
    monkeypatch.setenv("UPSTOX_ANALYTICS_TOKEN", "")
    assert fetch("TCS.NS", "5m", 15) == ["angel"]
    assert [c[0] for c in calls] == ["^NSEI", "^BSESN", "TCS.NS"]


def test_a_failing_upstox_falls_back_only_a_few_times_a_minute(monkeypatch):
    def broken(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(cs, "upstox_candles", broken)
    calls = []
    fetch = cs.fetcher(angel(calls))
    got = [fetch("TCS.NS", "5m", 15) for _ in range(cs.FALLBACK_PER_MIN + 5)]
    assert len(calls) == cs.FALLBACK_PER_MIN and got[-1] is None and "failing" in cs.problem()
    assert fetch("^NSEI", "5m", 15) == ["angel"]                                  # an index is never held back


def test_a_refused_token_is_not_retried_at_once(monkeypatch):
    tried = []

    def refused(*a):
        tried.append(a)
        raise cs.TokenRefused("Upstox refused the Analytics Token (expired or wrong)")
    monkeypatch.setattr(cs, "upstox_candles", refused)
    fetch = cs.fetcher(angel([]))
    assert fetch("TCS.NS", "5m", 15) == ["angel"] and fetch("TCS.NS", "5m", 15) == ["angel"]
    assert len(tried) == 1 and "Token" in cs.problem()


def test_earlier_days_are_asked_once_a_day_and_today_every_time(monkeypatch):
    paths = []

    def call(path):
        paths.append(path)
        day = "2026-12-15" if path.startswith("intraday") else "2026-12-14"
        return cs.parse([[ROW[0].replace("2026-12-15", day), *ROW[1:]]])
    monkeypatch.setattr(cs, "_call", call)
    today = dt.date(2026, 12, 15)
    first = cs.upstox_candles("TCS.NS", "5m", 15, today)
    cs.upstox_candles("TCS.NS", "5m", 15, today)
    assert paths == ["NSE_EQ%7CINE1/minutes/5/2026-12-14/2026-11-30", "intraday/NSE_EQ%7CINE1/minutes/5", "intraday/NSE_EQ%7CINE1/minutes/5"]
    assert [c["t"] for c in first] == sorted(c["t"] for c in first) and len(first) == 2 and first[-1]["v"] == 1000
    assert cs.upstox_candles("NOPE.NS", "5m", 15, today) == []


def test_index_calls_do_not_wait_behind_a_queue_of_stocks(monkeypatch):
    clock, naps = {"t": 100.0}, []

    def nap(s):
        naps.append(s)
        clock["t"] += s
    monkeypatch.setattr(ab.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(ab, "_nap", nap)
    monkeypatch.setattr(ab, "_next_call_at", 100.0 + 3 * ab._MIN_GAP_S)           # three turns already taken
    ab._pace(first=False)                                                          # a stock waits for its turn to come near
    assert len(naps) > 1 and clock["t"] == pytest.approx(100.0 + 3 * ab._MIN_GAP_S)
    naps.clear()
    monkeypatch.setattr(ab, "_next_call_at", clock["t"] + 3 * ab._MIN_GAP_S)
    ab._pace(first=True)                                                           # an index books the next turn at once
    assert len(naps) == 1
