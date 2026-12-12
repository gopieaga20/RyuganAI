"""Fibonacci extension: the day's swing, a retracement to 0.618, the turn; half at 1.0 and the rest at 2.0."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cpr_backtest as cb
import fib_ext
import option_backtest as ob

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def bar(day, i, o, h, l, c):
    return {"t": int(dt.datetime(2026, 11, day, 9, 15, tzinfo=IST).timestamp()) + i * 300, "o": o, "h": h, "l": l, "c": c, "v": 1000}


def day(rows, d=1, n=5):
    """Candles as offsets from 1000 (mirrored for d = -1)."""
    out = []
    for i, (o, h, l, c) in enumerate(rows):
        o, h, l, c = (1000 + d * x for x in (o, h, l, c))
        out.append(bar(n, i, o, max(h, l), min(h, l), c))
    return out


# a rise from 0 to 100 (0.5 = 50, 0.618 = 61.8, 2.0 = 200), a dip to 55, a close back above 0.618, then a green candle closing above the one before
SETUP = [(5, 10, 0, 8), (8, 40, 8, 38), (38, 70, 37, 69), (69, 100, 68, 98), (98, 99, 75, 76), (76, 77, 55, 58),
         (58, 70, 57, 68), (68, 69, 64, 66), (66, 75, 65, 74)]
RUN = [(74, 90, 73, 88), (88, 105, 86, 103), (103, 160, 101, 158), (158, 205, 155, 202)]


def test_signals_ce_and_pe_mirror():
    for d in (1, -1):
        bars = day(SETUP + RUN, d)
        got = [s for s in fib_ext.signals(bars, 80, 10) if s["dir"] == d]
        assert len(got) == 1
        s = got[0]
        assert s["t"] == bars[8]["t"] and s["rule_stop"] == 1000 + d * 40 and s["t1"] == 1000 + d * 100 and s["rule_target"] == 1000 + d * 200
        assert s["leg"] == {"start": 1000, "end": 1000 + d * 100, "from": bars[0]["t"]} and s["fib_rule"] == 1


def test_a_small_swing_is_ignored():
    assert fib_ext.signals(day(SETUP + RUN), 120, 10) == []


def run(rows, **kw):
    bars = [bar(d, i, 1000, 1001, 999, 1000) for d in (3, 4) for i in range(75)] + day(rows)
    cfg = cb.Settings(strategy="fib", stop_mode="rule", max_trades=5, first_entry="09:30", **kw)
    return cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)


def test_half_at_the_first_target_and_the_rest_at_the_second():
    got = run(SETUP + RUN)
    t = got["trades"][0]
    entry = 1074                                                    # the open after the confirming candle
    assert t["entry"] == entry and t["t1"] == 1100 and t["target"] == 1200 and t["why"] == "Target" and t["t1_t"]
    assert t["points"] == 0.5 * (1100 - entry) + 0.5 * (1200 - entry)
    assert [z["label"] for z in got["zones"]] == ["Fib 0.5-0.618", "0", "1.0", "2.0"]


def test_after_the_first_target_the_stop_is_the_entry():
    t = run(SETUP + RUN[:2] + [(103, 104, 60, 62)])["trades"][0]
    assert t["why"] == "Trail stop" and t["exit"] == 1074 and t["points"] == 0.5 * (1100 - 1074)


def test_option_price_of_a_half_booked_trade_is_the_average():
    candle = lambda p: {"o": p, "h": p, "l": p, "c": p}
    under = {1: candle(100), 2: candle(110), 3: candle(100)}
    option = {1: candle(50), 2: candle(55), 3: candle(51)}
    t = {"entry_t": 1, "exit_t": 3, "entry": 100, "exit": 100, "dir": 1, "t1": 110, "t1_t": 2}
    assert ob.price_trade(t, under, option) == (50, 53)


def test_levels_a_trade_meets():
    today = day(SETUP)
    assert fib_ext.level_set({"pdh": 1200, "r1": 1190, "pdl": 800, "s1": 810, "top": 1010, "bottom": 1000, "pivot": 1005}, today, 1) == [1200, 1190, 1010, 1000, 1005, 1070]     # the first 15 minutes' high
    assert fib_ext.level_set({"pdh": 1200, "r1": 1190, "pdl": 800, "s1": 810, "top": 1010, "bottom": 1000, "pivot": 1005}, today, -1) == [800, 810, 1010, 1000, 1005, 1000]     # ... its low (the first candle opened at 1005, low 1000)
    assert fib_ext.level_set(None, today, 1) == [1070]


def test_a_level_just_ahead_waits_for_a_close_beyond_it():
    today = day(SETUP + [(74, 78, 73, 77), (77, 79, 76, 78), (78, 85, 77, 84), (84, 86, 83, 85)])
    first = today[9]                                                  # the candle after SETUP
    assert fib_ext.wait_breakout(today, first, 1074, 1, [1100], 10) == (first, 1074)         # 26 away: not near
    assert fib_ext.wait_breakout(today, first, 1074, 1, [1080], 10) == (today[12], 1084)   # 6 ahead: the candle closing at 1084 breaks it, in at the next open
    assert fib_ext.wait_breakout(today, first, 1074, 1, [1086], 12) is None                  # 12 ahead, and no candle closes beyond 1086
    assert fib_ext.wait_breakout(today, first, 1074, 1, [1080], 10, 9 * 60 + 15) is None     # too late for the entry window


def test_the_option_delays_an_entry_in_the_backtest(monkeypatch):
    monkeypatch.setattr(fib_ext, "level_set", lambda levels, today, d: [1080])                 # a resistance 6 points above the 1074 entry
    plain, waiting = run(SETUP + RUN), run(SETUP + RUN, fib_near_on=True, fib_near=10)
    assert plain["trades"][0]["entry"] == 1074
    assert waiting["trades"][0]["entry"] == 1088 and waiting["trades"][0]["t1"] == 1100        # the candle after the one closing at 1088 above 1080
    assert run(SETUP + RUN, fib_near_on=True, fib_near=5)["trades"][0]["entry"] == 1074       # 6 away is not within 5


def test_the_pullback_of_a_larger_swing_is_not_traded_the_other_way():
    # down 100 after a rise of 250: the mirror setup (a PE) on the pullback
    rise = [(-150, -140, -150, -145), (-145, 0, -146, -2)]
    pe = [(2 * 0 - x for x in row) for row in SETUP + RUN]
    pe = [tuple(r) for r in pe]
    rows = rise + [(o, max(h, l), min(h, l), c) for o, h, l, c in pe]
    both = fib_ext.signals(day(rows), 80, 10, one_side=False)
    one = fib_ext.signals(day(rows), 80, 10)
    assert any(s["dir"] == -1 for s in both) and not any(s["dir"] == -1 for s in one)
    assert fib_ext.signals(day(SETUP + RUN), 80, 10) == fib_ext.signals(day(SETUP + RUN), 80, 10, one_side=False)
