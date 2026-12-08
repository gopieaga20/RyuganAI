import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import autotrader
import cpr_backtest as cb
import option_backtest as ob
from test_cpr_backtest import IST, bar, session, simple_day


def contract(strike, kind, expiry="08DEC2026"):
    return {"symbol": f"NIFTY{expiry[:5]}{expiry[-2:]}{strike}{kind}", "token": "1", "expiry": expiry, "strike": float(strike), "type": kind}


CHAIN = [contract(s, k, e) for e in ("01DEC2026", "08DEC2026", "24NOV2026") for s in (50, 100, 150) for k in ("CE", "PE")]


def test_candidates_are_the_nearest_listed_expiries_at_the_chosen_strike():
    day = dt.date(2026, 11, 25)
    assert [c["symbol"] for c in ob.candidates(CHAIN, 104, day, "CE")] == ["NIFTY01DEC26100CE", "NIFTY08DEC26100CE"]      # 24 Nov is over
    assert ob.candidates(CHAIN, 104, day, "CE", offset=1)[0]["strike"] == 150                                            # out of the money: a call above
    assert ob.candidates(CHAIN, 104, day, "PE", offset=1)[0]["strike"] == 50                                             # a put below
    assert ob.candidates(CHAIN, 104, day, "CE", offset=5) == []


def test_a_fill_follows_where_the_underlying_traded_in_its_candle():
    under, opt = {"o": 100, "h": 110, "l": 90, "c": 105}, {"o": 20, "h": 26, "l": 14, "c": 23}
    assert ob.fill(opt, under, 100, 1) == 20 and ob.fill(opt, under, 105, 1) == 23
    assert ob.fill(opt, under, 108, 1) == 24 and ob.fill(opt, under, 108, -1) == 16          # half the move, up for a call and down for a put
    assert ob.fill(opt, under, 60, 1) == 14                                                  # never outside the option's own candle


def test_a_trade_without_an_option_candle_at_the_entry_is_not_priced():
    under = {1: {"o": 100, "h": 101, "l": 99, "c": 100}, 2: {"o": 100, "h": 101, "l": 99, "c": 101}}
    t = {"entry_t": 1, "exit_t": 2, "entry": 100, "exit": 101, "dir": 1}
    assert ob.price_trade(t, under, {2: {"o": 9, "h": 9, "l": 9, "c": 9}}) is None
    assert ob.price_trade(t, under, {1: {"o": 10, "h": 12, "l": 9, "c": 11}}) == (10, 11)    # nothing traded at the exit: the last price before it


CANDLES = session(1) + session(2) + simple_day((105, 109, 104, 108), [(9, 40, 108, 110, 107, 109)])


def run(monkeypatch, fn, history, **req):
    async def hist(symbol, days, interval="5m"):
        return history(symbol)

    async def no_wait(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_wait)
    real = autotrader.now_ist
    monkeypatch.setattr(autotrader, "now_ist", lambda ts=None: dt.datetime(2026, 11, 10, 12, 0, tzinfo=IST) if ts is None else real(ts))
    monkeypatch.setattr(cb, "hooks", {"history": hist, "lot": lambda u: 65, "active": None, "contracts": lambda u: CHAIN})
    req = cb.BacktestReq(start=dt.date(2026, 11, 1), end=dt.date(2026, 11, 10), strategy="vwap_simple", stop_mode="points", stop_pts=50, target_mode="none",
                         room_min=0, simple_gap=0, spread_pct=0, **req)
    return asyncio.run(fn(req, {}, {}))


def test_premium_mode_buys_the_at_the_money_option_at_its_real_price(monkeypatch):
    option = [{**c, "o": c["o"] / 10, "h": c["h"] / 10, "l": c["l"] / 10, "c": c["c"] / 10} for c in CANDLES]
    r = run(monkeypatch, ob.run_premium, lambda s: option if s.endswith("CE") else CANDLES, symbols=["NIFTY 50"], option_mode="premium")
    t = r["trades"][0]
    assert t["contract"] == "NIFTY24NOV26100CE" and t["entry"] == 108 and t["entry_prem"] == 10.8
    assert t["pnl"] == round(65 * (t["exit_prem"] - 10.8) - 40, 2)
    assert r["options"]["unpriced"] == 0 and r["by_side"][0]["key"] == "BUY CE"


def test_premium_mode_counts_a_trade_with_no_option_price(monkeypatch):
    r = run(monkeypatch, ob.run_premium, lambda s: [] if s.endswith(("CE", "PE")) else CANDLES, symbols=["NIFTY 50"], option_mode="premium")
    assert r["trades"] == [] and r["options"]["unpriced"] == 1


def test_chart_mode_buys_a_rising_premium_only(monkeypatch):
    sym = "NIFTY08DEC26100CE"
    r = run(monkeypatch, ob.run_chart, lambda s: CANDLES, contracts=[sym], option_mode="chart")
    assert [(t["sym"], t["dir"], t["entry"], t["side"], t["qty"]) for t in r["trades"]] == [(sym, 1, 108, "CE", 65)]
    assert r["trades"][0]["pnl"] == round(65 * (r["trades"][0]["exit"] - 108) - 40, 2)
    falling = [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in CANDLES]
    assert run(monkeypatch, ob.run_chart, lambda s: falling, contracts=[sym], option_mode="chart")["trades"] == []


def test_a_point_on_an_option_chart_is_a_premium_point():
    assert cb.scale("OPTION", 250.0, cb.Settings()) == 1.0
    assert cb.scale("OPTION", 250.0, cb.Settings(unit="pct")) == 2.5


def opt(hh, mm, o, h, l, c):
    return bar(3, hh, mm, o, h, l, c)


def walk(*after):
    """A contract that traded 8..14 before a 10:00 entry at 10, then `after`."""
    candles = [opt(9, 15, 10, 14, 9, 11), opt(9, 55, 11, 11, 8, 10), *after]
    return ob.exit_on_option({c["t"]: c for c in candles}, opt(10, 0, 0, 0, 0, 0)["t"], 10.0)


def test_option_levels_are_the_day_low_and_high_before_the_entry():
    t = opt(10, 0, 0, 0, 0, 0)["t"]
    earlier = [bar(2, 15, 0, 5, 40, 1, 5), opt(9, 15, 10, 14, 9, 11), opt(9, 55, 11, 11, 8, 10), opt(10, 0, 10, 30, 2, 12)]
    assert autotrader.option_exit_levels(earlier, t, 10.0) == {"stop": 8, "target": 14}       # neither yesterday nor the entry candle counts
    assert autotrader.option_exit_levels(earlier, t, 14.0) == {"stop": 8, "target": None}     # already at the high
    assert autotrader.option_exit_levels(earlier, t, 8.0) is None                              # at the low: no room for a stop
    assert autotrader.option_exit_levels(earlier[:1], t, 10.0) is None                         # nothing traded earlier today


def test_an_option_trade_ends_at_its_own_stop_target_or_1515():
    assert walk(opt(10, 0, 10, 12, 9, 11), opt(10, 5, 11, 15, 10, 14))["why"] == "Target"
    assert walk(opt(10, 0, 10, 15, 7, 11)) | {"exit_t": 0} == {"stop": 8, "target": 14, "exit": 8, "exit_t": 0, "why": "SL"}      # both touched: the stop
    assert walk(opt(10, 0, 7, 7, 6, 6))["exit"] == 7                                           # opened below the stop: filled at the open
    x = walk(opt(10, 0, 10, 12, 9, 11), opt(15, 15, 12, 13, 11, 12))
    assert (x["why"], x["exit"]) == ("15:15", 12)


def test_premium_mode_can_exit_on_the_options_own_levels(monkeypatch):
    option = [{**c, "o": c["o"] / 10, "h": c["h"] / 10, "l": c["l"] / 10, "c": c["c"] / 10} for c in CANDLES]
    r = run(monkeypatch, ob.run_premium, lambda s: option if s.endswith("CE") else CANDLES, symbols=["NIFTY 50"], option_mode="premium", exit_levels="option_day")
    t = r["trades"][0]
    assert (t["opt_stop"], t["opt_target"], t["stop"]) == (9.6, 10.9, None)                    # the 09:35 candle's high; the underlying's own stop is gone
    assert r["params"]["exit_levels"] == "option_day" and r["options"]["no_levels"] == 0


def test_chart_mode_can_exit_on_the_options_own_levels(monkeypatch):
    r = run(monkeypatch, ob.run_chart, lambda s: CANDLES, contracts=["NIFTY08DEC26100CE"], option_mode="chart", exit_levels="option_day")
    t = r["trades"][0]
    assert (t["entry"], t["stop"], t["target"]) == (108, 96, 109)
