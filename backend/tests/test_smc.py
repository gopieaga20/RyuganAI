"""Smart Money Concepts + VWAP (smc.py): internal structure breaks, order blocks and the signals on the VWAP's side."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cpr_backtest as cb
import smc

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def candles(closes, day=5):
    """5-minute candles from 09:15 following the closes, each opening at the one before."""
    start = int(dt.datetime(2026, 11, day, 9, 15, tzinfo=IST).timestamp())
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        out.append({"t": start + i * 300, "o": prev, "h": max(prev, c) + 1, "l": min(prev, c) - 1, "c": c, "v": 1})
        prev = c
    return out


def path(*points, step=4):
    """Straight legs between the points, `step` a candle."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        n = max(1, abs(b - a) // step)
        out += [a + (b - a) * (k + 1) / n for k in range(n)]
    return out


# down to 100, a bounce to 140, down again to 80 (a break of the low), then up through the lower high: a bullish CHoCH
TURN = path(200, 100, 140, 80, 120, 90, 170)


def line(bars):
    return cb._vwap_line(bars, False)


def test_a_downtrend_that_breaks_its_lower_high_is_a_bullish_choch_with_an_order_block():
    bars = candles(TURN)
    breaks, blocks = smc.structure(bars)
    assert [b["dir"] for b in breaks][-1] == 1 and breaks[-1]["tag"] == "CHoCH"
    assert any(b["dir"] == -1 for b in breaks[:-1])
    top, bottom = breaks[-1]["ob"]
    assert bottom < top < bars[breaks[-1]["i"]]["c"] and blocks[-1]["gone"] is None


def test_the_signal_needs_the_vwap_side_and_puts_the_stop_beyond_the_block():
    bars = candles(TURN)
    brk = smc.structure(bars)[0][-1]
    got = smc.signals(bars, [0.0] * len(bars), "choch", 2.0)                  # VWAP far below: the CE is allowed, no PE
    assert [s["dir"] for s in got] == [1] and got[0]["t"] == bars[brk["i"]]["t"]
    assert got[0]["rule_stop"] == brk["ob"][1] - 2.0 and got[0]["rule_stop"] < got[0]["close"]
    assert all(s["dir"] == -1 for s in smc.signals(bars, [10_000.0] * len(bars), "choch"))   # VWAP far above: no CE


def test_bos_is_taken_only_with_all_entries():
    bars = candles(path(200, 100, 140, 80, 120, 90, 170, 140, 220, 190, 260))
    every = [b for b in smc.structure(bars)[0] if b["dir"] > 0]
    assert "BOS" in [b["tag"] for b in every]
    low = [0.0] * len(bars)
    assert len(smc.signals(bars, low, "all")) > len(smc.signals(bars, low, "choch"))


def test_a_retest_of_the_order_block_that_closes_back_out_is_an_entry():
    bars = candles(TURN)
    brk = smc.structure(bars)[0][-1]
    top, bottom = brk["ob"]
    t, last = bars[-1]["t"], bars[-1]["c"]
    bars += [{"t": t + 300, "o": last, "h": last, "l": top + 5, "c": top + 6, "v": 1},                 # drifting back
             {"t": t + 600, "o": top + 1, "h": top + 9, "l": (top + bottom) / 2, "c": top + 8, "v": 1}]  # into the block and out, green
    got = smc.signals(bars, [0.0] * len(bars), "ob", 1.0)
    assert got and got[-1]["t"] == t + 600 and got[-1]["dir"] == 1 and got[-1]["rule_stop"] == bottom - 1.0


def test_the_backtest_enters_at_the_next_candle_with_a_target_of_twice_the_risk():
    before = [candles([200] * 20, day) for day in (2, 3, 4)]
    today = candles(path(200, 100, 140, 80, 120, 90, 170, 230, 300), 5)
    cfg = cb.BacktestReq(symbols=["NIFTY 50"], start=dt.date(2026, 11, 5), end=dt.date(2026, 11, 5), strategy="smc", smc_entry="all",
                         stop_mode="rule", target_mode="rr", target_rr=2, max_trades=3, room_min=0).settings()
    r = cb.simulate([c for d in before for c in d] + today, "NIFTY", 1, 0.0, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cfg)
    assert r["trades"], "a structure break above the VWAP gives a trade"
    t = r["trades"][0]
    assert t["entry_t"] == t["signal_t"] + 300 and t["dir"] * (t["entry"] - t["stop"]) > 0
    assert abs(t["target"] - (t["entry"] + t["dir"] * 2 * abs(t["entry"] - t["stop"]))) < 0.02
