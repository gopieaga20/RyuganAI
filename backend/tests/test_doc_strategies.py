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
    assert len(ds.NAMES) == 12 and set(ds.DIRS) == set(ds.NAMES)
    assert sum(d > 0 for d in ds.DIRS.values()) == 6
    for key in ds.NAMES:
        assert cb.BacktestReq(symbols=["NIFTY"], start=dt.date(2026, 1, 1), end=dt.date(2026, 2, 1), strategy=key, stop_mode="rule", target_mode="rule").settings().strategy == key


# yesterday: opens 1050, high 1100, low 1000, closes 1040
PREV = [(50, 100, 50, 90), (90, 90, 0, 40)]
# gap below 0, close back above, retest holds, cross of the close (40), one more close above it
GAP = [(-30, -20, -40, -25), (-25, 10, -28, 8), (8, 15, 2, 12), (12, 20, 1, 18), (18, 45, 17, 44), (44, 55, 43, 52), (52, 60, 51, 58)]


def gap(d, rows=GAP):
    prev = day(PREV, d, 4)
    return ds.signals("doc_gap_ce" if d > 0 else "doc_gap_pe", day(rows, d), prev, 1.0, 80, 2.0, False)


def test_gap_reversal_both_ways():
    for d in (1, -1):
        (s,), _ = gap(d)
        assert s["i"] == 5 and s["stop"] == 1000 + d * 1 and s["t1"] == 1000 + d * 50 and s["target"] == 1000 + d * 100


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
    w = ds.walk("doc_gap_ce", s, today, [(0, 0, 0)] * len(today), False)
    entry = 1052
    assert w["why"] == "Target" and w["points"] == 0.5 * (1065 - entry) + 0.5 * (1100 - entry)


SWING = [(5, 10, 0, 8), (8, 40, 8, 38), (38, 70, 37, 69), (69, 100, 68, 98)]        # 0.618 retracement 38.2, 0.786 21.4


def test_fib_pullback_waits_for_the_rejection_at_618():
    rows = SWING + [(98, 99, 60, 62), (50, 52, 35, 51), (51, 60, 50, 59)]
    (s,), _ = ds.signals("doc_fibpb_ce", day(rows), [], 1.0, 80, 2.0, False)
    assert s["i"] == 5 and s["stop"] == 1035 and s["t1"] == 1100 and abs(s["target"] - 1161.8) < 0.01
    (p,), _ = ds.signals("doc_fibpb_pe", day(rows, -1), [], 1.0, 80, 2.0, False)
    assert p["stop"] == 965 and p["t1"] == 900 and abs(p["target"] - 838.2) < 0.01


def test_a_close_beyond_786_cancels_the_pullback():
    rows = SWING + [(98, 99, 15, 18), (38, 52, 25, 51)]
    assert ds.signals("doc_fibpb_ce", day(rows), [], 1.0, 80, 2.0, False)[0] == []


def test_failed_bounce_trades_the_other_way_with_targets_on_the_right_side():
    rows = SWING + [(98, 99, 37, 37), (37, 42, 30, 33), (33, 34, 15, 18), (18, 19, 10, 12)]
    (s,), _ = ds.signals("doc_failfib_pe", day(rows), [], 1.0, 80, 2.0, False)
    assert s["i"] == 6 and s["t1"] == 1000 and abs(s["target"] - (1100 - 161.8)) < 0.01 and s["stop"] == 1042
    (c,), _ = ds.signals("doc_failfib_ce", day(rows, -1), [], 1.0, 80, 2.0, False)
    assert c["t1"] == 1000 and abs(c["target"] - (900 + 161.8)) < 0.01 and c["stop"] == 958


def test_rejection_candle():
    assert ds.pin({"o": 10, "h": 11, "l": 0, "c": 11}) and ds.pin({"o": 1, "h": 10, "l": 0, "c": 0})
    assert not ds.pin({"o": 0, "h": 10, "l": 0, "c": 10})


def test_band_rejection_is_skipped_when_the_other_band_is_too_near():
    today = day([(0, 1, -1, 0)] * 6 + [(0, 30, 0, 30), (30, 200, 1, 2)])
    assert ds.signals("doc_brej_pe", today, [], 1.0, 80, 1.0, False)[0] == []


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
            assert (f"['{i}'," in part) or (i == "close" and "STOP_CLOSE" in part), (kind, i)


def test_the_sheet_updates_of_dec_12():
    assert ds.conditions("doc_band_ce") >= {"band", "vwap"} and "band" not in ds.conditions("doc_band_pe") and "band" in ds.conditions("doc_band_pe", "band")
    assert "skip_touch" not in ds.conditions("doc_band_ce") and "open" not in ds.conditions("doc_e9v_ce", "open")
    # strategy 7: a first candle whose body tops out above the retest breakout makes it wait
    first = {"t": 0, "o": 120.0, "h": 121.0, "l": 99.0, "c": 100.0}
    assert ds.first_body([first], 1) == 120.0 and ds.first_body([first], -1) == 100.0


def test_brej_needs_the_next_candle_to_confirm():
    flat = [(0, 10, -10, 0), (0, -10, 10, 0)] * 3
    today = day(flat + [(0, 40, 0, 35), (35, 36, 1, 2), (2, 3, -6, -5)])
    sigs, _ = ds.signals("doc_brej_pe", today, [], 1.0, 80, 1.0, False, flip="room")
    assert [s["i"] for s in sigs] == [8]
    plain, _ = ds.signals("doc_brej_pe", today, [], 1.0, 80, 1.0, False, flip="room,confirm")
    assert [s["i"] for s in plain] == [7]


def test_a_fixed_points_stop_for_the_sheet_strategies():
    bars = [bar(d, i, 1000, 1001, 999, 1000) for d in (3, 4) for i in range(75)] + day(SWING + [(98, 99, 60, 62), (50, 52, 35, 51), (51, 60, 50, 59), (59, 60, 55, 56)])
    got = cb.simulate(bars, "NIFTY", 1, 0.5, dt.date(2026, 11, 5), dt.date(2026, 11, 5), cb.Settings(strategy="doc_fibpb_ce", stop_mode="points", stop_pts=12, first_entry="09:30"))
    (t,) = got["trades"]
    assert t["stop"] == t["entry"] - 12
