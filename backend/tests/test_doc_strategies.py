"""The twelve strategies of the owner's strategy sheet: each entry rule, the close-based stop, the targets and the exits."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cpr_backtest as cb
import doc_strategies as ds

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def bar(day, i, o, h, l, c):
    return {"t": int(dt.datetime(2026, 11, day, 9, 15, tzinfo=IST).timestamp()) + i * 300, "o": o, "h": h, "l": l, "c": c, "v": 0}


def day(rows, d=1, n=5):
    """Candles as offsets from 1000 (mirrored for d = -1)."""
    out = []
    for i, (o, h, l, c) in enumerate(rows):
        o, h, l, c = (1000 + d * x for x in (o, h, l, c))
        out.append(bar(n, i, o, max(h, l), min(h, l), c))
    return out


def test_twelve_strategies_each_with_a_name_and_a_side():
    assert len(ds.SHEET) == 12 and set(ds.DIRS) == set(ds.NAMES)
    assert sum(ds.DIRS[k] > 0 for k in ds.SHEET) == 6 and ds.DIRS["doc_pivot_pe"] == -1
    for key in ds.NAMES:
        assert cb.BacktestReq(symbols=["NIFTY"], start=dt.date(2026, 1, 1), end=dt.date(2026, 2, 1), strategy=key, stop_mode="rule", target_mode="rule").settings().strategy == key


# yesterday: opens 1050, high 1100, low 1000, closes 1040
PREV = [(50, 100, 50, 90), (90, 90, 0, 40)]
# gap below 0, close back above, retest holds, cross of the close (40), one more close above it
GAP = [(-30, -20, -40, -25), (-25, 10, -28, 8), (8, 15, 2, 12), (12, 20, 1, 18), (18, 45, 17, 44), (44, 55, 43, 52), (52, 60, 51, 58)]


def gap(d, rows=GAP):
    prev = day(PREV, d, 4)
    return ds.signals("doc_gap_ce" if d > 0 else "doc_gap_pe", day(rows, d), prev, 1.0, 3, 2.0, False)


def test_gap_reversal_both_ways():
    for d in (1, -1):
        (s,), _ = gap(d)
        assert s["i"] == 5 and s["stop"] == 1000 + d * 1 and s["t1"] == 1000 + d * 50 and s["target"] == 1000 + d * 100


def test_the_gap_is_measured_from_yesterdays_close():
    # opens below yesterday's close but above its low, dips under the low and closes back: a setup
    for d in (1, -1):
        (s,), _ = gap(d, [(20, 22, -10, 8)] + GAP[2:])
        assert s["stop"] == 1000 + d * 1
    assert gap(1, [(45, 46, -40, -25)] + GAP[1:])[0] == []          # opened above yesterday's close: no gap down


def test_a_close_back_below_the_low_starts_again():
    assert gap(1, GAP[:3] + [(12, 13, -10, -5)] + GAP[4:])[0] == []


def test_stop_is_hit_only_on_a_close():
    rows = GAP + [(58, 59, -20, 30), (30, 31, -5, -2), (0, 1, 0, 1)]
    today = day(rows)
    (s,), band = gap(1, rows)
    s = {**s, "t1": None, "target": None}
    w = ds.walk("doc_gap_ce", s, today, band, False)
    assert w["why"] == "SL (close)" and w["exit"] == 998                  # the wick to 980 did not stop it


def test_half_at_the_first_target():
    today = day(GAP + [(58, 70, 50, 60), (60, 110, 59, 108)])
    s = {"i": 5, "stop": 1001, "t1": 1065, "target": 1100}
    band = [(0, 0, 0)] * len(today)
    entry = 1052
    w = ds.walk("doc_gap_ce", s, today, band, False, ds.conditions("doc_gap_ce", "run"))
    assert w["why"] == "Target" and w["points"] == 0.5 * (1065 - entry) + 0.5 * (1100 - entry)
    # as the sheet has it now: reaching Target 1 closes the whole trade
    w = ds.walk("doc_gap_ce", s, today, band, False)
    assert w["why"] == "Target" and w["points"] == 1065 - entry and w["target"] == 1065 and w["t1"] is None
    # "run": after Target 1 the rest leaves at the entry, so the trade stays in profit
    back = day(GAP + [(58, 70, 50, 60), (60, 61, -40, -30)])
    w = ds.walk("doc_gap_ce", s, back, band + [(0, 0, 0)], False, ds.conditions("doc_gap_ce", "run"))
    assert w["why"] == "Trail stop" and w["points"] == 0.5 * (1065 - entry)


SWING = [(5, 10, 0, 8), (8, 40, 8, 38), (38, 70, 37, 69), (69, 100, 68, 98)]        # 0.618 retracement 38.2, 0.786 21.4


def test_fib_pullback_needs_the_candle_after_the_close_back_past_618():
    # a rise of 0 to 100: 0.618 is 61.8 (above 0.5), the 0.786 retracement 21.4
    rows = SWING + [(98, 99, 60, 60), (60, 64, 45, 63), (63, 70, 62, 68)]
    for d in (1, -1):
        (s,), _ = ds.signals("doc_fibpb_ce" if d > 0 else "doc_fibpb_pe", day(rows, d), [], 1.0, 3, 2.0, False)
        assert s["i"] == 6 and s["stop"] == 1000 + d * 45 and s["t1"] == 1000 + d * 100 and abs(s["target"] - (1000 + d * 161.8)) < 0.01
    weak = SWING + [(98, 99, 60, 60), (60, 64, 45, 63), (63, 64, 56, 57)]                      # the next candle is red
    assert ds.signals("doc_fibpb_ce", day(weak), [], 1.0, 3, 2.0, False)[0] == []
    (plain,), _ = ds.signals("doc_fibpb_ce", day(weak), [], 1.0, 3, 2.0, False, flip="confirm")
    assert plain["i"] == 5


def test_a_close_beyond_the_786_retracement_cancels_the_pullback():
    rows = SWING + [(98, 99, 15, 18), (38, 70, 25, 65), (65, 72, 64, 70)]
    assert ds.signals("doc_fibpb_ce", day(rows), [], 1.0, 3, 2.0, False)[0] == []


def test_failed_bounce_draws_a_second_fib_and_trades_its_618():
    # 0.618 (61.8) gives way; the move runs from 100 down to 10, so the second 0.618 is 44.4, its 0.5 is 55 and 1.618 is -45.6
    rows = SWING + [(98, 99, 55, 58), (58, 60, 40, 45), (45, 46, 15, 18), (18, 19, 10, 12), (12, 50, 12, 46), (46, 47, 38, 40), (40, 41, 30, 33)]
    for d in (1, -1):
        (s,), _ = ds.signals("doc_failfib_pe" if d > 0 else "doc_failfib_ce", day(rows, d), [], 1.0, 3, 2.0, False)
        assert s["i"] == 10 and s["stop"] == 1000 + d * 55 and s["t1"] == 1000 + d * 10 and abs(s["target"] - (1000 - d * 45.62)) < 0.01
        assert s["leg"]["start"] == 1000 + d * 100 and s["leg"]["end"] == 1000 + d * 10
    held = SWING + [(98, 99, 55, 58), (58, 72, 57, 70), (70, 71, 38, 40), (40, 41, 30, 33)]     # closed back past the first 0.618
    assert ds.signals("doc_failfib_pe", day(held), [], 1.0, 3, 2.0, False)[0] == []


def test_rejection_candle():
    assert ds.pin({"o": 10, "h": 11, "l": 0, "c": 11}) and ds.pin({"o": 1, "h": 10, "l": 0, "c": 0})
    assert not ds.pin({"o": 0, "h": 10, "l": 0, "c": 10})


def test_band_rejection_is_skipped_when_the_other_band_is_too_near():
    today = day([(0, 1, -1, 0)] * 6 + [(0, 30, 0, 30), (30, 200, 1, 2)])
    assert ds.signals("doc_brej_pe", today, [], 1.0, 3, 1.0, False)[0] == []


def test_every_strategy_runs_in_the_backtest():
    bars = [bar(d, i, 1000, 1001, 999, 1000) for d in (3, 4) for i in range(75)] + day(SWING + [(98, 99, 60, 62), (50, 52, 35, 51), (51, 60, 50, 59)])
    for key in ds.NAMES:
        got = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cb.Settings(strategy=key))
        assert got["days"][-1]["trades"] == got["trades"]


def test_setup_adds_the_twelve_and_keeps_the_owners_own(monkeypatch):
    import setup_doc_strategies as setup
    mine = [{"name": "Mine", "cfg": {}, "approved": True, "settings": cb.Settings(strategy="liq")}]
    saved = {"NIFTY": {"strategies": ["Mine"], "paper": True, "alert": True, "lots": 2, "max_trades": 2, "fund_check": "show"}}
    running, out = setup.plan(mine, saved, ["NIFTY 50", "SENSEX"], paper=True, alerts=False, remove=False)
    assert len(running) == 13 and not any(e["approved"] for e in running[1:])
    assert out["NIFTY"]["strategies"][0] == "Mine" and len(out["NIFTY"]["strategies"]) == 13 and out["NIFTY"]["lots"] == 2
    assert out["SENSEX"]["paper"] and len(out["SENSEX"]["strategies"]) == 13 and out["SENSEX"]["alert"]        # "Mine" already alerted on the Sensex
    for e in running[1:]:
        assert cb.BacktestReq(symbols=["NIFTY"], start=dt.date(2026, 1, 1), end=dt.date(2026, 2, 1), **e["cfg"])
    again, out2 = setup.plan(running, out, ["NIFTY 50", "SENSEX"], paper=False, alerts=False, remove=True)
    assert [e["name"] for e in again] == ["Mine"] and out2["SENSEX"]["strategies"] == ["Mine"]


def test_explain_reports_every_step_without_changing_the_signals():
    base = dt.datetime(2026, 11, 5, 9, 15, tzinfo=ds._IST).timestamp()
    rows = lambda start, n: [{"t": int(start + i * 300), "o": 100.0 + i % 7, "h": 112.0 + i % 9, "l": 88.0 - i % 5, "c": 100.0 + (i * 13) % 17, "v": 1} for i in range(n)]
    before, today = rows(base - 86400, 75), rows(base, 75)
    for key in ds.NAMES:
        plain, _ = ds.signals(key, today, before, 1.0, 20, 1.0, False)
        got = ds.explain(key, today, before, 1.0, 20, 1.0, False)
        assert len([s for s in got["steps"] if s["text"].endswith(": signal")]) == len(plain), key
        assert all(s["n"] in ("1", "2", "3", "4", "x") for s in got["steps"])


def test_the_form_lists_the_same_conditions():
    js = (Path(__file__).resolve().parents[2] / "frontend" / "js" / "backtest-utils.js").read_text(encoding="utf-8")
    block = js[js.index("export const DOC_CONDITIONS"):js.index("const DOC_DEFAULT_OFF")]
    for kind, ids in ds.CONDITIONS.items():
        part = block[block.index(f"  {kind}: "):]
        part = part[:part.find("\n  }") if False else len(part)]
        for i in ids:
            assert (f"['{i}'," in part) or (i == "close" and "STOP_CLOSE" in part) or (i == "run" and "RUN" in part), (kind, i)


def test_the_sheet_updates_of_dec_12():
    assert ds.conditions("doc_band_pe") >= {"band", "vwap", "colour", "targets"} and "band_exit" not in ds.conditions("doc_band_ce") and "band_exit" in ds.conditions("doc_band_ce", "band_exit")
    assert "skip_touch" not in ds.conditions("doc_band_ce") and "open" not in ds.conditions("doc_e9v_ce") and "open" in ds.conditions("doc_e9v_ce", "open")
    # strategy 7 / 8: past the first candle's high / low by its colour
    red = {"t": 0, "o": 120.0, "h": 121.0, "l": 99.0, "c": 100.0}
    assert ds.first_level([red], 1) == 99.0 and ds.first_level([red], -1) == 121.0


def test_brej_needs_the_next_candle_to_confirm():
    flat = [(0, 10, -10, 0), (0, -10, 10, 0)] * 3
    today = day(flat + [(0, 40, 0, 35), (35, 36, 1, 2), (2, 3, -6, -5)])
    sigs, _ = ds.signals("doc_brej_pe", today, [], 1.0, 3, 1.0, False, flip="room,first")
    assert [s["i"] for s in sigs] == [8]
    plain, _ = ds.signals("doc_brej_pe", today, [], 1.0, 3, 1.0, False, flip="room,confirm,first")
    assert [s["i"] for s in plain] == [7]


def test_a_fixed_points_stop_for_the_sheet_strategies():
    bars = [bar(d, i, 1000, 1001, 999, 1000) for d in (3, 4) for i in range(75)] + day(SWING + [(98, 99, 60, 60), (60, 64, 45, 63), (63, 66, 60, 65), (65, 66, 61, 62)])
    got = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cb.Settings(strategy="doc_fibpb_ce", stop_mode="points", stop_pts=12, first_entry="09:30"))
    (t,) = got["trades"]
    assert t["stop"] == t["entry"] - 12


def test_yesterdays_targets_and_the_band_stop():
    rows = [(5, 10, low, 5) for low in (0, 0, -20, 0, 0, 0, -10, 0, 0)] + [(5, 60, 1, 50)]
    prev = day(rows, 1, 4)
    assert ds.yesterday_targets(prev, 1) == (990, 1060)           # the last swing low above the one before it (-10 after -20), then the high
    # strategy 11: past the crossover's high but not above the upper band is not a stop
    today = day([(0, 1, -1, 0), (0, 12, 0, 11), (11, 12, 10, 11)])
    sig = {"i": 0, "stop": 1010, "t1": None, "target": None}
    assert ds.walk("doc_brej_pe", sig, today, [(1000, 1100, 900)] * 3, False)["why"] == "end of data"
    assert ds.walk("doc_brej_pe", sig, today, [(1000, 1005, 900)] * 3, False)["why"] == "SL (close)"


def test_strategy_7_needs_the_candle_after_the_check_candle_and_leaves_below_the_ema():
    band = [(1000, 1100, 900)] * 4
    today = day([(10, 12, 8, 11), (11, 13, 9, 12), (6, 7, -3, -2), (0, 1, -1, 0)])
    sig = {"i": 0, "stop": 900, "t1": None, "target": None, "ema": [1000, 1005, 1008, 1008]}
    assert ds.walk("doc_e9v_ce", sig, today, band, False)["why"] == "EMA exit"
    assert {"confirm", "ema_exit"} <= ds.conditions("doc_e9v_ce") and not {"open", "sr", "reject_exit"} & ds.conditions("doc_e9v_ce")


def test_fixed_points_stop_and_target():
    bars = [bar(d, i, 1000, 1001, 999, 1000) for d in (3, 4) for i in range(75)] + day(SWING + [(98, 99, 60, 60), (60, 64, 45, 63), (63, 70, 62, 68), (68, 90, 40, 70), (70, 72, 68, 70)])
    d5 = dt.date(2026, 11, 5)
    run = lambda **kw: cb.simulate(bars, "NIFTY", 1, 0.5, d5, d5, cb.Settings(strategy="doc_fibpb_ce", first_entry="09:30", **kw))["trades"][0]
    t = run(stop_mode="rule", target_mode="points", target_pts=15)
    assert t["why"] == "Target" and t["points"] == 15 and t["target"] == t["entry"] + 15
    # entry 1068, the next candle reaches both 1056 and 1083: the stop counts, at its price, without waiting for a close
    t = run(stop_mode="points", stop_pts=12, target_mode="points", target_pts=15)
    assert t["why"] == "SL" and t["points"] == -12 and not t["close_stop"]


def test_strategy_7_enters_when_the_ema_is_above_vwap_from_the_open():
    before = [bar(4, i, 1100, 1101, 1099, 1100) for i in range(30)]
    today = day([(0, 5, -5, 4), (4, 8, 3, 7), (7, 12, 6, 11), (11, 15, 10, 14)])
    (s,), _ = ds.signals("doc_e9v_ce", today, before, 1.0, 3, 2.0, False)
    assert s["i"] == 2 and s["stop"] == 1006
    assert ds.signals("doc_e9v_ce", today, before, 1.0, 3, 2.0, False, flip="already")[0] == []


def test_strategy_9_starts_with_a_close_across_vwap_not_the_band():
    today = day([(-3, -1, -5, -2)] * ds.BAND_FROM + [(-2, 12, -3, 10), (10, 11, 6, 7), (101, 112, 100, 110)])
    band = [(1000, 1100, 900)] * len(today)
    (s,) = ds._band(today, 1, band, lambda *a: None, ds.conditions("doc_band_ce"), [])
    assert s["i"] == len(today) - 1 and s["stop"] == 1006


def test_the_next_fib_trade_is_drawn_from_the_recent_swing():
    # trade 1 off the rise 0 to 100; its pullback low 45 then starts the next swing, to 150 (0.618 = 109.9, not 92.7 from the day's low)
    rows = SWING + [(98, 99, 60, 60), (60, 64, 45, 63), (63, 70, 62, 68), (68, 150, 66, 148), (148, 149, 95, 96), (96, 116, 94, 114), (115, 125, 114, 122)]
    for d in (1, -1):
        one, two = ds.signals("doc_fibpb_ce" if d > 0 else "doc_fibpb_pe", day(rows, d), [], 1.0, 3, 2.0, False)[0]
        assert one["i"] == 6 and two["i"] == 10
        assert two["leg"]["start"] == 1000 + d * 45 and two["t1"] == 1000 + d * 150 and two["stop"] == 1000 + d * 94


def swings(rows, d=1, least=10):
    return [x[:2] for x in ds._swing(day(rows, d), d, [least] * len(rows))]


def test_swing_moves_to_the_recent_low_only_after_a_real_pullback():
    # up 0-100; a pause to 80 (above the 0.618 level 61.8), a new high 120; a pullback to 40 (below 74), a new high 130: that low starts the swing
    rows = [(0, 100, 0, 99), (99, 100, 80, 85), (85, 120, 84, 118), (118, 119, 40, 45), (45, 130, 44, 128), (128, 129, -5, 0)]
    for d in (1, -1):
        got = swings(rows, d)
        assert got[2] == (1000, 1000 + d * 120)
        assert got[3] == (1000, 1000 + d * 120)
        assert got[4] == (1000 + d * 40, 1000 + d * 130)
        assert got[5] == (None, None)                              # below the day's start: a new swing begins there
    assert swings([(0, 8, 0, 7)])[0] == (None, None)               # smaller than the least size


def test_the_gap_up_pivot_fade_enters_on_the_break_and_needs_the_gap():
    def c(m, o, h, l, cl, d=2):
        t = int(dt.datetime(2026, 12, d, 9, 15, tzinfo=ds._IST).timestamp()) + m * 60
        return {"t": t, "o": o, "h": h, "l": l, "c": cl, "v": 1}
    prev = [c(0, 1000, 1100, 900, 1000, d=1)]                       # pivot 1000, S1 900
    today = [c(0, 1030, 1032, 1010, 1012), c(5, 1012, 1014, 990, 992), c(10, 992, 993, 980, 982), c(15, 982, 983, 895, 900)]
    (s,), band = ds.signals("doc_pivot_pe", today, prev, 1.0, 3, 2.0, False)
    assert (s["i"], s["entry"], s["stop"], s["target"]) == (1, 990, 1014, 900)
    w = ds.walk("doc_pivot_pe", s, today, band, False)
    assert (w["entry"], w["exit"], w["why"], w["points"]) == (990, 900, "Target", 90)
    flat = [{**today[0], "o": 999}] + today[1:]                     # not above the pivot
    assert ds.signals("doc_pivot_pe", flat, prev, 1.0, 3, 2.0, False)[0] == []
