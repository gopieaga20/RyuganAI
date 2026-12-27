"""The owner's four strategies: entries, targets, stops and price action."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cpr_backtest as cb
import doc_strategies as ds
import own_strategies as own


def c(m, o, h, l, cl, d=2):
    t = int(dt.datetime(2026, 12, d, 9, 15, tzinfo=ds._IST).timestamp()) + m * 60
    return {"t": t, "o": o, "h": h, "l": l, "c": cl, "v": 1}


PREV = [c(0, 1000, 1050, 950, 1000, d=1)]          # P 1000, CPR 1000-1000, R1 1050, R2 1100, S1 950


def test_an_open_past_r1_aims_at_r2_only():
    assert own.targets({"d": 1, "r1": 1050, "r2": 1100, "opened_past": True}, 1020, True) == (None, 1100)
    assert own.targets({"d": -1, "r1": 950, "r2": 900, "opened_past": False}, 940, True) == (None, 900)


def test_price_action_candle():
    assert own.confirms(c(0, 10, 20, 9, 19), c(0, 15, 16, 14, 15), 1)          # solid green body
    assert not own.confirms(c(0, 10, 20, 9, 12), c(0, 15, 16, 14, 15), 1)      # small body under a long upper wick
    assert own.engulfs(c(0, 9, 20, 8, 19), c(0, 15, 16, 9, 10), 1) and not own.engulfs(c(0, 9, 20, 8, 19), c(0, 10, 16, 9, 15), 1)


def test_smc_needs_sweep_break_gap_and_the_ote_return():
    flat = [(1000, 1004, 996, 1000)] * 2
    shape = flat + [(1000, 1010, 998, 1002)] + flat + [(1000, 1002, 990, 1000)] + flat + [     # a swing high 1010 and a swing low 990
        (996, 998, 985, 995),                                                                 # sweeps 990 and closes back
        (995, 1006, 994, 1005), (1006, 1030, 1004, 1028), (1028, 1032, 1014, 1030),           # break of 1010, leaving a gap 1006-1014
        (1030, 1031, 999, 1008)]                                                              # back into the gap, past 0.62, red: not yet
    today = [c(i * 5, *x) for i, x in enumerate(shape + [(1001, 1016, 1000, 1015)])]           # green in the zone: the signal
    before = [c(0, 1000, 1001, 999, 1000, d=1)]
    (s,), _ = own.signals("r_smc", today, before, False, pa_entry=False)
    assert (s["i"], s["d"], s["stop"]) == (len(today) - 1, 1, 985)
    assert own.signals("r_smc", today[:-1], before, False, pa_entry=False)[0] == []


def test_all_four_run_in_the_backtest_and_60_minutes_has_no_first_15():
    bars = [c(i * 5, 1000, 1004, 996, 1000, d=d) for d in (1, 2, 3) for i in range(75)]
    for key in own.NAMES:
        got = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 12, 3), dt.date(2026, 12, 3), cb.Settings(strategy=key))
        assert got["days"][-1]["trades"] == got["trades"]
    hourly = cb.resample(bars, 60, 5)
    assert own.signals("r_orb", hourly[-7:], hourly[:-7], False)[0] == []


def test_cpr_waits_for_the_price_to_come_back_to_the_line():
    today = [c(0, 1000, 1001, 994, 998), c(5, 998, 1012, 997, 1010), c(10, 1010, 1020, 1008, 1018), c(15, 1012, 1016, 1001, 1015)]     # candle 1 only crosses: it opened below
    at = lambda bars, **kw: [(s["i"], s["d"]) for s in own.signals("r_cpr", bars, PREV, False, pa_entry=False, **kw)[0]]
    assert at(today, retest=False) == [(2, 1)]
    assert at(today[:3]) == []                                                  # broke out, has not come back
    assert at(today, skip_shapes=False) == [(3, 1)]
    assert at(today) == []                                                      # that pullback candle is a hammer


def test_cpr_stop_needs_the_whole_candle_across_vwap():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1001, 1012, 1001, 1010), c(10, 1010, 1011, 990, 992), c(15, 992, 993, 980, 985)]
    sig = {"d": 1, "i": 0, "full": True}
    vwap = [1000.0] * 4
    w = own.walk(sig, today, vwap, None, None, None, False, False)
    assert (w["why"], w["exit"]) == ("SL (close)", 985)                          # candle 2 opened above: not the stop yet
    assert own.walk({**sig, "full": False}, today, vwap, None, None, None, False, False)["exit"] == 992


def test_cpr_gap_day_needs_the_pivot_retest_and_then_the_whole_body_beyond():
    at = lambda bars: [(s["i"], s["d"]) for s in own.signals("r_cpr", bars, PREV, False, pa_entry=False)[0]]
    opened = [c(0, 980, 985, 975, 982), c(5, 982, 1004, 981, 1002)]            # gap down, then a candle that only closes above the CPR
    assert at(opened) == []
    assert at(opened + [c(10, 1003, 1012, 1001, 1010)]) == [(2, 1)]            # the pivot was touched; this one is wholly above
    away = [c(0, 960, 965, 955, 962), c(5, 962, 975, 961, 970)]                # never came back to the pivot
    assert at(away) == []


def test_every_cpr_signal_candle_opens_and_closes_beyond_both_lines():
    import random
    random.seed(1)
    seen = 0
    for _ in range(200):
        bars, price = [], random.randint(970, 1030)
        for i in range(60):
            o, price = price, price + random.randint(-12, 12)
            bars.append(c(i * 5, o, max(o, price) + 4, min(o, price) - 4, price))
        for retest in (True, False):
            sigs, vwap = own.signals("r_cpr", bars, PREV, False, retest=retest)
            for s in sigs:
                seen += 1
                line = max(1000, vwap[s["i"]]) if s["d"] > 0 else min(1000, vwap[s["i"]])
                assert own.beyond(bars[s["i"]], line, s["d"])
    assert seen


def test_cpr_enters_at_the_signal_candles_close():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1001, 1012, 1001, 1010), c(10, 1011, 1062, 1009, 1055)]
    sig = {"d": 1, "i": 1, "full": True, "at_close": True}
    w = own.walk(sig, today, [1000.0] * 3, None, None, 1050, False, False)
    assert (w["entry"], w["entry_t"], w["why"]) == (1010, today[2]["t"], "Target")        # the signal candle's close, at the time it closed
    last = own.walk(sig, today[:2], [1000.0] * 2, None, None, 1050, False, False)
    assert (last["entry"], last["why"], last["exit_t"]) == (1010, "end of data", last["entry_t"])
    full = [c(10, 1000, 1001, 994, 998), c(15, 1003, 1012, 1002, 1010)]       # not before 09:30
    got = cb.own_day(cb.Settings(strategy="r_cpr", own_retest=False, own_break=False), "NIFTY", dt.date(2026, 12, 2), full, PREV, 1, 0.5, True)
    (t,) = got                                                                     # entered although no later candle exists yet
    assert (t["entry"], t["at_close"], t["signal_t"]) == (1010, True, full[1]["t"])


def test_cpr_skips_a_candle_far_from_the_lines():
    today = [c(0, 1000, 1001, 994, 998), c(5, 1025, 1062, 1020, 1060)]       # opens above VWAP (about 1022) as well
    at = lambda far: [s["i"] for s in own.signals("r_cpr", today, PREV, False, retest=False, max_away=far)[0]]
    assert at(0) == [1] and at(100) == [1] and at(50) == []                     # 60 above the CPR


def test_after_the_fixed_points_only_a_reversal_candle_ends_the_trade_before_target_1():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1000, 1025, 999, 1022), c(10, 1022, 1023, 1001, 1003), c(15, 1003, 1070, 1002, 1065)]
    sig = {"d": 1, "i": 0, "full": True, "at_close": True}
    run = lambda bars, lock: own.walk(sig, bars, [990.0] * len(bars), None, None, 1060, False, False, lock=lock)
    assert (run(today, 1020)["why"], run(today, 1020)["points"]) == ("Target", 60)          # red, but above the low before: a bounce
    turned = today[:2] + [c(10, 1022, 1023, 990, 996), today[3]]                              # red and below the low before
    assert (run(turned, 1020)["why"], run(turned, 1020)["points"]) == ("Reversal after lock", -4)
    assert (run(today, None)["why"], run(today, None)["points"]) == ("Target", 60)
    assert run(today[:2] + [c(10, 1022, 1062, 1021, 1061)], 1020)["why"] == "Target"      # no reversal: on to the strategy's target
    half = own.walk(sig, today[:2] + [c(10, 1022, 1045, 1021, 1041), c(15, 1041, 1042, 1005, 1008)], [990.0] * 4, None, 1040, 1060, False, False, lock=1020)
    assert (half["why"], half["points"]) == ("Locked points", 30)                             # half at Target 1 (+40), the rest at +20


def test_a_doji_or_hammer_is_not_an_entry_candle():
    bar = lambda o, h, l, close: {"o": o, "h": h, "l": l, "c": close}
    assert own.undecided(bar(100, 105, 95, 100.5))        # doji
    assert own.undecided(bar(103, 106, 96, 105))          # hammer
    assert own.undecided(bar(105, 106, 96, 103))          # hammer, red
    assert own.undecided(bar(97, 104, 94, 95))            # inverted hammer
    assert own.undecided(bar(23911.2, 23922.8, 23903.05, 23904.05))  # inverted hammer of 29 May: wick 1.6 times the body
    assert not own.undecided(bar(96, 106, 95, 105))       # solid body
    assert not own.undecided(bar(99, 106, 94, 103))       # wicks on both sides, a real body


def test_entry_waits_for_the_signal_candle_high_to_be_crossed():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1001, 1012, 1001, 1010), c(10, 1010, 1011, 1005, 1008), c(15, 1009, 1020, 1008, 1018)]
    sig, vwap = {"d": 1, "i": 1, "at_close": True}, [1000.0] * 4
    got = own.breakout_entry(sig, today, vwap)
    assert (got["n"], got["price"], got["at_close"]) == (3, 1012, False)         # candle 2 stayed under the high
    assert own.breakout_entry(sig, today[:3], vwap) is None                      # not crossed yet
    assert own.breakout_entry(sig, [*today[:2], c(10, 999, 1000, 990, 992), today[3]], vwap) is None   # back below VWAP first
    w = own.walk(got, today, vwap, 1009.0, None, None, False, False)
    assert (w["entry"], w["why"], w["exit"]) == (1012, "SL", 1009.0)             # a stop in the entry candle is taken, at the stop


def test_s2_waits_for_vwap_to_be_retested():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1000, 1012, 999, 1011), c(10, 1011, 1016, 1008, 1015), c(15, 1012, 1018, 1002, 1017), c(20, 1017, 1025, 1016, 1024)]
    vwap = [1005.0] * 5
    assert own._line_retest(today, 1, 1, vwap, False) == 3                       # candle 2 never came back to VWAP
    assert own._line_retest([*today[:2], c(10, 1011, 1012, 1000, 1002)], 1, 1, vwap, False) is None      # closed back below it


def test_s2_stop_is_a_close_beyond_the_crossover_candle():
    today = [c(0, 1000, 1001, 999, 1000), c(5, 1010, 1012, 1004, 1006), c(10, 1006, 1007, 990, 1004.5), c(15, 1005, 1006, 990, 1002)]
    sig = {"d": 1, "i": 0, "close_level": 1004}
    w = own.walk(sig, today, [1005.0] * 4, None, None, None, False, False)
    assert (w["why"], w["exit"], w["stop"]) == ("SL (close)", 1002, 1004)        # a dip below it, or a close under VWAP only, does not stop


def test_s3_setup_is_drawn():
    bars = [{"t": 1000 + i} for i in range(10)]
    sweep = {"x": 100, "i": 1, "level": 120, "bos": 4, "peak": 140, "fvg": (125, 118, 2)}
    got = own._smc_drawing(sweep, 1, bars, 7)
    assert [z.get("label", z["kind"]) for z in got] == ["sweep", "BOS", "FVG", "OTE"]
    assert (got[2]["top"], got[2]["bottom"], got[2]["from"], got[2]["to"]) == (125, 118, 1002, 1007)
    assert (round(got[3]["top"], 1), round(got[3]["bottom"], 1)) == (115.2, 108.4)        # 62% to 79% back from the peak


def test_s4_enters_on_the_pullback_candles_high():
    today = [c(0, 1000, 1005, 995, 1002), c(5, 1002, 1006, 998, 1003), c(10, 1003, 1010, 1000, 1004),      # a green first 15 minutes, high 1010
             c(15, 1004, 1020, 1003, 1018), c(20, 1013, 1019, 1012, 1015), c(25, 1016, 1024, 1014, 1022)]
    (s,), _ = own.signals("r_orb", today, PREV, False, vol=0)
    assert (s["i"], s["d"], s["n"], s["price"], s["close_level"]) == (4, 1, 5, 1019, 1003)
    assert own.signals("r_orb", today, PREV, False, vol=1.5)[0] == []                       # every candle has the same volume
    loud = today[:3] + [{**today[3], "v": 5}] + today[4:]
    assert len(own.signals("r_orb", loud, PREV, False, vol=1.5)[0]) == 1


def test_s4_failed_breakout_takes_the_other_side():
    today = [c(0, 1000, 1005, 995, 1002), c(5, 1002, 1006, 998, 1003), c(10, 1003, 1010, 1000, 1004),
             c(15, 1004, 1020, 1003, 1018), c(20, 1018, 1019, 990, 992), c(25, 992, 993, 980, 982)]
    (s,), _ = own.signals("r_orb", today, PREV, False, vol=0)
    assert (s["i"], s["d"], s["price"], s["close_level"]) == (4, -1, 990, 1019)


def test_own_points_are_not_scaled():
    scale = lambda unit, und: cb.scale(und, 84000.0, cb.Settings(unit=unit))
    assert scale("own", "SENSEX") == scale("own", "NIFTY") == 1.0
    assert scale("pts", "SENSEX") == 84000 / 25000 and scale("pct", "SENSEX") == 840


def test_orb_is_skipped_under_an_earlier_resistance():
    day = 86400
    bar = lambda m, o, h, low, close, back=0: {**c(m, o, h, low, close), "t": c(m, o, h, low, close)["t"] - back * day}
    turn = [bar(m, 1000, h, 999, 1000, 1) for m, h in ((0, 1001), (5, 1002), (10, 1012), (15, 1002), (20, 1001))]      # a swing high at 1012 yesterday
    today = [bar(0, 1000, 1004, 999, 1002), bar(5, 1002, 1005, 1000, 1003), bar(10, 1003, 1006, 1001, 1004),
             bar(15, 1004, 1011, 1003, 1010), bar(20, 1007, 1010, 1007, 1008), bar(25, 1008, 1020, 1007, 1019), bar(30, 1019, 1022, 1018, 1021)]
    run = lambda near: cb.own_day(cb.Settings(strategy="r_orb", own_vol=0, own_sr_near=near, own_pa_exit=False, stop_mode="rule", target_mode="rule", first_entry="09:15"),
                                  "NIFTY", dt.date.fromtimestamp(today[0]["t"]), today, turn, 1, 0.5, True)
    assert len(run(0)) == 1 and len(run(1)) == 1                       # off, or the turn (2 points above the entry at 1010) is farther than allowed
    assert run(5) == []


def test_orb_skips_a_signal_candle_of_the_wrong_colour():
    today = [c(0, 1000, 1004, 999, 1002), c(5, 1002, 1005, 1000, 1003), c(10, 1003, 1006, 1001, 1004),
             c(15, 1004, 1011, 1003, 1010), c(20, 1009, 1010, 1007, 1008), c(25, 1008, 1020, 1007, 1019)]      # the pullback candle is red
    at = lambda **kw: [s["d"] for s in own.signals("r_orb", today, PREV, False, vol=0, **kw)[0]]
    assert at(colour=False) == [1]
    assert at() == []


def test_s2_signal_candle_has_its_whole_body_beyond_vwap():
    assert own.solid({"o": 101, "c": 103}, 100, 1) and own.solid({"o": 99, "c": 97}, 100, -1)
    assert not own.solid({"o": 103, "c": 101}, 100, 1)                          # red above the line
    assert not own.solid({"o": 99, "c": 103}, 100, 1)                           # green, but opened below it
    assert not own.solid({"o": 97, "c": 99}, 100, -1)                           # green below the line


def test_s5_breaks_retraces_and_enters_on_the_candles_high():
    lv = {"TC": 1012, "BC": 1000}
    today = [c(0, 1000, 1005, 995, 1002), c(5, 1002, 1006, 998, 1003), c(10, 1003, 1010, 1000, 1004),      # first 15 minutes: high 1010, under the CPR top
             c(15, 1004, 1020, 1003, 1018), c(20, 1014, 1019, 1011, 1017), c(25, 1017, 1024, 1016, 1022)]
    vwap = [1000.0] * len(today)
    assert own._cpr_orb(today, lv, vwap, False) == [{"i": 4, "d": 1, "n": 5, "price": 1019, "cross": 3}]
    failed = today[:4] + [c(20, 1014, 1015, 1008, 1009), c(25, 1009, 1024, 1008, 1022)]                    # closed back inside: no entry off it
    assert own._cpr_orb(failed, lv, vwap, False) == []
    held = today[:4] + [c(20, 1014, 1019, 1009, 1017)] + today[5:]                                      # the pivots here: the level is 1010
    (s,), _ = own.signals("r_cprorb", held, PREV, False, pa_entry=False)
    assert (s["d"], s["close_level"]) == (1, 1003)


def test_s6_holds_a_line_from_above_and_aims_at_the_next_two(monkeypatch):
    monkeypatch.setattr(own, "formed", lambda *a: True)
    lv = own.pivot_levels(PREV)                                        # CPR 1000, R1 1050, R2 1100, R3 1150
    today = [c(0, 1060, 1070, 1055, 1065), c(5, 1052, 1064, 1048, 1062), c(10, 1062, 1072, 1060, 1070)]     # down to R1, green above it, then its high crossed
    assert own._levels(today, lv, False) == [{"i": 1, "d": 1, "n": 2, "price": 1064, "cross": 1, "level": 1050, "r1": 1100, "r2": 1150}]
    (s,), _ = own.signals("r_levels", today, PREV, False, pa_entry=False)
    assert (s["d"], s["close_level"], s["r1"], s["r2"]) == (1, 1050, 1100, 1150)
    red = [today[0], c(5, 1063, 1064, 1048, 1052), today[2]]
    assert own._levels(red, lv, False) == []
    lost = [today[0], today[1], c(10, 1060, 1062, 1040, 1045)]         # closed back under the line before the high was crossed
    assert own._levels(lost, lv, False) == []
    assert own.targets({"d": 1, "r1": None, "r2": None, "opened_past": False}, 1200, True) == (None, None)


def test_s6_reversal_from_s1_does_not_need_price_to_come_from_above(monkeypatch):
    monkeypatch.setattr(own, "formed", lambda *a: True)
    lv = own.pivot_levels(PREV)                                        # S1 950
    today = [c(0, 960, 962, 948, 949), c(5, 949, 965, 947, 960), c(10, 960, 970, 958, 968)]     # sitting on S1, then a green candle off it
    (s,) = own._levels(today, lv, False)
    assert (s["i"], s["d"], s["level"], s["price"]) == (1, 1, 950, 965)
    up = [c(0, 1040, 1052, 1038, 1051), c(5, 1051, 1053, 1035, 1040), c(10, 1040, 1042, 1030, 1032)]     # the PE mirror off R1 1050
    (s,) = own._levels(up, lv, False)
    assert (s["i"], s["d"], s["level"]) == (1, -1, 1050)


def test_s6_needs_a_swing_low_then_high_and_a_higher_low():
    lows = [110, 108, 100, 106, 112, 118, 114, 108, 105, 107]            # swing low 100, swing high, then a dip that holds at 105
    bars = [c(i * 5, x, x + 4, x, x + 2) for i, x in enumerate(lows)]
    assert own.formed(bars, 9, 1) and not own.formed(bars, 9, -1)
    assert not own.formed(bars, 4, 1)                                    # no swing high yet
    broke = bars[:8] + [c(40, 99, 103, 98, 101), bars[9]]                # the dip went under the swing low
    assert not own.formed(broke, 9, 1)
    mirror = [c(i * 5, 300 - x, 300 - x, 296 - x, 298 - x) for i, x in enumerate(lows)]
    assert own.formed(mirror, 9, -1)


def _five(rows):
    """5-minute candles of 6 January from 9:15: (open, high, low, close)."""
    t0 = int(dt.datetime(2026, 1, 6, 9, 15, tzinfo=own.ds._IST).timestamp())
    return [{"t": t0 + 300 * i, "o": o, "h": h, "l": l, "c": c, "v": 0} for i, (o, h, l, c) in enumerate(rows)]


def test_s7_breaks_the_first_5_minute_candle_and_a_failed_break_frees_the_side():
    today = _five([(1000, 1010, 990, 1005), (1005, 1008, 995, 1000), (1000, 1009, 996, 1002), (1002, 1020, 1001, 1018),
                   (1018, 1019, 1000, 1004), (1004, 1025, 1003, 1022), (1022, 1030, 1020, 1028)])
    got = own._five_orb(today, [], 0.2)
    # 9:30 closes over the first candle's high (1010); 9:35 closes back inside (failed); 9:40 breaks it again
    assert [(i, d) for i, d, _ in got] == [(3, 1), (5, 1)]                  # 9:45 holds outside: no new signal
    assert all(risk >= today[i]["c"] * 0.003 for i, _, risk in got)


def test_s7_one_signal_a_side_while_the_break_holds_and_none_inside_the_buffer():
    held = _five([(1000, 1010, 990, 1005), (1005, 1008, 995, 1000), (1000, 1009, 996, 1002), (1002, 1020, 1001, 1018),
                  (1018, 1022, 1015, 1019), (1019, 1021, 1014, 1016)])
    assert [(i, d) for i, d, _ in own._five_orb(held, [], 0.2)] == [(3, 1)]
    near = _five([(1000, 1010, 990, 1005), (1005, 1008, 995, 1000), (1000, 1009, 996, 1002), (1002, 1012, 1001, 1011)])
    assert own._five_orb(near, [], 0.2) == []                          # 1011 is within 0.2% of the 1010 high


def test_s7_runs_in_the_engine_with_targets_at_one_and_two_r():
    day = _five([(1000, 1010, 990, 1005), (1005, 1008, 995, 1000), (1000, 1009, 996, 1002), (1002, 1020, 1001, 1019), (1019, 1200, 1018, 1180)])
    before = [{**c, "t": c["t"] - 86400} for c in day]
    cfg = cb.Settings(strategy="r_orbx", stop_mode="rule", target_mode="rule", own_retest=False, own_pa_entry=False, own_pa_exit=False)
    got = cb.own_day(cfg, "NIFTY", dt.date(2026, 1, 6), day, before, 1, 0.5, True)
    assert "r_orbx" in own.NAMES and len(got) == 1
    t = got[0]
    assert t["entry"] == 1019 and t["why"] == "Target"
    assert abs(t["t1"] - (t["entry"] + t["risk"])) < 0.02 and abs(t["target"] - (t["entry"] + 2 * t["risk"])) < 0.02


def test_the_backtest_chart_draws_only_the_lines_a_strategy_uses():
    day = _five([(1000, 1010, 990, 1005), (1005, 1008, 995, 1000), (1000, 1009, 996, 1002), (1002, 1020, 1001, 1018)])
    before = [{**c, "t": c["t"] - 86400} for c in day]
    names = lambda key, targets=True: [x["title"] for x in own.drawing(key, day, before, targets)["lines"]]
    assert names("r_cpr") == ["CPR top", "CPR bottom", "Pivot", "R1", "R2", "S1", "S2"]
    assert names("r_orb") == ["R1", "R2", "S1", "S2", "15m high", "15m low"]
    assert names("r_orb", False) == ["15m high", "15m low"]
    assert names("r_levels") == ["S3", "S2", "S1", "CPR bottom", "CPR top", "R1", "R2", "R3"]
    assert names("r_orbx") == ["ORB high", "ORB mid", "ORB low"] and own.drawing("r_orbx", day, before)["vwap"] is True
    assert [x["points"][0]["v"] for x in own.drawing("r_orbx", day, before)["lines"]] == [1010, 1000, 990]
    assert own.drawing("r_orb", day, before)["lines"][-2]["points"][0]["v"] == 1010
    cfg = cb.Settings(strategy="r_orb")
    got = cb.day_chart({"bars": before + day, "cfg": cfg, "weighted": False, "tf": 5, "levels": {}, "strategy": "r_orb", "und": "NIFTY"}, "2026-01-06")
    assert got["explain"]["own"] and got["explain"]["lines"]


def test_s7_enters_when_price_comes_back_inside_the_first_candle_across_vwap():
    down = _five([(1000, 1010, 990, 1005), (1005, 1006, 980, 985), (985, 1006, 984, 1004), (1004, 1007, 1000, 1005)])
    vwap = [x[0] for x in own.ds.lines(down, False, 1.0)]
    assert [(i, d) for i, d, _ in own._five_orb(down, [], 0.2, vwap)] == [(1, -1), (2, 1)]      # the breakdown PE, then one CE back inside
    assert [(i, d) for i, d, _ in own._five_orb(down, [], 0.2)] == [(1, -1)]
    assert [(i, d) for i, d, _ in own._five_orb(down, [], 0.2, [2000] * 4)] == [(1, -1)]        # under VWAP: no CE


def test_s7_enters_on_the_retracement_candles_high_after_the_line():
    today = _five([(1000, 1010, 990, 1005), (1005, 1009, 1001, 1008), (1012, 1020, 1004, 1006), (1006, 1009, 1003, 1008), (1008, 1024, 1007, 1022)])
    vwap = [995] * len(today)
    assert [(j, d, n, price) for j, d, _, n, price in own._orb_pullback(today, [], vwap)] == [(2, 1, 4, 1020)]   # red at the line, then its high
    assert own._orb_pullback(today[:4], [], vwap) == []                                       # its high not crossed yet
    assert own._orb_pullback(today, [], [1007] * len(today)) == []                            # the red candle closed under VWAP


def test_s7_back_inside_is_entered_on_that_candles_close():
    today = _five([(1000, 1010, 990, 1005), (1005, 1006, 980, 985), (985, 1006, 984, 1004), (1004, 1007, 1000, 1005)])
    before = [{**c, "t": c["t"] - 86400} for c in today]
    got = own.signals("r_orbx", today, before, False, pa_entry=False)[0]
    assert [(s["i"], s["d"], s["at_close"]) for s in got] == [(2, 1, True)]                   # no wait: the close back inside, above VWAP
    assert got[0]["stop"] < 1004 < got[0]["r1"]
