"""EMA 9/21: crossover, retest of the 9 EMA, break of the retest candle on the next candle; the three targets."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cpr_backtest as cb
import ema_cross as ec

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def candle(day, i, o, h, l, c):
    t = dt.datetime(2026, 11, day, 9, 15, tzinfo=IST) + dt.timedelta(minutes=5 * i)
    return {"t": int(t.timestamp()), "o": o, "h": h, "l": l, "c": c, "v": 100}


def falling(day):
    """A falling session, so the 9 EMA is under the 21 when the next one starts."""
    return [candle(day, i, 200 - i, 200.5 - i, 198.5 - i, 199 - i) for i in range(30)]


def up_day():
    """A rise that crosses the 9 EMA over the 21, then the pullback and what follows."""
    return [candle(5, i, 170 + 4 * i, 175 + 4 * i, 169.5 + 4 * i, 174 + 4 * i) for i in range(10)]


def story(dip_to="ema9", tail=(), pullback=(-1.0, -0.5), wait=False, rise=0):
    """(candles, crossover candle, stop low): the pullback dips to the 9 EMA (or through the 21), then price breaks out. pullback: its (open, close) from the last
    close (the second above the first: green). wait: a quiet candle between the retest and the break."""
    base = falling(3) + falling(4) + up_day()
    cross = next(c for c in base if c["t"] in ec.crosses(base))
    fast, slow = ec._lines(base)
    low = fast[-1] - 0.2 if dip_to == "ema9" else slow[-1] - 5
    last = base[-1]["c"]
    base.append(candle(5, 10, last + pullback[0], last + 0.5, low, last + pullback[1]))          # the pullback
    if wait:
        base.append(candle(5, 11, last - 1, last, last - 1.5, last - 1.2))                       # red: does not break, is no retest
    n = len(base) - 60
    base.append(candle(5, n, last, last + 12, last - 1, last + 10))                              # the break upwards
    base += [candle(5, n + 1 + j, *row) for j, row in enumerate(tail)]
    return base, cross, low


def test_entry_is_the_retest_candles_high_with_the_stop_under_it():
    candles, cross, low = story()
    level = candles[-2]["h"]
    assert candles[-1]["h"] > level
    got = ec.signals(candles, 1.0)
    assert len(got) == 1 and got[0]["dir"] == 1 and got[0]["breakout_t"] == cross["t"]
    assert got[0]["rule_stop"] == low - 1.0
    assert got[0]["fill"] == max(level, candles[-1]["o"])
    assert got[0]["t"] == candles[-2]["t"]                                             # the candle before the entry candle


def test_the_retest_candle_must_be_green_and_close_above_the_9_ema():
    assert ec.signals(story(pullback=(-0.5, -1.0))[0], 1.0) == []                      # red
    candles, _, low = story()
    candles[-2].update(o=low + 0.01, c=low + 0.05)                                     # green, but closes under the 9 EMA
    assert candles[-2]["c"] < ec._lines(candles[:-1])[0][-1]
    assert ec.signals(candles, 1.0) == []


def test_only_the_next_candle_may_enter():
    assert ec.signals(story(wait=True)[0], 1.0) == []


def test_a_red_crossover_candle_gives_no_setup():
    candles, cross, _ = story()
    cross["o"] = cross["c"] + 0.5
    assert ec.signals(candles, 1.0) == []


def test_a_put_is_the_mirror_image():
    candles, _, low = story()
    flipped = [{**c, "o": 1000 - c["o"], "h": 1000 - c["l"], "l": 1000 - c["h"], "c": 1000 - c["c"]} for c in candles]
    got = ec.signals(flipped, 1.0)
    assert len(got) == 1 and got[0]["dir"] == -1
    assert got[0]["fill"] == min(flipped[-2]["l"], flipped[-1]["o"]) and abs(got[0]["rule_stop"] - (1000 - low + 1.0)) < 1e-9


def test_a_pullback_through_the_21_ema_ends_the_setup():
    candles, _, _ = story("ema21")
    assert ec.signals(candles, 1.0) == []


def test_no_entry_without_a_retest():
    candles = falling(3) + falling(4) + up_day()
    assert ec.signals(candles, 1.0) == []


def test_signals_do_not_use_later_candles():
    candles, _, _ = story()
    full = ec.signals(candles, 1.0)
    for n in range(61, len(candles) + 1):
        part = ec.signals(candles[:n], 1.0)
        assert part == [s for s in full if s["t"] < candles[n - 1]["t"]]


def run(candles, **kw):
    cfg = cb.Settings(**{"strategy": "ema", "stop_mode": "rule", "target_mode": "cross", "max_trades": 3, **kw})
    return cb.simulate(candles, "NIFTY", 1, 0.0, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)["trades"]


def test_the_next_crossover_closes_the_trade():
    down = [(200 - 6 * j, 201 - 6 * j, 193 - 6 * j, 194 - 6 * j) for j in range(12)]
    candles, cross, low = story(tail=down)
    got = run(candles, ema_buffer=100)                                              # a far stop, so the crossover is what ends it
    assert got[0]["why"] == "EMA cross" and got[0]["exit_on"] == "the next EMA 9/21 crossover"
    assert got[0]["target"] is None and ec.crosses(candles)[got[0]["exit_t"]] == -1


def test_fixed_points_and_the_other_filters_are_off():
    candles, _, _ = story(tail=[(212, 260, 211, 255)])
    got = run(candles, target_mode="points", target_pts=20, room_min=999, r2_on=True, r2_pts=999)
    assert got[0]["why"] == "Target" and got[0]["points"] == 20


def test_the_request_accepts_only_the_three_targets_for_ema():
    import asyncio
    import pytest
    for strategy, target in (("ema", "rr"), ("cpr", "cross")):
        req = cb.BacktestReq(symbols=["NIFTY"], start=dt.date(2026, 11, 1), end=dt.date(2026, 11, 5), strategy=strategy, target_mode=target)
        with pytest.raises(cb.HTTPException):
            asyncio.run(cb.backtest(req))


def test_the_trade_chart_of_an_ema_run_has_both_lines():
    candles, _, _ = story()
    run_of = {"bars": candles, "levels": {}, "weighted": False, "tf": 5}
    got = cb.day_chart({**run_of, "strategy": "ema"}, "2026-11-05")
    fast, slow = ec._lines(candles)
    assert [x["t"] for x in got["ema"]] == [c["t"] for c in got["candles"]]
    assert got["ema"][-1]["fast"] == round(fast[-1], 2) and got["ema"][-1]["slow"] == round(slow[-1], 2)
    assert cb.day_chart({**run_of, "strategy": "cpr"}, "2026-11-05")["ema"] is None
