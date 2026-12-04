"""No strategy is installed: the slot always answers WAIT, so nothing can be auto-traded or alerted."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy_vote as sv


def candles(n=120):
    return [{"ts": i * 900000, "o": 100 + i, "h": 101 + i, "l": 99 + i, "c": 100.5 + i, "v": 1000} for i in range(n)]


def test_every_evaluation_waits():
    r = sv.evaluate(candles(), intraday=True, disable=[], rule="checklist", pcr=1.2)
    assert r["ok"] and r["call"] == "WAIT" and r["confidence"] == 0 and r["votes"] == []
    assert sv.STRATEGIES == {} and sv.combine(r, r)["call"] == "WAIT"
    assert sv.evaluate([])["ok"] is False


def test_helpers_the_screener_uses_are_still_there():
    cs = candles()
    assert len(sv.ema([c["c"] for c in cs], 20)) == len(cs) and sv.atr(cs, 14)[-1] > 0
