"""EMA 9 + VWMA 20: crossover, retest of the 9 EMA, break of the retest candle; out at a close past the VWMA."""
import asyncio
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cpr_backtest as cb
import ema_vwma as ev

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def bar(day, i, o, h, l, c, v=1000):
    return {"t": int(dt.datetime(2026, 11, day, 9, 15, tzinfo=IST).timestamp()) + i * 300, "o": o, "h": h, "l": l, "c": c, "v": v}


def flat(day, n=40, at=100.0):
    return [bar(day, i, at, at + 1, at - 1, at) for i in range(n)]


def day(today, d=1, n=5):
    """Four quiet sessions around 100, then `today` as offsets from 100 (mirrored for d = -1)."""
    out = [c for k in (2, 3, 4) for c in flat(k)]
    for i, (o, h, l, c) in enumerate(today):
        o, h, l, c = (100 + d * x for x in (o, h, l, c))
        out.append(bar(n, i, o, max(h, l), min(h, l), c))
    return out


# three candles under the lines, a green breakout, a green retest of the 9 EMA, the break of its high, a run up, then a close under the VWMA
SETUP = [(0, 1, -1, 0), (0, 1, -5, -4), (-4, -3, -6, -5), (-5, -3, -6, -4), (-4, 15, -4, 14),
         (9, 12, 1, 11), (11, 16, 10, 15), (15, 22, 14, 21), (21, 22, -8, -6), (-6, -5, -7, -6)]


def test_signals_ce_and_pe_mirror():
    for d in (1, -1):
        bars = day(SETUP, d)
        got = [s for s in ev.signals(bars, 2.0) if s["dir"] == d]
        assert len(got) == 1
        today = bars[-len(SETUP):]
        s = got[0]
        assert s["breakout_t"] == today[4]["t"] and s["retest_t"] == today[5]["t"] and s["t"] == today[5]["t"]
        assert s["fill"] == 100 + d * 12 and s["rule_stop"] == 100 + d * (-4) - d * 2


def test_close_through_the_vwma_cancels_but_a_wick_does_not():
    wick = SETUP[:5] + [(9, 10, -20, 11)] + SETUP[6:]
    assert [s["dir"] for s in ev.signals(day(wick), 2.0)].count(1) == 1
    closed = SETUP[:5] + [(9, 10, -20, -15)] + SETUP[6:]
    assert not [s for s in ev.signals(day(closed), 2.0) if s["dir"] == 1 and s["breakout_t"] == day(closed)[-len(closed) + 4]["t"]]


def test_no_volume_no_signals_and_future_volume_is_used():
    bars = [{**c, "v": 0} for c in day(SETUP)]
    assert ev.signals(bars) == []
    assert ev.signals([{**c, "fv": 1000} for c in bars])


def test_simulate_exits_on_a_close_past_the_vwma():
    bars = day(SETUP)
    cfg = cb.Settings(strategy="vwma", stop_mode="rule", target_mode="none", max_trades=3, first_entry="09:30", vwma_buffer=20)
    got = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)["trades"]
    assert len(got) == 1
    t = got[0]
    assert t["why"] == "VWMA close" and t["entry"] == 112 and t["exit"] == 94 and t["target"] is None
    assert t["exit_on"] == "a candle closing past the VWMA"


def test_index_volume_adds_the_futures_volume(monkeypatch):
    asked = []

    async def history(symbol, days, interval="5m"):
        asked.append((symbol, days))
        return [bar(5, 0, 1, 1, 1, 1, 77)]

    monkeypatch.setitem(cb.hooks, "history", history)
    monkeypatch.setitem(cb.hooks, "future", lambda u: "NIFTY29DEC26FUT" if u == "NIFTY" else None)
    cb._volume_cache.clear()
    spot = [bar(5, 0, 1, 1, 1, 1, 0), bar(5, 1, 1, 1, 1, 1, 0)]
    assert [c["fv"] for c in asyncio.run(cb.index_volume(spot, "NIFTY", 400))] == [77, 0]
    assert asked == [("NIFTY29DEC26FUT", cb.FUTURE_DAYS)]
    assert asyncio.run(cb.index_volume(spot, "RELIANCE", 10)) is spot
    assert cb.resample([{**spot[0], "fv": 5}, {**spot[1], "fv": 6}], 10)[0]["fv"] == 11


def test_day_chart_has_the_two_lines():
    bars = day(SETUP)
    run_of = {"bars": bars, "levels": {}, "weighted": False, "tf": 5}
    got = cb.day_chart({**run_of, "strategy": "vwma"}, "2026-11-05")
    assert [p["t"] for p in got["vwma"]] == [c["t"] for c in got["candles"]]
    assert cb.day_chart({**run_of, "strategy": "cpr"}, "2026-11-05")["vwma"] is None


def test_without_a_1515_candle_the_exit_is_the_last_price_before_it():
    holding = [(21 + k / 10, 22 + k / 10, 20 + k / 10, 21 + k / 10) for k in range(64)]        # up to the 15:10 candle, above the VWMA
    bars = day(SETUP[:8] + holding) + [bar(5, 74, 150, 150, 150, 150)]                          # then only the 15:25 print
    cfg = cb.Settings(strategy="vwma", stop_mode="rule", target_mode="none", max_trades=1, first_entry="09:30", vwma_buffer=20)
    t = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)["trades"][0]
    assert (t["why"], t["exit"], t["exit_t"]) == ("15:15", bars[-2]["c"], bars[-2]["t"])
    with_candle = bars[:-1] + [bar(5, 72, 140, 141, 139, 140), bars[-1]]                        # a 15:15 candle: out at its open, as before
    t = cb.simulate(with_candle, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)["trades"][0]
    assert (t["why"], t["exit"]) == ("15:15", 140)
