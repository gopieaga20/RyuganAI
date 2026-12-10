"""The exit on a rejection at resistance / support (cpr_backtest.rejected)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cpr_backtest as cb


def c(o, h, l, close):
    return {"o": o, "h": h, "l": l, "c": close}


def test_a_long_wick_or_a_red_candle_at_resistance_is_a_rejection():
    assert cb.rejected(c(25779, 25794.55, 25777, 25786), 1, 25802.65, 10)          # wick 8.55 over a body of 7, 8 points short of the level
    assert cb.rejected(c(25786, 25800, 25766, 25769), 1, 25802.65, 10)             # red, near the level
    assert not cb.rejected(c(25770, 25794, 25769, 25793), 1, 25802.65, 10)         # a strong green candle into the level
    assert not cb.rejected(c(25786, 25788, 25766, 25769), 1, 25802.65, 10)         # never came near
    assert not cb.rejected(c(25795, 25812, 25794, 25808), 1, 25802.65, 10)         # closed above it: broken, not rejected


def test_a_support_rejects_a_pe_the_same_way():
    assert cb.rejected(c(100.0, 100.2, 95.5, 99.0), -1, 95.0, 1)
    assert not cb.rejected(c(100.0, 100.2, 95.5, 95.6), -1, 95.0, 1)


def test_the_levels_are_the_previous_days_ends_and_the_pivots():
    levels = {"r1": 120.0, "s1": 80.0, "pivot": 100.0, "pdh": 110.0, "pdl": 90.0}
    prev = [{"t": 0, "o": 100, "h": 110, "l": 90, "c": 100}, {"t": 300, "o": 100, "h": 101, "l": 99, "c": 100}]
    assert set(cb.rejection_levels(prev, prev, levels)(600)) >= {110, 90, 120.0, 80.0}
