import datetime as dt
import asyncio

import pytest

import autotrader
import daily_jobs
import notify
import signal_followup as sf

DAY = dt.datetime(2026, 12, 9, tzinfo=autotrader.IST)
T = lambda h, m: int(DAY.replace(hour=h, minute=m).timestamp())


def candle(h, m, hi, lo):
    return {"t": T(h, m), "o": (hi + lo) / 2, "h": hi, "l": lo, "c": (hi + lo) / 2}


def test_levels_from_atr():
    assert sf.levels_from_atr(100, 1, 2) == (98, 102)
    assert sf.levels_from_atr(100, -1, 2) == (102, 98)
    assert sf.levels_from_atr(100, 1, 0) is None


def test_target_first_then_stop_for_a_ce_signal():
    cs = [candle(10, 0, 101, 99.5), candle(10, 1, 103, 100), candle(10, 2, 100, 97)]
    r = sf.evaluate(cs, 1, 98, 102.5, T(10, 0))
    assert (r["status"], r["t"], r["price"]) == ("TARGET", T(10, 1), 102.5)


def test_stop_and_target_in_one_candle_counts_the_stop():
    r = sf.evaluate([candle(10, 1, 105, 95)], 1, 98, 102, T(10, 0))
    assert r["status"] == "STOP"


def test_pe_signal_works_downwards_and_ignores_candles_before_the_entry():
    cs = [candle(9, 59, 90, 80), candle(10, 1, 100.5, 99), candle(10, 2, 99, 96.9)]
    r = sf.evaluate(cs, -1, 101, 97, T(10, 0))
    assert (r["status"], r["t"]) == ("TARGET", T(10, 2))


def test_nothing_reached_is_pending_and_the_squareoff_ends_the_watch():
    assert sf.evaluate([candle(10, 1, 101, 99)], 1, 98, 102, T(10, 0)) is None
    assert sf.evaluate([candle(15, 20, 110, 100)], 1, 98, 102, T(10, 0), until=T(15, 15)) is None


def row(status, d=1, hit=None, symbol="NIFTY 50"):
    return {"key": "k", "source": "VWAP + S/R", "symbol": symbol, "dir": d, "entry": 25000, "stop": 24950, "target": 25100, "entry_t": T(10, 0),
            "status": status, "hit_t": T(10, 20) if hit else None, "hit_price": hit}


def test_result_text_for_target_and_stop():
    t = sf.result_text(row("TARGET", 1, 25100))
    assert "TARGET HIT" in t and "BUY CE · NIFTY 50" in t and "+100.0 points" in t and "10:20" in t
    s = sf.result_text(row("STOP", -1, 24950))
    assert "STOP-LOSS HIT" in s and "BUY PE" in s and "-50.0 points" in s


def test_summary_lists_target_stop_and_pending():
    t = sf.summary_text([row("TARGET", 1, 25100), row("STOP", 1, 24950, "BANK NIFTY"), row("PENDING", -1, None, "RELIANCE")], DAY.date())
    assert "3 sent · 1 target hit · 1 stop-loss hit · 1 pending" in t
    assert "✅ BUY CE NIFTY 50" in t and "❌ BUY CE BANK NIFTY" in t and "⏳ BUY PE RELIANCE" in t and "15:15" in t


def test_new_kind_and_job_exist():
    assert "results" in notify.KINDS and notify.DEFAULTS["results"] is True
    assert "signal_summary" in daily_jobs.JOBS


class FakePool:
    def __init__(self):
        self.rows, self.executed = [], []

    def acquire(self):
        pool = self

        class C:
            async def __aenter__(s):
                return s

            async def __aexit__(s, *a):
                return False

            async def fetch(s, sql, *a):
                return list(pool.rows)

            async def execute(s, sql, *a):
                pool.executed.append((sql.split()[0] + " " + sql.split()[1], a))
        return C()


def test_check_sends_once_and_records_the_result(monkeypatch):
    pool, sent = FakePool(), []
    pool.rows = [{"id": 1, "key": "k1", "day": DAY.date(), "source": "VWAP + S/R", "symbol": "NIFTY 50", "dir": 1, "entry": 25000, "stop": 24950, "target": 25100, "entry_t": T(10, 0), "status": "PENDING"},
                 {"id": 2, "key": "k2", "day": DAY.date(), "source": "VWAP + S/R", "symbol": "SBIN", "dir": 1, "entry": 800, "stop": 790, "target": 820, "entry_t": T(10, 0), "status": "PENDING"}]
    candles = {"NIFTY 50": [candle(10, 5, 25110, 25000)], "SBIN": [candle(10, 5, 805, 799)]}

    async def hook(symbol):
        return candles[symbol]

    async def fake_notify(pool_, kind, text, key=None):
        sent.append((kind, key, text))
        return True
    monkeypatch.setitem(sf.hooks, "candles", hook)
    monkeypatch.setattr(sf.notify, "notify", fake_notify)
    done = asyncio.run(sf.check(pool, DAY.replace(hour=11)))
    assert [r["symbol"] for r in done] == ["NIFTY 50"]                 # SBIN is still pending
    assert sent[0][0] == "results" and sent[0][1] == "result:k1" and "TARGET HIT" in sent[0][2]
    assert any(e[0] == "UPDATE signal_watch" and e[1][1] == "TARGET" for e in pool.executed)
