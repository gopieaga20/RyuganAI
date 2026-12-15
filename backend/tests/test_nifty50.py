import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import nifty50


def result(price, prev, closes):
    return {"meta": {"regularMarketPrice": price, "previousClose": prev, "regularMarketDayHigh": 12, "regularMarketDayLow": 8, "regularMarketVolume": 5},
            "indicators": {"quote": [{"close": closes}]}}


def test_a_card_has_the_days_change_and_line():
    c = nifty50.card("ITC", "ITC", result(11.0, 10.0, [10.5, None, 11.0]))
    assert (c["change"], c["change_pct"], c["line"]) == (1.0, 10.0, [10.5, 11.0])
    assert nifty50.card("ITC", "ITC", result(None, 10.0, [])) is None and nifty50.card("ITC", "ITC", None) is None


def test_there_are_fifty_stocks():
    assert len(nifty50.STOCKS) == 50
