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


def test_a_live_price_replaces_the_cards_price_and_change():
    base = nifty50.card("ITC", "ITC", result(11.0, 10.0, [10.5, 11.0]))
    got = nifty50.apply_live(base, {"price": 12.0, "prev_close": None})
    assert (got["price"], got["change"], got["change_pct"], got["line"], got["high"]) == (12.0, 2.0, 20.0, [10.5, 11.0], 12)
    assert nifty50.apply_live(base, {"price": 9.0, "prev_close": 12.0, "high": 13})["change_pct"] == -25.0 and base["price"] == 11.0
