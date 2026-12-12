"""Order block + fair value gap + liquidity (liquidity.py): sweep, gap, return, and the mirrored PE."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cpr_backtest as cb
import liquidity

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def bars(rows, day):
    """5-minute candles from 09:15 given as (open, high, low, close)."""
    start = int(dt.datetime(2026, 11, day, 9, 15, tzinfo=IST).timestamp())
    return [{"t": start + i * 300, "o": o, "h": h, "l": l, "c": c, "v": 1} for i, (o, h, l, c) in enumerate(rows)]


YESTERDAY = bars([(105, 130, 104, 106), (106, 108, 100, 105), (105, 107, 103, 105)], 4)      # high 130, low 100
TODAY = bars([(104, 105, 102, 103),
              (103, 104, 101, 102),
              (102, 103, 97, 101),        # takes yesterday's low (100) and closes back above: the sweep
              (101, 104, 100.5, 101),     # the candle before the move: its high is 104
              (101, 112, 100.8, 111),     # displacement
              (111, 114, 108, 113),       # its low 108 leaves a gap 104-108; it closes above the sweep candle's high
              (112, 113, 109, 110),
              (107, 111, 106, 110),       # back into the gap, closes up: the entry
              (110, 115, 109, 114)], 5)


def run(candles, today, **kw):
    kw = {"gap": 2, "buffer": 1, **kw}
    return liquidity.signals(candles, cb._vwap_line(today, False), **kw)


def gapped_day():
    """Opens under yesterday's low (100), takes it back on the third candle, then the same move and return."""
    return bars([(95, 97, 90, 96),
                 (96, 99, 95, 98),
                 (98, 103, 97, 101),         # the first close back above 100
                 (101, 104, 100.5, 101),
                 (101, 112, 100.8, 111),
                 (111, 114, 108, 113),
                 (112, 113, 109, 110),
                 (107, 111, 106, 110),
                 (110, 115, 109, 114)], 5)


def test_a_gap_open_taken_back_counts_only_when_asked_for():
    candles = YESTERDAY + gapped_day()
    vwap = [100] * 9
    assert liquidity.signals(candles, vwap, mss=False, gap=3) == []
    got = liquidity.signals(candles, vwap, mss=False, gap=3, gap_open=True)
    assert [(s["dir"], s["t"], s["rule_stop"]) for s in got] == [(1, candles[len(YESTERDAY) + 7]["t"], 90)]
    for n in range(len(YESTERDAY) + 1, len(candles) + 1):                      # no later candle is used
        assert liquidity.signals(candles[:n], vwap, mss=False, gap=3, gap_open=True) == [s for s in got if s["t"] <= candles[n - 1]["t"]]


def test_a_sweep_a_gap_and_the_return_to_it_make_a_ce():
    got = run(YESTERDAY + TODAY, TODAY)
    assert [(s["t"], s["dir"], s["close"], s["rule_stop"]) for s in got] == [(TODAY[7]["t"], 1, 110, 96)]
    assert got[0]["rule_target"] == 130                                     # yesterday's high: untouched, and over 1x the risk (14) away


def test_the_pe_is_the_mirror_image():
    flip = lambda cs: [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in cs]
    got = run(flip(YESTERDAY + TODAY), flip(TODAY))
    assert [(s["dir"], s["close"], s["rule_stop"], s["rule_target"]) for s in got] == [(-1, 90, 104, 70)]


def test_no_gap_no_trade_and_a_lost_sweep_low_ends_the_setup():
    assert run(YESTERDAY + TODAY, TODAY, gap=10) == []
    broken = bars([(104, 105, 102, 103), (102, 103, 97, 101), (101, 102, 95, 96)], 5) + TODAY[3:]
    broken = [{**c, "t": TODAY[i]["t"]} for i, c in enumerate(broken[:len(TODAY)])]
    assert run(YESTERDAY + broken, broken) == []


def test_the_backtest_runs_it_with_its_own_stop_and_target():
    cfg = cb.BacktestReq(symbols=["X"], start=dt.date(2026, 11, 5), end=dt.date(2026, 11, 5), strategy="liq", stop_mode="rule", target_mode="rule",
                         liq_gap=2, liq_buffer=1, liq_mss=False, max_trades=2, room_min=0).settings()
    got = cb.simulate(bars([(105, 107, 103, 105)] * 3, 3) + YESTERDAY + TODAY, "NIFTY", 65, 0.0, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)["trades"]
    assert [(t["dir"], t["entry"], t["stop"], t["target"]) for t in got] == [(1, 110, 96, 130)]


def test_the_zones_for_the_chart_in_real_prices_for_both_sides():
    zones = []
    assert run(YESTERDAY + TODAY, TODAY, zones=zones) == run(YESTERDAY + TODAY, TODAY)
    gap = next(z for z in zones if z["kind"] == "fvg")
    assert (gap["dir"], gap["bottom"], gap["top"], gap["from"], gap["to"]) == (1, 104, 108, TODAY[3]["t"], TODAY[7]["t"])
    block = next(z for z in zones if z["kind"] == "ob")
    assert (block["bottom"], block["top"], block["from"]) == (97, 103, TODAY[2]["t"])          # the last red candle before the move
    assert {"kind": "sweep", "dir": 1, "t": TODAY[2]["t"]} in zones

    flip = lambda cs: [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in cs]
    pe = []
    run(flip(YESTERDAY + TODAY), flip(TODAY), zones=pe)
    assert next((z["dir"], z["bottom"], z["top"]) for z in pe if z["kind"] == "fvg") == (-1, 92, 96)
