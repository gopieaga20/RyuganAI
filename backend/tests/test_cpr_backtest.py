import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import cpr_backtest as cb

FIRST = dict(buffer=5.0, min_risk=15.0, max_risk=150.0, target_mode="none", room_min=0.0)     # the first rules: the made-up prices below are sized for them


def S(**kw):
    return cb.Settings(**{**FIRST, **kw})


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def bar(day, hh, mm, o, h, l, c):
    return {"t": int(dt.datetime(2026, 11, day, hh, mm, tzinfo=IST).timestamp()), "o": o, "h": h, "l": l, "c": c, "v": 1000}


def session(day, price=100.0, rng=1.0):
    """A quiet session: 75 five-minute candles around `price`, high price+rng, low price-rng, close = price."""
    out = []
    for k in range(75):
        m = 9 * 60 + 15 + 5 * k
        hi = price + rng if k == 10 else price + 0.2
        lo = price - rng if k == 20 else price - 0.2
        out.append(bar(day, m // 60, m % 60, price, hi, lo, price))
    return out


def sweep_day(day, after_moves):
    """09:15-09:40 quiet near 100.2, then a 09:45 candle that dips under the previous low (99) and closes back at 100.6 (above the CPR top 100 and the
    VWAP), then candles that follow `after_moves(k)` -> close, until 15:25."""
    out = [bar(day, 9, 15 + 5 * k, 100.2, 100.4, 100.0, 100.2) for k in range(6)]
    out.append(bar(day, 9, 45, 100.2, 100.7, 98.5, 100.6))
    prev = 100.6
    for k in range(1, 68):
        m = 9 * 60 + 45 + 5 * k
        c = after_moves(k)
        out.append(bar(day, m // 60, m % 60, prev, max(prev, c) + 0.05, min(prev, c) - 0.05, c))
        prev = c
    return out


def candles(after):
    return session(2) + session(3) + session(4) + sweep_day(5, after)


def test_a_sweep_day_trades_once_and_squares_off_at_1515():
    r = cb.simulate(candles(lambda k: 100.6 + 0.01 * k), "NIFTY", lot=10, spread_pct=0.5, cfg=S())
    t = r["trades"]
    assert len(t) == 1 and t[0]["day"] == "2026-11-05" and t[0]["dir"] == 1
    assert t[0]["why"] == "15:15" and t[0]["points"] > 0
    assert t[0]["entry_t"] > t[0]["signal_t"]                          # filled on the next candle, not the signal candle
    assert t[0]["stop"] < 98.5                                          # below the sweep's low
    assert [d["day"] for d in r["days"]][-1] == "2026-11-05" and r["days"][-1]["levels"]["pdl"] == 99.0


def test_the_stop_on_the_underlying_ends_the_trade():
    r = cb.simulate(candles(lambda k: 100.6 - 0.5 * k), "NIFTY", lot=10, cfg=S())        # Nifty rules: risk 15 points, stop 85.6
    t = r["trades"][0]
    assert t["why"].startswith("SL") and t["exit"] <= t["stop"] + 1e-9 and t["points"] < 0
    assert t["pnl"] < 0


def test_too_wide_a_stop_is_skipped_like_the_live_test():
    big = candles(lambda k: 100.6)
    for c in big:
        if c["t"] == bar(5, 9, 45, 0, 0, 0, 0)["t"]:
            c["l"] = 60.0                                                 # a sweep 40 points deep needs more than the 0.6% stop allowed for a stock
    r2 = cb.simulate(big, "TEST", lot=10, cfg=S())                                 # a stock: the stop may be at most 0.6% of the price
    assert r2["trades"] == [] and r2["days"][-1]["skipped"] >= 1


def test_date_range_and_summary():
    r = cb.simulate(candles(lambda k: 100.6 + 0.01 * k), "NIFTY", lot=10, start=dt.date(2026, 11, 6), cfg=S())
    assert r["trades"] == []
    t = cb.simulate(candles(lambda k: 100.6 + 0.01 * k), "NIFTY", lot=10, cfg=S())["trades"]
    s = cb.summarise(t)
    assert s["n"] == 1 and s["win"] in (0.0, 100.0) and s["squareoffs"] == 1
    assert cb.group(t, lambda x: x["day"][:7])[0]["key"] == "2026-11"
    assert cb.summarise([])["n"] == 0


def test_option_model_and_symbols():
    assert cb.option_pnl(0, 25000, 0, True, 65, 0) == -40.0
    assert cb.option_pnl(100, 25000, 0, True, 65, 0) == 65 * 50 - 40
    assert cb.price_symbol("NIFTY 50") == "^NSEI" and cb.price_symbol("tcs") == "TCS.NS" and cb.price_symbol("^NSEBANK") == "^NSEBANK"


def test_default_settings_are_the_live_rules():
    import cpr_sweep as cs
    sig = {"dir": 1, "close": 25000.0, "extreme": 24995.0}
    p = cb.plan(sig, "NIFTY", cb.Settings())
    assert p == {k: v for k, v in cs.plan(sig, 25000.0, "NIFTY").items() if k != "target"}
    assert cb.plan({**sig, "extreme": 24980.0}, "NIFTY", cb.Settings()) is None            # wider than 40 points: skipped, as live
    assert cb.plan(sig, "NIFTY", cb.Settings())["risk"] == 40.0                             # least stop 40
    stock = {"dir": -1, "close": 2500.0, "extreme": 2500.4}
    assert cb.plan(stock, "TCS", cb.Settings()) == {k: v for k, v in cs.plan(stock, 2500.0, "TCS").items() if k != "target"}
    d = cb.Settings()
    assert (d.target_mode, d.target_pts, d.room_min) == ("points", cs.TARGET_PTS, cs.ROOM_MIN)
    assert cb.plan({**sig, "extreme": 24800.0}, "NIFTY", cb.Settings(max_risk=300))["risk"] == 230.0

def test_fixed_point_stop_and_point_target():
    up = candles(lambda k: 100.6 + 0.01 * k)
    t = cb.simulate(up, "NIFTY", lot=10, cfg=S(target_mode="points", target_pts=0.3))["trades"][0]
    assert t["why"] == "Target" and abs(t["exit"] - t["target"]) < 1e-9 and abs(t["points"] - 0.3) < 1e-6
    down = candles(lambda k: 100.6 - 0.5 * k)
    t = cb.simulate(down, "NIFTY", lot=10, cfg=S(stop_mode="points", stop_pts=1.0))["trades"][0]
    assert t["why"].startswith("SL") and abs(t["risk"] - 1.0) < 1e-9 and t["points"] <= -1.0 + 1e-9


def test_risk_multiple_and_next_level_targets_and_room_filter():
    up = candles(lambda k: 100.6 + 0.01 * k)
    t = cb.simulate(up, "NIFTY", lot=10, cfg=S(target_mode="rr", target_rr=0.01))["trades"][0]
    assert t["why"] == "Target" and abs(t["target"] - (t["entry"] + 0.01 * t["risk"])) < 0.01
    t = cb.simulate(up, "NIFTY", lot=10, cfg=S(target_mode="level"))["trades"][0]
    assert t["target"] == 101.0 and t["why"] == "Target"                  # the previous high / R1 is the next resistance
    r = cb.simulate(up, "NIFTY", lot=10, cfg=S(room_min=1.0))   # only 0.4 points to it: skipped
    assert r["trades"] == [] and r["days"][-1]["skipped"] == 1
    assert cb.summarise(cb.simulate(up, "NIFTY", lot=10, cfg=S(target_mode="level"))["trades"])["targets"] == 1


def test_percent_settings_scale_with_each_symbols_price():
    sig = {"dir": 1, "close": 2500.0, "extreme": 2499.0}
    pct = S(unit="pct", buffer=0.1, min_risk=0.4, max_risk=1.0)
    assert cb.plan(sig, "TCS", pct)["risk"] == 10.0                                  # least stop 0.4% of 2,500
    assert cb.plan({**sig, "extreme": 2470.0}, "TCS", pct) is None                   # 32.5 > 1% of 2,500: skipped
    assert cb.plan({"dir": 1, "close": 25000.0, "extreme": 24990.0}, "NIFTY", pct)["risk"] == 100.0   # Nifty in % too
    assert cb.scale("NIFTY", 25000.0, S()) == 1.0 and cb.scale("TCS", 2500.0, S()) == 0.1
    up = candles(lambda k: 100.6 + 0.01 * k)                                          # price about 100: 0.3% = 0.3 points
    t = cb.simulate(up, "NIFTY", lot=10, cfg=S(unit="pct", target_mode="points", target_pts=0.3))["trades"][0]
    assert t["why"] == "Target" and abs(t["points"] - t["entry"] * 0.003) < 0.01


def test_trailing_stop_moves_only_forward_and_after_a_candle():
    be = S(trail_mode="breakeven", trail_trigger=10)
    assert cb.trailed(90.0, 100.0, 1, 105.0, 1.0, be) == 90.0                 # not yet 10 in profit
    assert cb.trailed(90.0, 100.0, 1, 110.0, 1.0, be) == 100.0                # moved to the entry
    tr = S(trail_mode="trail", trail_trigger=10, trail_gap=4)
    assert cb.trailed(90.0, 100.0, 1, 112.0, 1.0, tr) == 108.0
    assert cb.trailed(108.0, 100.0, 1, 110.0, 1.0, tr) == 108.0               # never loosened
    assert cb.trailed(110.0, 100.0, -1, 85.0, 1.0, tr) == 89.0                # a PE trails above the low
    assert cb.trailed(90.0, 100.0, 1, 200.0, 1.0, S()) == 90.0      # off by default


def test_a_trade_that_runs_then_turns_exits_at_the_trailed_stop():
    path = lambda k: 100.6 + 0.05 * k if k <= 30 else 102.1 - 0.1 * (k - 30)     # up 1.5 points, then down
    c = candles(path)
    base = cb.simulate(c, "NIFTY", lot=10, cfg=S())["trades"][0]
    assert base["why"] == "15:15" and base["points"] < 0                         # the strategy gives it all back
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S(trail_mode="trail", trail_trigger=1.0, trail_gap=0.5))["trades"][0]
    assert t["why"] == "Trail stop" and t["points"] > 0.5 and t["exit_stop"] > t["entry"]
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S(trail_mode="breakeven", trail_trigger=1.0))["trades"][0]
    assert t["why"] == "Trail stop" and abs(t["points"]) < 0.06
    assert cb.summarise([t])["trails"] == 1


def test_rejection_entry_waits_for_a_wick_back_to_the_cpr():
    # after the 09:45 sweep (close 100.6, CPR top 100.0) price drifts up, then at k=5 a candle dips to 100.02 and closes 100.5 with a long lower wick
    c = candles(lambda k: 100.6 + 0.01 * k)
    rej_t = bar(5, 10, 10, 0, 0, 0, 0)["t"]
    for x in c:
        if x["t"] == rej_t:
            x.update(o=100.45, h=100.55, l=100.02, c=100.5)
    now = cb.simulate(c, "NIFTY", lot=10, cfg=S())["trades"][0]
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S(entry="rejection"))["trades"][0]
    assert t["signal_t"] == rej_t and t["breakout_t"] == now["signal_t"] and t["entry_t"] > rej_t
    assert cb.simulate(c, "NIFTY", lot=10, cfg=S(entry="rejection", rej_wick=20))["trades"] == []     # wick not big enough
    assert cb.simulate(c, "NIFTY", lot=10, cfg=S(entry="rejection", rej_wait=3))["trades"] == []      # came too late
    assert cb.simulate(candles(lambda k: 100.6 + 0.01 * k), "NIFTY", lot=10, cfg=S(entry="rejection"))["trades"] == []   # never came back


def test_higher_low_entry_waits_for_the_break_of_the_swing_high():
    # after the 09:45 sweep (low 98.5, close 100.6): up to 101.0, pull back to 100.3 (above the CPR, above the sweep), then close above 101.0
    path = {1: 100.8, 2: 101.0, 3: 100.7, 4: 100.4, 5: 100.6, 6: 101.2}
    c = candles(lambda k: path.get(k, 101.2 + 0.01 * k))
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S(entry="structure"))["trades"][0]
    assert t["signal_t"] == bar(5, 10, 15, 0, 0, 0, 0)["t"]                       # the candle that closed above 101.0
    assert t["stop"] < 100.35 and t["breakout_t"] == bar(5, 9, 45, 0, 0, 0, 0)["t"]       # the stop sits below the higher low
    hl = 100.35                                                                    # the pullback low (100.4 close - 0.05 wick)
    assert cb.structure(by_day(c), {"dir": 1, "t": bar(5, 9, 45, 0, 0, 0, 0)["t"], "extreme": 98.5}, {"top": 100.0, "bottom": 99.9}, S())[1] == pytest.approx(hl)
    lower = {1: 100.8, 2: 101.0, 3: 100.2, 4: 99.0, 5: 99.5, 6: 101.2}            # pulled back through the CPR: cancelled
    assert cb.simulate(candles(lambda k: lower.get(k, 101.2)), "NIFTY", lot=10, cfg=S(entry="structure"))["trades"] == []


def by_day(c):
    import cpr_sweep as cs
    return cs.sessions(c)[dt.date(2026, 11, 5)]


def test_more_trades_a_day_only_after_the_last_one_closed():
    # two sweeps: 09:45 (as usual) and 11:45 after a quick target; with max_trades=2 both trade, never overlapping
    c = candles(lambda k: 100.6 + 0.01 * k)
    t2 = bar(5, 11, 45, 0, 0, 0, 0)["t"]
    for x in c:
        if x["t"] == t2:
            x.update(l=98.4, c=x["c"] + 0.3)                               # sweeps the 99 low again and closes back up
    one = cb.simulate(c, "NIFTY", lot=10, cfg=S(target_mode="points", target_pts=0.2))["trades"]
    two = cb.simulate(c, "NIFTY", lot=10, cfg=S(target_mode="points", target_pts=0.2, max_trades=2))["trades"]
    assert len(one) == 1 and len(two) == 2
    assert two[1]["signal_t"] >= two[0]["exit_t"] and two[0] == one[0]
    held = cb.simulate(c, "NIFTY", lot=10, cfg=S(max_trades=2))["trades"]        # no target: the first trade runs to 15:15, so no second one
    assert len(held) == 1


def test_lots_scale_the_option_pnl():
    c = candles(lambda k: 100.6 + 0.01 * k)
    a = cb.simulate(c, "NIFTY", lot=65, cfg=S())["trades"][0]["pnl"]
    b = cb.simulate(c, "NIFTY", lot=130, cfg=S())["trades"][0]["pnl"]
    assert abs((b + 40) - 2 * (a + 40)) < 0.02                                    # Rs 40 brokerage a trade, the rest doubles (rounding aside)


def test_resample_builds_candles_from_0915():
    five = session(5)                                                          # 75 five-minute candles, 09:15 .. 15:25
    q = cb.resample(five, 15)
    assert len(q) == 25 and q[0]["t"] == five[0]["t"] and q[1]["t"] == five[3]["t"]
    assert q[0]["o"] == five[0]["o"] and q[0]["c"] == five[2]["c"] and q[0]["h"] == max(x["h"] for x in five[:3])
    assert q[3]["h"] == 101.0 and q[6]["l"] == 99.0                            # the session high (candle 10) and low (candle 20) land in the right bars
    h = cb.resample(five, 60)
    assert len(h) == 7 and [cs_min(x) for x in h] == [555, 615, 675, 735, 795, 855, 915]     # 09:15, 10:15 ... 15:15
    assert cb.resample(five, 5) is five
    assert cb.resample(five + session(6), 30)[13]["t"] == session(6)[0]["t"]   # each session starts again at 09:15


def test_the_rules_run_on_a_longer_timeframe():
    c = cb.resample(candles(lambda k: 100.6 + 0.01 * k), 15)
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S())["trades"]
    assert len(t) == 1 and t[0]["why"] == "15:15" and t[0]["dir"] == 1


def cs_min(c):
    import cpr_sweep as cs
    x = cs._ist(c)
    return x.hour * 60 + x.minute


def test_day_chart_gives_the_previous_and_the_trade_day():
    bars = session(5) + session(6)
    lv = {"pivot": 100.0, "top": 100.2, "bottom": 99.8, "r1": 101.0, "s1": 99.0, "pdh": 101.0, "pdl": 99.0}
    import cpr_sweep as cs
    day6 = cs._ist(session(6)[0]).date().isoformat()
    out = cb.day_chart({"bars": bars, "levels": {day6: lv}, "weighted": False, "tf": 5}, day6)
    assert len(out["candles"]) == 150 and out["levels"] == lv and out["prev_day"] == cs._ist(session(5)[0]).date().isoformat()
    assert len(out["vwap"]) == 75 and out["vwap"][0]["t"] == session(6)[0]["t"]
    first = session(6)[0]
    assert out["vwap"][0]["v"] == round((first["h"] + first["l"] + first["c"]) / 3, 2)
    assert cb.day_chart({"bars": bars, "levels": {}, "weighted": False, "tf": 5}, "2001-01-01") is None


def test_the_candle_colour_option_needs_a_green_candle_for_a_ce():
    green = candles(lambda k: 100.6 + 0.01 * k)                             # the 09:45 sweep candle opens 100.2, closes 100.6: green
    assert len(cb.simulate(green, "NIFTY", lot=10, cfg=S(candle="match"))["trades"]) == 1
    red = candles(lambda k: 100.6 + 0.01 * k)
    for c in red:
        if c["t"] == bar(5, 9, 45, 0, 0, 0, 0)["t"]:
            c["o"] = 100.65                                                   # the same sweep, but a red candle
    assert len(cb.simulate(red, "NIFTY", lot=10, cfg=S())["trades"]) == 1    # the strategy takes it
    r = cb.simulate(red, "NIFTY", lot=10, cfg=S(candle="match"))
    assert r["trades"] == [] and r["days"][-1]["skipped"] >= 1


def vwap_day(c4=(100.7, 100.75, 100.0, 100.1)):
    """Below the VWAP, a 09:25 cross (low 98.9), 09:30 up, 09:35 the pullback (c4), 09:40 a green close above the previous high."""
    return [bar(5, 9, 15, 100, 100.2, 99.0, 99.2), bar(5, 9, 20, 99.2, 99.4, 98.8, 99.0), bar(5, 9, 25, 99.0, 100.5, 98.9, 100.4),
            bar(5, 9, 30, 100.4, 100.8, 100.3, 100.7), bar(5, 9, 35, *c4), bar(5, 9, 40, 100.1, 100.9, 100.05, 100.85)]


def test_vwap_cross_then_higher_low_breakout():
    d = vwap_day()
    s = cb.vwap_signals(d, weighted=False, mode="hl")
    assert [(x["t"], x["dir"], x["how"], x["breakout_t"]) for x in s] == [(d[5]["t"], 1, "hl", d[2]["t"])]
    assert s[0]["vwap"] < 100.85
    assert cb.vwap_signals(d, weighted=False, mode="rejection") == []        # no rejection candle that day
    assert cb.vwap_signals(vwap_day((100.7, 100.75, 98.5, 100.1)), weighted=False, mode="hl") == []   # the pullback broke the cross low: no HL
    mirror = [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in d]
    assert [(x["dir"], x["how"]) for x in cb.vwap_signals(mirror, weighted=False, mode="hl")] == [(-1, "hl")]


def test_vwap_rejection_then_green_candle():
    d = vwap_day((100.7, 100.8, 100.0, 100.75))                              # 09:35: a long lower wick, a tiny body
    assert [(x["t"], x["how"]) for x in cb.vwap_signals(d, weighted=False, mode="rejection")] == [(d[5]["t"], "rejection")]
    assert [x["how"] for x in cb.vwap_signals(d, weighted=False, mode="either")] == ["hl"]     # both on the same candle: the HL counts


def test_the_vwap_stop_sits_beyond_the_vwap():
    flat = [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 100.9, 101.0, 100.85, 100.9) for k in range(1, 70)]
    c = session(2) + session(3) + session(4) + vwap_day() + flat
    sig = cb.vwap_signals(vwap_day(), weighted=True, mode="hl")[0]
    t = cb.simulate(c, "RELIANCE", lot=1, cfg=S(strategy="vwap", vwap_entry="hl", stop_mode="vwap", unit="pct", vwap_stop=0.5))["trades"]
    assert len(t) == 1 and t[0]["dir"] == 1 and t[0]["why"] == "15:15"
    assert t[0]["stop"] == pytest.approx(sig["vwap"] - 0.5 * 100.85 / 100, abs=0.01)


def test_a_pullback_through_the_vwap_is_no_higher_low():
    d = vwap_day((100.7, 100.75, 99.6, 100.1))          # the 09:35 pullback low (99.6) is above the cross low (98.9) but below the VWAP (about 99.8)
    assert cb.vwap_signals(d, weighted=False, mode="hl") == []
    assert [x["how"] for x in cb.vwap_signals(d, weighted=False, mode="hl", hl_beyond=False)] == ["hl"]


def test_cpr_vwap_keeps_only_signals_beyond_the_cpr():
    L = {"top": 100.5, "bottom": 99.5}
    ce = {"dir": 1, "close": 100.85, "vwap": 100.2}
    assert cb.cpr_side_ok(ce, L, "close") and not cb.cpr_side_ok(ce, L, "vwap")      # the close is above the CPR, the VWAP is not
    assert not cb.cpr_side_ok({**ce, "close": 100.4}, L, "close")
    assert cb.cpr_side_ok({"dir": -1, "close": 99.0, "vwap": 99.2}, L, "vwap")
    assert not cb.cpr_side_ok(ce, None, "close")
    flat = [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 100.9, 101.0, 100.85, 100.9) for k in range(1, 70)]
    c = session(2) + session(3) + session(4) + vwap_day() + flat                 # CPR about 100 (quiet days): the 09:40 close 100.85 is above it
    cfg = dict(vwap_entry="hl", stop_mode="vwap", unit="pct", vwap_stop=0.5)
    assert len(cb.simulate(c, "RELIANCE", lot=1, cfg=S(strategy="cpr_vwap", **cfg))["trades"]) == 1
    assert cb.simulate(c, "RELIANCE", lot=1, cfg=S(strategy="cpr_vwap", cpr_side="vwap", **cfg))["trades"] == []   # the VWAP is under the CPR top


def test_sr_target_is_the_fixed_target_or_a_level_before_it():
    assert cb.sr_target(100.0, 1, [101, 104, 130, 99, 135], 30, 50) == 130     # 101 / 104 too close, 99 behind, 130 before the 150 target
    assert cb.sr_target(100.0, 1, [101, 160], 30, 50) == 150                   # nothing between 30 and 50 points: the fixed target
    assert cb.sr_target(100.0, -1, [95, 69, 60, 120], 30, 50) == 69
    assert cb.sr_target(100.0, -1, [95], 30, 50) == 50
    recent = [{"h": h, "l": h - 2} for h in (10, 11, 15, 12, 11, 13, 14)]
    p = cb.sr_levels(None, recent)
    assert 15 in p and 9 in p                                                   # the swing high at 15, the swing low (11 - 2) of the dip
    L = {"top": 1, "bottom": 2, "pivot": 3, "r1": 4, "s1": 5, "pdh": 10, "pdl": 0}
    assert set(cb.sr_levels(L, [])) == {1, 2, 3, 4, 5, 10, 0, 13, -7}


def test_the_sr_target_ends_a_trade():
    c = candles(lambda k: 100.6 + 0.01 * k)                                     # a CE from 09:50 at about 100.6, rising 0.01 a candle
    t = cb.simulate(c, "NIFTY", lot=10, cfg=S(target_mode="sr", unit="pct", target_min=0.3, target_pts=2.0))["trades"]
    assert len(t) == 1 and t[0]["target"] == pytest.approx(101.0) and t[0]["why"] == "Target"   # the previous day's high (101), before the 2% target
    f = cb.simulate(c, "NIFTY", lot=10, cfg=S(target_mode="sr", unit="pct", target_min=0.3, target_pts=0.35))["trades"]
    assert f[0]["target"] == pytest.approx(f[0]["entry"] * 1.0035, abs=0.01)            # no level between 0.3% and 0.35%: the fixed target


def test_no_new_trades_after_the_set_time():
    c = candles(lambda k: 100.6 + 0.01 * k)                                     # the sweep signal is the 09:45 candle
    assert len(cb.simulate(c, "NIFTY", lot=10, cfg=S())["trades"]) == 1
    assert len(cb.simulate(c, "NIFTY", lot=10, cfg=S(last_signal="09:45"))["trades"]) == 1
    assert cb.simulate(c, "NIFTY", lot=10, cfg=S(last_signal="09:40"))["trades"] == []


def test_sector_gate_needs_the_sectors_with_the_trade_since_the_open():
    def stock(close_at_0935):                                                   # opens 100 at 09:15, one 5-minute candle up to 09:35
        return [bar(5, 9, 15 + 5 * k, 100, 101, 99, 100 if k < 4 else close_at_0935) for k in range(5)]
    up = {s: stock(101) for w in cb.SECTORS.values() for s in w}
    sig = {"t": bar(5, 9, 35, 0, 0, 0, 0)["t"], "dir": 1}
    assert cb.sector_gate(up, 3, 300)(sig)                                      # all three up since the open: a CE passes
    assert not cb.sector_gate(up, 3, 300)({**sig, "dir": -1})                   # ... a PE does not
    assert not cb.sector_gate(up, 3, 0)(sig)                                    # the 09:35 candle is not complete before the signal's own close
    mixed = {**up, "INFY": stock(99), "TCS": stock(99)}                         # IT down
    assert not cb.sector_gate(mixed, 3, 300)(sig) and cb.sector_gate(mixed, 2, 300)(sig)
    assert not cb.sector_gate({}, 1, 300)(sig)                                  # no stock data: no sector agrees


def test_the_gate_filters_simulated_signals():
    c = candles(lambda k: 100.6 + 0.01 * k)
    assert len(cb.simulate(c, "NIFTY", lot=10, cfg=S(), gate=lambda s: True)["trades"]) == 1
    r = cb.simulate(c, "NIFTY", lot=10, cfg=S(), gate=lambda s: False)
    assert r["trades"] == [] and r["days"][-1]["skipped"] >= 1


def test_sector_gate_checks_only_the_chosen_sectors():
    def stock(close):
        return [bar(5, 9, 15 + 5 * k, 100, 101, 99, 100 if k < 4 else close) for k in range(5)]
    data = {s: stock(101) for w in cb.SECTORS.values() for s in w}
    data["MARUTI"], data["M&M"] = stock(99), stock(99)                          # Auto down
    sig = {"t": bar(5, 9, 35, 0, 0, 0, 0)["t"], "dir": 1}
    assert cb.sector_gate(data, 3, 300)(sig)                                    # the default top 3 ignores Auto
    assert not cb.sector_gate(data, 2, 300, ["Financials", "Auto"])(sig)
    assert cb.sector_gate(data, 1, 300, ["Financials", "Auto"])(sig)            # all but one of two


def test_upsert_preset_replaces_by_name_and_limits_the_list():
    a = cb.upsert_preset([], "Best", {"strategy": "cpr"}, "2026-12-06 10:00")
    assert a == [{"name": "Best", "settings": {"strategy": "cpr"}, "saved": "2026-12-06 10:00"}]
    b = cb.upsert_preset(a, "VWAP", {"strategy": "vwap"}, "t2")
    assert [p["name"] for p in b] == ["VWAP", "Best"]
    c = cb.upsert_preset(b, " Best ", {"strategy": "cpr_vwap"}, "t3")             # same name: replaced, moved to the top
    assert [p["name"] for p in c] == ["Best", "VWAP"] and c[0]["settings"]["strategy"] == "cpr_vwap"
    with pytest.raises(ValueError):
        cb.upsert_preset([], "  ", {}, "t")
    full = [{"name": str(i), "settings": {}} for i in range(cb.PRESET_MAX)]
    with pytest.raises(ValueError):
        cb.upsert_preset(full, "new", {}, "t")
    assert len(cb.upsert_preset(full, "3", {}, "t")) == cb.PRESET_MAX             # replacing one is fine when full
    with pytest.raises(ValueError):
        cb.upsert_preset([], "big", {"x": "y" * 30000}, "t")


def early_day(rest=True):
    """Below the VWAP from 09:15, a strong green 09:30 cross (close about 1.1 above the VWAP), up to 09:45, then a strong red 09:50 cross
    back down (close about 1.2 below), then quiet below the VWAP to the close."""
    d = [bar(5, 9, 15, 100, 100.2, 99.0, 99.2), bar(5, 9, 20, 99.2, 99.4, 98.8, 99.0), bar(5, 9, 25, 99.0, 99.2, 98.9, 99.1),
         bar(5, 9, 30, 99.1, 100.6, 99.05, 100.5), bar(5, 9, 35, 100.5, 100.8, 100.4, 100.7), bar(5, 9, 40, 100.7, 100.9, 100.5, 100.6),
         bar(5, 9, 45, 100.6, 100.7, 100.5, 100.6), bar(5, 9, 50, 100.6, 100.65, 98.5, 98.6)]
    if rest:
        d += [bar(5, (595 + 5 * k) // 60, (595 + 5 * k) % 60, 98.6, 98.7, 98.5, 98.6) for k in range(70)]
    return d


def test_early_cross_signals_on_the_cross_candle_itself():
    d = early_day(rest=False)
    s = cb.early_signals(d, weighted=False, cross=0.3, chop=2, flat=0)
    assert [(x["t"], x["dir"], x["how"]) for x in s] == [(d[3]["t"], 1, "early"), (d[7]["t"], -1, "early")]
    assert s[0]["extreme"] == 99.05 and s[0]["close"] == 100.5
    assert cb.early_signals(d, weighted=False, cross=1.5, chop=2, flat=0) == []          # neither close is that far beyond the VWAP
    assert [x["dir"] for x in cb.early_signals(d, weighted=False, cross=0.3, chop=1, flat=0)] == [1]   # the PE is the second cross in 12 candles
    weak = [dict(c) for c in d]
    weak[3]["o"] = 100.2                                                       # body 0.3 of a 1.55 range: not a strong candle
    assert [x["dir"] for x in cb.early_signals(weak, weighted=False, cross=0.3, chop=2, flat=0)] == [-1]


def test_early_cross_skips_a_flat_vwap_from_1000():
    flat = [bar(5, 9 + (15 + 5 * k) // 60, (15 + 5 * k) % 60, 100, 100.1, 99.9, 100.0) for k in range(10)]     # 09:15-10:00 at 100
    cross = bar(5, 10, 5, 99.95, 100.9, 99.9, 100.8)
    dip = bar(5, 10, 0, 100, 100.05, 99.6, 99.7)
    d = flat[:-1] + [dip, cross]
    assert cb.early_signals(d, weighted=False, cross=0.3, chop=2, flat=0)[0]["t"] == cross["t"]
    assert cb.early_signals(d, weighted=False, cross=0.3, chop=2, flat=1.0) == []       # the VWAP barely moved in the last hour


def test_early_cross_exits_and_reverses_on_the_opposite_cross():
    c = session(2) + session(3) + session(4) + early_day()
    cfg = S(strategy="vwap_early", stop_mode="vwap", vwap_stop=25, early_cross=0.3, early_flat=0, max_trades=2)
    t = cb.simulate(c, "NIFTY", lot=1, cfg=cfg)["trades"]
    assert [(x["dir"], x["why"]) for x in t] == [(1, "VWAP flip"), (-1, "15:15")]
    assert t[0]["entry"] == 100.5 and t[0]["exit"] == 98.6 and t[1]["entry"] == 98.6
    off = cb.simulate(c, "NIFTY", lot=1, cfg=S(strategy="vwap_early", stop_mode="vwap", vwap_stop=25, early_cross=0.3, early_flat=0, max_trades=2, early_reverse="off"))["trades"]
    assert [(x["dir"], x["why"]) for x in off] == [(1, "15:15")]                   # ignored: the CE holds to 15:15



def late_trades(cfg):
    flat = [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 100.9, 101.0, 100.85, 100.9) for k in range(1, 70)]
    return cb.simulate(session(2) + session(3) + session(4) + vwap_day() + flat, "NIFTY", lot=1, cfg=cfg)["trades"]


def late_cfg(strategy, **kw):
    return S(strategy=strategy, vwap_entry="hl", stop_mode="vwap", vwap_stop=25, unit="pts", room_min=0, cpr_side="close", **kw)


def test_no_late_entry_skips_a_signal_that_already_ran_from_the_cross_candle():
    # the cross candle (09:25) closes 100.4, the 09:40 signal candle closes 100.85: it has moved 0.45 beyond it
    assert len(late_trades(late_cfg("cpr_vwap"))) == 1
    assert len(late_trades(late_cfg("cpr_vwap_late", late_move=0.46))) == 1               # 0.45 < 0.46: still taken
    r = late_trades(late_cfg("cpr_vwap_late", late_move=0.44))
    assert r == []                                                                         # 0.45 >= 0.44: skipped
    assert late_trades(late_cfg("cpr_vwap_late", late_move=0.2)) == []


def test_no_late_entry_counts_only_the_move_in_the_trades_direction():
    c = session(2) + session(3) + session(4) + vwap_day()
    mirror = [{**x, "o": 200 - x["o"], "h": 200 - x["l"], "l": 200 - x["h"], "c": 200 - x["c"]} for x in c]
    flat = [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 99.1, 99.15, 99.0, 99.1) for k in range(1, 70)]
    cfg = late_cfg("cpr_vwap_late", late_move=0.44)
    assert cb.simulate(mirror + flat, "NIFTY", lot=1, cfg=cfg)["trades"] == []             # a PE: 0.45 below the cross close counts too
    assert len(cb.simulate(mirror + flat, "NIFTY", lot=1, cfg=late_cfg("cpr_vwap_late", late_move=0.46))["trades"]) == 1


def test_one_and_three_minute_candles_are_used_as_they_come():
    five = session(5)
    assert cb.resample(five, 1, base=1) is five and cb.resample(five, 3, base=3) is five
    assert {1, 3} <= set(cb.TIMEFRAMES)
    one = [bar(5, 9 + (15 + k) // 60, (15 + k) % 60, 100 + k * 0.01, 100.5, 99.5, 100 + k * 0.01) for k in range(6)]
    t = cb.resample(one, 3, base=1)                                             # from 1-minute candles, 3-minute bars from 09:15
    assert [x["t"] for x in t] == [one[0]["t"], one[3]["t"]] and t[0]["c"] == one[2]["c"] and t[1]["o"] == one[3]["o"]


def test_the_candle_source_gets_the_interval_for_one_and_three_minutes():
    got = []

    async def hist(sym, days, interval="5m"):
        got.append((sym, days, interval))
        return []
    import asyncio
    old = cb.hooks["history"]
    cb.hooks["history"] = hist
    try:
        asyncio.run(cb._candles("NIFTY 50", 10))
        asyncio.run(cb._candles("NIFTY 50", 10, "1m"))
        asyncio.run(cb._candles("NIFTY 50", 10, "3m"))
    finally:
        cb.hooks["history"] = old
    assert [g[2] for g in got] == ["5m", "1m", "3m"]


def test_one_and_three_minute_runs_must_start_within_the_days_angel_keeps():
    import asyncio
    from fastapi import HTTPException
    for tf in (1, 3):
        far = dt.date.today() - dt.timedelta(days=cb.FINE_DAYS[tf] + 30)
        req = cb.BacktestReq(symbols=["NIFTY 50"], start=far, end=dt.date.today(), tf=tf)
        with pytest.raises(HTTPException) as e:
            asyncio.run(cb.backtest(req))
        assert e.value.status_code == 422 and "days" in e.value.detail


def rules_cfg(**kw):
    """CPR + VWAP + rules with every rule off unless a test turns one on."""
    return S(**{**dict(strategy="cpr_vwap_rules", vwap_entry="hl", stop_mode="vwap", vwap_stop=25, unit="pts", room_min=0, cpr_side="close",
                       rules_move=0, rules_early=0, rules_break=0, rules_hammer=0, first_entry="09:15"), **kw})


def rules_run(day, cfg, tail=None):
    quiet = tail if tail is not None else [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 100.9, 101.0, 100.85, 100.9) for k in range(1, 70)]
    return cb.simulate(session(2) + session(3) + session(4) + day + quiet, "NIFTY", lot=1, cfg=cfg)["trades"]


def shifted_day(minutes=15):
    """vwap_day() 15 minutes later (the cross candle at 09:40, the retest signal at 09:55) and a quiet tail from 10:00."""
    d = [{**c, "t": c["t"] + minutes * 60} for c in vwap_day()]
    tail = [bar(5, (600 + 5 * k) // 60, (600 + 5 * k) % 60, 100.9, 101.0, 100.85, 100.9) for k in range(60)]
    return d, tail


def test_rule_2_a_strong_cross_candle_is_entered_at_once_without_the_retest():
    d, tail = shifted_day()                                                 # the 09:40 cross candle: open 99.0, close 100.4 (range 1.6, body 1.4); the retest signal is at 09:55
    base = cb.rules_signals(d, False, "hl", 1.0, 12, True, big_body=0)
    assert [(s["t"], s["how"]) for s in base] == [(d[5]["t"], "hl")]
    early = cb.rules_signals(d, False, "hl", 1.0, 12, True, big_body=1.0)
    assert [(s["t"], s["dir"], s["how"], s["breakout_t"]) for s in early] == [(d[2]["t"], 1, "early", d[2]["t"])]       # the retest signal of that cross is dropped
    assert [s["how"] for s in cb.rules_signals(d, False, "hl", 1.0, 12, True, big_body=1.7)] == ["hl"]                  # the whole move (1.6) is not big enough: as before
    t = rules_run(d, rules_cfg(rules_early=1.0), tail)
    assert len(t) == 1 and t[0]["entry"] == 100.4 and t[0]["entry_t"] == d[3]["t"]                                     # in at the next open (09:45), not after the retest
    assert rules_run(d, rules_cfg(), tail)[0]["entry_t"] == tail[0]["t"]                                                # rule off: in after the retest signal, at the next open (10:00)


def test_rule_2_measures_the_whole_candle_move_not_just_the_body():
    d, tail = shifted_day()
    c = d[2]
    rng = round(c["h"] - c["l"], 4)
    body = round(abs(c["c"] - c["o"]), 4)
    assert rng > body                                                       # wicks make the range bigger, so a limit between the two separates them
    limit = (rng + body) / 2
    assert [s["how"] for s in cb.rules_signals(d, False, "hl", 1.0, 12, True, big_body=limit)] == ["early"]
    assert [s["how"] for s in cb.rules_signals(d, False, "hl", 1.0, 12, True, big_body=rng + 0.01)] == ["hl"]


def test_rule_1_opening_candle_then_a_close_on_the_same_side_of_the_vwap():
    d = vwap_day()                                                          # 09:15 red 100 -> 99.2 (range 1.2) below its VWAP; 09:20 closes 99.0, below the VWAP again
    sig = cb.opening_signal(d, False, 1.0)
    assert [(x["t"], x["dir"], x["how"], x["breakout_t"]) for x in sig] == [(d[1]["t"], -1, "open", d[0]["t"])]
    assert cb.opening_signal(d, False, 1.3) == []                           # the first candle did not move that far
    assert cb.opening_signal(d, False, 0) == []                             # off
    green = [{**c, "o": c["c"], "c": c["o"]} for c in d[:2]] + d[2:]        # the first candle green but still closing below its VWAP: no signal
    assert cb.opening_signal(green[:1] + d[1:], False, 1.0) == []
    up = [bar(5, 9, 15, 100, 101.5, 99.9, 101.4), bar(5, 9, 20, 101.0, 101.6, 100.9, 101.5), bar(5, 9, 25, 101.5, 101.6, 101.4, 101.5)]
    s = cb.opening_signal(up, False, 1.5)
    assert [(x["dir"], x["how"]) for x in s] == [(1, "open")]
    weak_second = [up[0], bar(5, 9, 20, 101.4, 101.5, 99.5, 99.8), up[2]]  # the second candle closes back below the VWAP: no signal
    assert cb.opening_signal(weak_second, False, 1.5) == []
    wrong_colour = [up[0], bar(5, 9, 20, 101.5, 101.6, 101.0, 101.3), up[2]]    # closes above the VWAP but is red: no CE
    assert cb.opening_signal(wrong_colour, False, 1.5) == []


def test_rule_1_enters_at_the_candle_after_the_confirming_close():
    d = vwap_day()
    tail = [bar(5, (585 + 5 * k) // 60, (585 + 5 * k) % 60, 99.0, 99.1, 98.9, 99.0) for k in range(80)]
    t = rules_run(d, rules_cfg(rules_move=1.0, rules_early=0, rules_break=0), tail)
    assert len(t) == 1 and t[0]["entry_t"] == d[2]["t"] and t[0]["entry"] == 99.0   # 09:20 confirms, in at the 09:25 open
    assert rules_run(d, rules_cfg(rules_move=1.0, rules_move_on=False), tail) == [] or all(x["entry_t"] != d[2]["t"] for x in rules_run(d, rules_cfg(rules_move=1.0, rules_move_on=False), tail))


def test_rule_3_enters_on_the_break_of_the_signal_candle():
    d = vwap_day()                                                          # the 09:40 signal candle: high 100.9
    tail = [bar(5, 9, 45, 100.8, 100.85, 100.75, 100.8), bar(5, 9, 50, 100.8, 100.85, 100.75, 100.8), bar(5, 9, 55, 100.8, 101.1, 100.75, 101.0)]
    tail += [bar(5, (595 + 5 * k) // 60, (595 + 5 * k) % 60, 101.0, 101.05, 100.95, 101.0) for k in range(70)]
    now = rules_run(d, rules_cfg(), tail)
    assert now[0]["entry"] == 100.8 and now[0]["entry_t"] == tail[0]["t"]                # rule off: the next open
    on = rules_run(d, rules_cfg(rules_break=3), tail)
    assert len(on) == 1 and on[0]["entry"] == 100.9 and on[0]["entry_t"] == tail[2]["t"]  # in at the signal high when the 09:55 candle trades through it
    assert rules_run(d, rules_cfg(rules_break=2), tail) == []                             # no break within 2 candles
    down = [bar(5, 9, 45, 100.8, 100.85, 98.9, 99.0)] + tail[1:]
    assert rules_run(d, rules_cfg(rules_break=3), down) == []                             # a close back below the VWAP first cancels it
    gap = [bar(5, 9, 45, 101.2, 101.3, 101.1, 101.25)] + tail[1:]
    assert rules_run(d, rules_cfg(rules_break=3), gap)[0]["entry"] == 101.2               # a gap through the high: in at the open


def test_rule_4_a_strong_hammer_signal_candle_puts_the_stop_at_its_low():
    d = vwap_day()
    d[5] = bar(5, 9, 40, 100.6, 100.9, 99.95, 100.85)                       # green, body 0.25, lower tail 0.65 of a 0.95 range: a strong hammer
    assert cb.strong_hammer(d[5], 1, 2.0) and not cb.strong_hammer(d[5], -1, 2.0) and not cb.strong_hammer(d[5], 1, 3.0)
    off = rules_run(d, rules_cfg())
    assert off[0]["stop"] < 80                                              # the VWAP stop, 25 below the VWAP
    on = rules_run(d, rules_cfg(rules_hammer=2.0))
    assert on[0]["stop"] == 99.95 and on[0]["why"] == "15:15"
    tail = [bar(5, 9, 45, 100.85, 100.9, 99.9, 100.0)] + [bar(5, (590 + 5 * k) // 60, (590 + 5 * k) % 60, 100.0, 100.1, 99.9, 100.0) for k in range(70)]
    hit = rules_run(d, rules_cfg(rules_hammer=2.0), tail)
    assert hit[0]["why"] == "SL" and hit[0]["exit"] == 99.95                # the next candle trades below the hammer's low
    plain = [{**x, "o": 200 - x["o"], "h": 200 - x["l"], "l": 200 - x["h"], "c": 200 - x["c"]} for x in session(2) + session(3) + session(4) + d]
    mq = [bar(5, (580 + 5 * k) // 60, (580 + 5 * k) % 60, 99.1, 99.15, 99.0, 99.1) for k in range(1, 70)]
    pe = cb.simulate(plain + mq, "NIFTY", lot=1, cfg=rules_cfg(rules_hammer=2.0))["trades"]
    assert pe[0]["dir"] == -1 and pe[0]["stop"] == pytest.approx(200 - 99.95)         # an inverted hammer for a PE: the stop is its high


def test_each_rule_has_its_own_switch_that_keeps_the_number():
    d, tail = shifted_day()
    assert rules_run(d, rules_cfg(rules_move=1.0), tail)[0]["entry_t"] == d[2]["t"]                  # rule 1 on: the opening-candle entry at 09:25
    assert all(x["entry_t"] != d[2]["t"] for x in rules_run(d, rules_cfg(rules_move=1.0, rules_move_on=False), tail))   # switched off: the number stays but is ignored
    assert rules_run(d, rules_cfg(rules_early=1.0), tail)[0]["entry_t"] == d[3]["t"]                 # rule 2 on: in at once
    assert rules_run(d, rules_cfg(rules_early=1.0, rules_early_on=False), tail)[0]["entry_t"] == tail[0]["t"]
    d1 = vwap_day()
    tail1 = [bar(5, 9, 45, 100.8, 100.85, 100.75, 100.8), bar(5, 9, 50, 100.8, 100.85, 100.75, 100.8), bar(5, 9, 55, 100.8, 101.1, 100.75, 101.0)]
    tail1 += [bar(5, (595 + 5 * k) // 60, (595 + 5 * k) % 60, 101.0, 101.05, 100.95, 101.0) for k in range(70)]
    assert rules_run(d1, rules_cfg(rules_break=3), tail1)[0]["entry"] == 100.9                       # rule 3 on
    assert rules_run(d1, rules_cfg(rules_break=3, rules_break_on=False), tail1)[0]["entry"] == 100.8
    d1[5] = bar(5, 9, 40, 100.6, 100.9, 99.95, 100.85)
    assert rules_run(d1, rules_cfg(rules_hammer=2.0))[0]["stop"] == 99.95                            # rule 4 on
    assert rules_run(d1, rules_cfg(rules_hammer=2.0, rules_hammer_on=False))[0]["stop"] < 80
    assert cb.BacktestReq(symbols=["NIFTY 50"], start=dt.date(2026, 11, 1), end=dt.date(2026, 11, 2)).settings().rules_break_on is True      # all on by default


def test_swing_near_finds_only_a_close_level_ahead_of_the_entry():
    day = [bar(5, 9, 15 + 5 * k, 100, h, h - 1, 100) for k, h in enumerate([100.5, 101, 103, 101, 100.8, 100.6])]     # one swing high at 103
    assert cb.swing_near(day, 102.0, 1, 1.5) == 103
    assert cb.swing_near(day, 100.0, 1, 1.5) is None          # too far
    assert cb.swing_near(day, 103.5, 1, 1.5) is None          # already past it
    assert cb.swing_near(day[:4], 102.0, 1, 1.5) is None      # not a swing yet: only one candle after it
    low = [{**c, "h": 200 - c["l"], "l": 200 - c["h"]} for c in day]
    assert cb.swing_near(low, 98.0, -1, 1.5) == 97


def test_near_rule_skips_a_cpr_vwap_entry_just_under_an_earlier_high():
    d = vwap_day()
    base = rules_run(d, rules_cfg(strategy="cpr_vwap"))
    assert len(base) == 1
    ahead = round(101.0 - base[0]["entry"], 2)               # the earlier sessions' swing high is 101
    assert ahead > 0
    assert rules_run(d, rules_cfg(strategy="cpr_vwap", near_on=True, near_pts=ahead + 0.01)) == []
    assert len(rules_run(d, rules_cfg(strategy="cpr_vwap", near_on=True, near_pts=ahead - 0.01))) == 1
    assert len(rules_run(d, rules_cfg(strategy="cpr_vwap", near_on=False, near_pts=ahead + 0.01))) == 1


def test_trade_start_time_blocks_an_earlier_entry():
    d = vwap_day()                                                          # rule 1 enters at the 09:25 candle
    tail = [bar(5, (585 + 5 * k) // 60, (585 + 5 * k) % 60, 99.0, 99.1, 98.9, 99.0) for k in range(80)]
    assert cb.Settings().first_entry == "09:30"
    assert rules_run(d, rules_cfg(rules_move=1.0, first_entry="09:25"), tail)[0]["entry_t"] == d[2]["t"]
    assert all(t["entry_t"] != d[2]["t"] for t in rules_run(d, rules_cfg(rules_move=1.0, first_entry="09:30"), tail))


# VWAP breakout (simple): the 09:30 candle closes above the VWAP; what the next candle does decides how it is entered.
def simple_day(nxt, tail):
    rows = [(9, 15, 100, 101, 99, 100), (9, 20, 100, 100, 97, 98), (9, 25, 98, 99, 96, 97), (9, 30, 97, 106, 97, 105)]
    return [bar(3, h, m, *p) for h, m, *p in rows + [(9, 35, *nxt)] + tail]


def simple_run(nxt, tail, **kw):
    cfg = cb.Settings(strategy="vwap_simple", stop_mode="points", stop_pts=50, target_mode="none", room_min=0, **{"simple_gap": 0, **kw})
    return cb.simulate(session(1) + session(2) + simple_day(nxt, tail), "NIFTY", cfg=cfg)["trades"]


def test_simple_enters_at_the_next_open_after_a_green_close_above_the_breakout_high():
    t = simple_run((105, 109, 104, 108), [(9, 40, 108, 110, 107, 109)])
    assert [(x["dir"], x["entry"], x["entry_t"]) for x in t] == [(1, 108, bar(3, 9, 40, 0, 0, 0, 0)["t"])]


def test_simple_otherwise_waits_for_a_later_candle_to_trade_above_the_breakout_high():
    t = simple_run((105, 107, 103, 104), [(9, 40, 104, 105, 103, 105), (9, 45, 105, 108, 104, 107)])
    assert [(x["entry"], x["entry_t"]) for x in t] == [(106, bar(3, 9, 45, 0, 0, 0, 0)["t"])]


def test_simple_wait_is_cancelled_by_a_close_back_below_the_vwap():
    assert simple_run((105, 105, 103, 104), [(9, 40, 104, 104, 90, 91), (9, 45, 91, 108, 91, 92)]) == []


def test_simple_first_candle_far_from_the_cpr_top_allows_one_side_only():
    day = simple_day((105, 109, 104, 108), [(9, 40, 108, 110, 107, 109)])            # a CE day; the CPR top is 100
    cfg = lambda gap: cb.Settings(strategy="vwap_simple", stop_mode="points", stop_pts=50, target_mode="none", room_min=0, simple_gap=gap)
    dirs = lambda off, gap: [x["dir"] for x in cb.simulate(session(1) + session(2) + [{**c, **{k: c[k] + off for k in "ohlc"}} for c in day], "NIFTY", cfg=cfg(gap))["trades"]]
    assert dirs(200, 50) == [1]                     # first candle 200 above the top: CE allowed
    assert dirs(-200, 50) == []                     # 200 below it: PE only, so the CE is dropped
    assert dirs(-200, 250) == dirs(-200, 0) == [1]  # within the distance, or the rule off: both sides


def test_rule_b_stall_needs_the_day_high_ahead_and_a_flat_vwap():
    day = [bar(3, 9, m, 100, h, 99, 100) for m, h in ((15, 130), (20, 101), (25, 101))]
    t, vw = day[-1]["t"], [100, 101, 102]
    assert cb.flat_vwap_stall(day, vw, t, 105, 1, 15, 5)           # high 130 is 25 ahead, VWAP +2
    assert not cb.flat_vwap_stall(day, vw, t, 120, 1, 15, 5)       # the high is only 10 ahead
    assert not cb.flat_vwap_stall(day, vw, t, 105, 1, 15, 2)       # the VWAP moved enough


def test_rule_a_skips_an_entry_just_under_r2():
    data = session(1) + session(2) + simple_day((105, 109, 104, 108), [(9, 40, 108, 110, 107, 109)])
    lv = cb.simulate(data, "NIFTY")["days"][-1]["levels"]
    ahead = lv["pivot"] + lv["pdh"] - lv["pdl"] - 108                # R2 from the entry at 108
    base = dict(strategy="vwap_simple", stop_mode="points", stop_pts=50, target_mode="none", room_min=0, simple_gap=0)
    n = lambda **kw: len(cb.simulate(data, "NIFTY", cfg=cb.Settings(**base, **kw))["trades"])
    assert n() == 1
    assert n(r2_on=True, r2_pts=abs(ahead) + 1) == (0 if ahead >= 0 else 1)


def test_the_a_and_b_strategy_is_the_rules_strategy_with_both_on(monkeypatch):
    seen = []
    monkeypatch.setattr(cb, "flat_vwap_stall", lambda *a: seen.append(a) or True)    # rule B always says "stalled"
    run = lambda strategy: rules_run(vwap_day(), rules_cfg(strategy=strategy, r2_pts=0))
    assert run("cpr_vwap_rules") and not seen
    assert run("cpr_vwap_ab") == [] and seen


def trend_day():
    """Swing highs 110 (09:25) and 106 (09:45) make a falling line; the 10:00 candle closes above it and above the VWAP."""
    rows = [(9, 15, 100, 102, 99, 101), (9, 20, 101, 104, 100, 103), (9, 25, 103, 110, 102, 104), (9, 30, 104, 105, 100, 101), (9, 35, 101, 102, 98, 99),
            (9, 40, 99, 103, 98, 102), (9, 45, 102, 106, 101, 103), (9, 50, 103, 104, 100, 101), (9, 55, 101, 102, 99, 100), (10, 0, 100, 108, 100, 107),
            (10, 5, 107, 109, 106, 108)]
    return [bar(3, h, m, *p) for h, m, *p in rows]


def test_trendline_signals_a_close_above_a_falling_line_and_the_vwap():
    d = trend_day()
    s = cb.trendline_signals(d, weighted=False)
    assert [(x["t"], x["dir"], x["line"]) for x in s] == [(d[9]["t"], 1, [d[2]["t"], 110, d[6]["t"], 106])]
    assert s[0]["extreme"] == 99                                                          # the pullback low since the second swing high
    mirror = [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in d]
    assert [(x["dir"], x["how"]) for x in cb.trendline_signals(mirror, weighted=False)] == [(-1, "trendline")]
    assert cb.trendline_signals(d[:9], weighted=False) == []                              # not broken yet


def test_trendline_strategy_enters_at_the_next_open_and_keeps_the_line():
    cfg = cb.Settings(strategy="vwap_trendline", stop_mode="points", stop_pts=50, target_mode="none", room_min=0)
    t = cb.simulate(session(1) + session(2) + trend_day(), "NIFTY", cfg=cfg)["trades"]
    assert [(x["dir"], x["entry"], x["line"][1], x["line"][3]) for x in t] == [(1, 107, 110, 106)]


def test_swing_structure_needs_a_higher_low_for_a_ce_and_a_lower_high_for_a_pe():
    def bars(lows):
        return [{"t": i * 300, "o": v + 5, "h": v + 10, "l": v, "c": v + 5} for i, v in enumerate(lows)]
    rising = bars([100, 95, 90, 95, 100, 98, 93, 98, 104])            # swing lows 90 then 93; one swing high only
    falling = bars([100, 95, 90, 95, 100, 92, 85, 92, 100])           # swing lows 90 then 85
    assert cb.structure_ok(rising, 1) and not cb.structure_ok(falling, 1)
    assert not cb.structure_ok(rising, -1)                            # fewer than two swing highs
    lower_highs = bars([80, 90, 100, 90, 80, 85, 95, 85, 75])         # highs 110 then 105
    assert cb.structure_ok(lower_highs, -1)
    assert not cb.structure_ok(rising[:7], 1)                         # the second low is not confirmed yet


def test_removed_built_ins_are_kept_per_user_without_repeats(monkeypatch):
    store = {}

    async def get(pool, key, default=""):
        return store.get(key, default)

    async def put(pool, key, value):
        store[key] = value

    async def who(request):
        return None, {"id": 7}

    monkeypatch.setattr(cb.auth, "get_setting", get)
    monkeypatch.setattr(cb.auth, "set_setting", put)
    monkeypatch.setattr(cb, "_preset_user", who)
    import asyncio
    out = asyncio.run(cb.save_hidden(cb.HiddenBody(hidden=["ema", "ema", "", "liq"]), None))
    assert out == {"hidden": ["ema", "liq"]}
    assert asyncio.run(cb._hidden(None, {"id": 7})) == ["ema", "liq"] and asyncio.run(cb._hidden(None, {"id": 8})) == []
