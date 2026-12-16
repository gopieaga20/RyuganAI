"""The intraday scan (confluence.py): each step of the rules, the open-interest check, the ranking and the hit rate."""
import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth
import confluence as cf
import notify

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LIMITS = {"atr_pct_min": 0.1, "atr_pct_max": 2.0, "min_avg_volume": 10000}


def bar(day, n, o, c, v=20000, h=None, l=None):
    t = int(dt.datetime(2026, 12, day, 9, 15, tzinfo=IST).timestamp()) + n * 300
    return {"t": t, "o": o, "h": h if h is not None else max(o, c) + 0.3, "l": l if l is not None else min(o, c) - 0.3, "c": c, "v": v}


def climbing(last_volume=40000, sign=1):
    out = [bar(10, i, 1000.0 + (i % 2) * 0.5, 1000.5 - (i % 2) * 0.5) for i in range(75)]
    out[40] = bar(10, 40, 1000.0, 1000.5, h=1009.5)                 # yesterday's high: the band the last bar breaks
    for i in range(20):
        out.append(bar(11, i, 1000.0 + i * 0.4, 1000.4 + i * 0.4))
    out.append(bar(11, 20, 1008.0, 1011.0, last_volume))
    if sign < 0:
        out = [{**c, "o": 2000 - c["o"], "h": 2000 - c["l"], "l": 2000 - c["h"], "c": 2000 - c["c"]} for c in out]
    return out


def test_a_break_above_the_bands_on_volume_is_a_ce_with_levels_from_the_atr():
    bars = climbing()
    r = cf.evaluate(bars, LIMITS)
    a = cf.atr(bars)
    assert r["side"] == "CE" and r["entry_low"] == round(1011 - 0.1 * a, 2) and r["entry_high"] == round(1011 + 0.1 * a, 2)
    assert r["invalidation"] == round(1011 - 0.6 * a, 2) and r["target_1"] == round(1011 + 1.1 * a, 2) and r["rr"] == 1.83
    assert r["score"] == sum(n for _, n in r["parts"]) and ("room to target", 15) in r["parts"]


def test_the_mirror_is_a_pe():
    r = cf.evaluate(climbing(sign=-1), LIMITS)
    assert r["side"] == "PE" and r["target_1"] < r["entry_low"] < r["entry_high"] < r["invalidation"]


def test_each_step_can_reject():
    assert "relative volume" in cf.evaluate(climbing(last_volume=10000), LIMITS)["reject"]
    assert "average volume" in cf.evaluate(climbing(), {**LIMITS, "min_avg_volume": 10 ** 9})["reject"]
    assert "ATR is" in cf.evaluate(climbing(), {**LIMITS, "atr_pct_min": 1.5})["reject"]
    flat = [bar(10, i, 1000.0 + (i % 2), 1001.0 - (i % 2)) for i in range(60)]
    assert "efficiency" in cf.evaluate(flat, LIMITS)["reject"]
    assert cf.evaluate(flat[:10], LIMITS)["reject"] == "not enough closed candles"


def test_the_bar_still_forming_is_dropped():
    bars = climbing()
    assert cf.closed(bars, bars[-1]["t"] + 299)[-1] is bars[-2]
    assert cf.closed(bars, bars[-1]["t"] + 300)[-1] is bars[-1]


def test_a_band_is_broken_only_by_the_bar_that_crosses_it():
    bars = climbing()
    after = bars + [bar(11, 21, 1011.0, 1011.4, 40000)]
    assert not any("broken" in t for t, _ in cf.evaluate(after, LIMITS).get("parts", []))


CAND = {"dir": 1, "close": 1000.0, "entry_low": 999.0, "entry_high": 1001.0, "target_1": 1012.0}


def chain(calls, puts=None):
    strikes = [980, 990, 1000, 1010, 1020]
    puts = puts or [100] * 5
    return {"expiry": "31DEC2026", "rows": [{"strike": s, "ce": {"oi": c}, "pe": {"oi": p}} for s, c, p in zip(strikes, calls, puts)]}


def test_open_interest_walls_and_pcr():
    assert "4.0x" in cf.open_interest(CAND, chain([100, 100, 100, 400, 100]))["block"]
    warned = cf.open_interest(CAND, chain([100, 100, 100, 250, 100]))
    assert warned["points"] == -15 + 5 * (warned["pcr"] >= 0.7) and (warned["atm"], warned["otm"]) == (1000, 1010)
    assert cf.open_interest(CAND, chain([100] * 5))["points"] == 5                       # PCR 1.0 leans with a CE
    assert cf.open_interest(CAND, chain([100, 100, 100, 100, 900]))["points"] == 0       # past target_1: no wall; PCR 0.38 does not lean with a CE
    assert "unavailable" in cf.open_interest(CAND, None)["notes"][0]


def test_ranking_uses_score_then_hit_rate_then_name():
    row = lambda s, score, rate: {"symbol": s, "score": score, "hit": {"rate": rate}}
    out = cf.rank([row("C", 60, None), row("B", 60, 0.5), row("A", 60, 0.5), row("D", 70, 0.1), row("E", 60, 0.9)])
    assert [r["symbol"] for r in out] == ["D", "E", "A", "B", "C"] and out[0]["rank"] == 1


def test_hit_rate_counts_earlier_signals_of_the_same_side():
    bars = climbing()
    bars += [bar(11, 21, 1011.0, 1014.0, 20000, h=1015.0, l=1010.9), bar(11, 22, 1014.0, 1014.2), bar(11, 23, 1014.2, 1014.4)]
    out = cf.hit_rate(bars, LIMITS, 1)
    assert out["signals"] >= 1 and out["hits"] >= 1 and out["rate"] > 0
    assert cf.hit_rate(bars, LIMITS, -1) == {"hits": 0, "signals": 0, "rate": None}


def test_a_scan_ranks_the_passing_stocks_and_sends_each_once(monkeypatch):
    stored, sent = {}, []

    async def candles(symbol):
        return climbing(sign=-1 if symbol == "INFY" else 1)

    async def no_chain(und):
        raise RuntimeError("down")

    async def get_setting(_pool, key, default=""):
        return stored.get(key, default)

    async def set_setting(_pool, key, value):
        stored[key] = value

    async def wanted(_pool, kind):
        return True

    async def send(_pool, kind, text, key=None):
        sent.append(text)
        return True

    monkeypatch.setitem(cf.hooks, "candles", candles)
    monkeypatch.setitem(cf.hooks, "chain", no_chain)
    monkeypatch.setitem(cf.hooks, "has_options", lambda und: und != "NOFO")
    monkeypatch.setattr(auth, "get_setting", get_setting)
    monkeypatch.setattr(auth, "set_setting", set_setting)
    monkeypatch.setattr(notify, "wanted", wanted)
    monkeypatch.setattr(notify, "notify", send)
    followed = []

    async def register(_pool, key, source, symbol, d, entry, stop, target, entry_t):
        followed.append((symbol, d, entry, stop, target, entry_t))

    monkeypatch.setattr(cf.signal_followup, "register", register)
    now_ts = climbing()[-1]["t"] + 320
    result = asyncio.run(cf.scan(cf.stock_symbols(["NIFTY 50", "TCS", "INFY.NS", "NOFO"]), now_ts))
    assert [r["symbol"] for r in result["ce"]] == ["TCS"] and [r["symbol"] for r in result["pe"]] == ["INFY"]
    assert result["checked"] == 3 and "not an F&O" in result["rejected"]["NOFO"]
    now = dt.datetime.fromtimestamp(now_ts, IST)
    assert len(asyncio.run(cf.send_new(None, result, now))) == 2 and "UNDERLYING" in sent[0] and "NOT A VALIDATED SIGNAL" in sent[0]
    assert asyncio.run(cf.send_new(None, result, now)) == []
    assert [f[0] for f in followed] == ["TCS", "INFY"]                  # each sent pick is followed, once
    symbol, d, entry, stop, target, entry_t = followed[0]
    assert d == 1 and stop < entry < target and entry_t == result["ce"][0]["bar_t"] + cf.BAR
    assert asyncio.run(cf.send_new(None, result, now + dt.timedelta(days=1))) == []       # an old bar is never sent
