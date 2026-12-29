"""S8, the Chandelier Exit: bands, flips, stops, parts, filters and no look-ahead."""
import asyncio
import datetime as dt
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chandelier as ce
import cpr_backtest as cb
import doc_strategies as ds
import strategy_live as sl

BASE = dict(strategy="r_ce", stop_mode="rule", target_mode="rule", max_trades=10, last_signal="15:00")


def cfg(**kw):
    return cb.Settings(**{**BASE, "ce_atr": 3, "ce_mult": 1.0, **kw})


def market(days=8, seed=1, step=5):
    rnd, out, p = random.Random(seed), [], 25000.0
    for d in range(days):
        start = int(dt.datetime(2026, 12, 1 + d, 9, 15, tzinfo=ds._IST).timestamp())
        for i in range(375 // step):
            o = p
            p += rnd.gauss(0, 12) + 6 * math.sin(i / 9)
            out.append({"t": start + i * step * 60, "o": o, "h": max(o, p) + rnd.random() * 8, "l": min(o, p) - rnd.random() * 8, "c": p, "v": 1})
    return out


def bar(m, o, h, l, c):
    return {"t": int(dt.datetime(2026, 12, 2, 10, 0, tzinfo=ds._IST).timestamp()) + m * 300, "o": o, "h": h, "l": l, "c": c, "v": 1}


def st(n, d=1, **kw):
    return [{"long": None, "short": None, "dir": d, "turn": False, "ok": True, "atr": 10, **kw} for _ in range(n)]


def test_bands_and_flip():
    cs = [bar(i, 100, 101, 99, 100) for i in range(5)] + [bar(5, 100, 111, 100, 110), bar(6, 110, 110, 89, 90)]
    s = ce.states(cs, cfg())
    assert (s[4]["long"], s[4]["short"], s[4]["dir"]) == (98, 102, 0)          # close 100, ATR 2
    assert s[5]["dir"] == 1 and not s[5]["turn"]                               # the first trend is not a turn
    assert s[6]["dir"] == -1 and s[6]["turn"]
    high = ce.states(cs, cfg(ce_close=False))
    assert high[4]["long"] == 99                                               # from the high, 101


def test_wilder_average_starts_from_the_simple_one():
    assert ce.rma([1, 2, 3, 6], 3) == [None, None, 2, 2 + 4 / 3]


def test_nothing_changes_when_later_candles_arrive():
    cs = market()
    for kw in ({}, {"ce_adx": True}, {"ce_filter": "kalman"}, {"ce_filter": "llama"}, {"ce_htf": True, "ce_htf_tf": 60, "ce_htf_len": 5}, {"ce_wm": True, "ce_wide": 4, "ce_conf": True}, {"ce_near": True}):
        full = ce.states(cs, cfg(**kw))
        for cut in (100, 333, 500):
            assert ce.states(cs[:cut], cfg(**kw)) == full[:cut], kw


def test_the_higher_timeframe_uses_finished_candles_only():
    cs = market(3)
    line = ce.htf_ema(cs, [], 60, 1)                                           # EMA 1 = the last finished hour's close
    assert line[11] is None and line[12] == cs[11]["c"] and line[23] == cs[11]["c"] and line[24] == cs[23]["c"]
    assert ce.htf_ema(cs[75:], cs[:75], 60, 1) == line[75:]


def test_targets_stop_and_flip():
    c = cfg()
    today = [bar(0, 100, 100, 100, 100), bar(1, 100, 104, 99, 103), bar(2, 103, 111, 102, 110), bar(3, 110, 121, 109, 120)]
    w = ce.walk(today, st(4), 1, 1, 90, ce.plan(100, 10, 1, c), False, c)
    assert (w["why"], w["points"], w["stop"], len(w["parts"])) == ("Target", 15, 100, 1)        # half at 110, half at 120
    w = ce.walk(today, st(4), 1, 1, 90, ce.plan(100, 10, 1, cfg(ce_book="thirds")), False, c)
    assert w["why"] == "end of data" and w["points"] == pytest.approx(10 / 3 + 20 / 3 + 20 / 3)
    back = today[:3] + [bar(3, 110, 110, 95, 96)]
    w = ce.walk(back, st(4), 1, 1, 90, ce.plan(100, 10, 1, c), False, c)
    assert (w["why"], w["points"]) == ("Stop at entry", 5)
    w = ce.walk([today[0], bar(1, 100, 112, 89, 100)], st(2), 1, 1, 90, ce.plan(100, 10, 1, c), False, c)
    assert (w["why"], w["points"]) == ("SL", -10)                              # touched both: the stop
    turned = st(4)
    turned[2]["dir"] = -1
    w = ce.walk(today, turned, 1, 1, 90, [], False, c)
    assert (w["why"], w["exit"]) == (ce.FLIP, 110)
    assert ce.walk(today, turned, 1, 1, 90, [], False, cfg(ce_flip=False))["why"] == "end of data"


def test_the_trailing_line_moves_one_way_from_the_next_candle():
    c = cfg(ce_stop="line")
    today = [bar(0, 100, 100, 100, 100), bar(1, 100, 104, 96, 103), bar(2, 103, 104, 100, 103), bar(3, 103, 103, 94, 95)]
    s = st(4)
    for i, v in enumerate((90, 98, 95, 95)):
        s[i]["long"] = v
    w = ce.walk(today, s, 1, 1, 90, [], True, c)                               # 96 on the first candle is not a stop: the line reached 98 at its close
    assert (w["why"], w["exit"], w["stop"]) == ("Trail stop", 98, 98)


def test_the_engine_trades_and_a_filter_does_not_block_the_exit():
    cs = market()
    got = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_book="none"))["trades"]
    assert len(got) > 5 and {t["why"] for t in got} & {ce.FLIP}
    for t in got:
        i = next(k for k, c in enumerate(cs) if c["t"] == t["signal_t"])
        assert t["entry_t"] == cs[i + 1]["t"] and t["entry"] == round(cs[i + 1]["o"], 2)
    strict = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_book="none", ce_adx=True, ce_adx_min=25))["trades"]
    assert 0 < len(strict) < len(got) and any(t["why"] == ce.FLIP for t in strict)
    for kw in ({"ce_stop": "line"}, {"ce_stop": "both"}, {"stop_mode": "points", "target_mode": "points"}, {"ce_book": "thirds"}):
        assert cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(**kw))["trades"], kw


def test_a_flip_on_the_forming_candle_is_not_final():
    cs = market()
    whole = [t for t in cb.simulate(cs, "NIFTY", 1, 0.0, cfg=cfg(ce_book="none"))["trades"] if t["why"] == ce.FLIP and t["day"] == "2026-12-08"][0]
    now = dt.datetime.fromtimestamp(whole["exit_t"] + 60, ds._IST)
    seen = [c for c in cs if c["t"] <= whole["exit_t"]]
    t = next(t for t in sl.todays_trades(seen, 1, cfg(ce_book="none"), now) if t["entry_t"] == whole["entry_t"])
    assert t["open"] and not t["final"]
    t = next(t for t in sl.todays_trades(seen, 1, cfg(ce_book="none"), now + dt.timedelta(minutes=5)) if t["entry_t"] == whole["entry_t"])
    assert t["final"]


def test_settings_are_checked():
    with pytest.raises(ValueError):
        sl.to_settings({"strategy": "r_ce", "stop_mode": "rule", "target_mode": "rule", "ce_tp1": 3})
    assert sl.to_settings({"strategy": "r_ce", "stop_mode": "rule", "target_mode": "rule", "ce_mult": 2.5, "ce_htf_tf": 60}).ce_mult == 2.5
    for k in cb.BacktestReq.model_fields:
        if k.startswith("ce_"):
            assert cb.BacktestReq.model_fields[k].default == getattr(cb.Settings(), k), k


def test_older_candles_are_put_before_a_short_live_window(monkeypatch):
    cs = market(12)
    now = dt.datetime(2026, 12, 12, 15, 30, tzinfo=ds._IST)
    monkeypatch.setattr(cb.autotrader, "now_ist", lambda *a: now)
    asked = []

    async def history(sym, days, interval="5m"):
        asked.append(days)
        return cs
    monkeypatch.setitem(cb.hooks, "history", history)
    cb._older.clear()
    c = cfg(ce_htf=True, ce_htf_tf=60, ce_htf_len=10)
    live = cs[-200:]                                                           # cut in the middle of a day
    got = asyncio.run(cb.settle(live, "NIFTY 50", c, 5))
    asyncio.run(cb.settle(live, "NIFTY 50", c, 5))
    assert len(asked) == 1 and [x["t"] for x in got] == [x["t"] for x in cs]
    assert got[-1]["he"] == ce.htf_ema(cs, [], 60, 10)[-1]
    assert asyncio.run(cb.settle(live, "NIFTY 50", cb.Settings(strategy="r_orbx"), 5)) is live
    cb._older.clear()


def test_the_alert_says_where_the_parts_are_sold():
    t = {"dir": 1, "entry_t": 1797483600, "entry": 100, "stop": 90, "target": 130, "t1": 110, "book": ce.booking([(110, 1), (120, 1), (130, 1)])}
    assert "a third at 110.00, a third at 120.00, a third at 130.00" in sl.alert_text("S8", "NIFTY 50", t, 5)


def double(up=True):
    """Lows of 90 and 91 with a peak of 100 between them, then a close at 101 on candle 14 (up=False: the mirror, an M)."""
    path = [104, 100, 96, 92, 91, 94, 98, 99, 96, 93, 92, 95, 97, 99, 101, 102]
    cs = [bar(i, a, max(a, b) + 1, min(a, b) - 1, b) for i, (a, b) in enumerate(zip([106] + path, path))]
    return cs if up else [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in cs]


def test_w_and_m_count_on_the_close_beyond_the_middle():
    a = [4.0] * 16
    for up, d in ((True, 1), (False, -1)):
        got = ce.breaks(double(up), a, cfg())
        assert [i for i, x in enumerate(got) if d in x] == [14] and not any(-d in x for x in got)
        assert got[14][d] == 100
        assert not any(ce.breaks(double(up)[:14], a[:14], cfg()))               # 99 is not beyond the peak yet
    assert not any(ce.breaks(double(), a, cfg(ce_wm_tol=0.1)))                  # the lows are 1 apart, 0.4 allowed
    assert not any(ce.breaks(double(), a, cfg(ce_wm_height=3)))
    assert any(ce.breaks(double(), a, cfg(ce_wm_wait=4))) and not any(ce.breaks(double(), a, cfg(ce_wm_wait=3)))      # the second low is 4 candles before


def armed_day(**at):
    today = [bar(i, 100, 101, 99, 100) for i in range(8)]
    s = [{**x, "broke": False, "lately": False} for x in st(8)]
    s[1]["turn"] = True
    for k, v in at.items():
        s[int(k[1:])].update(v)
    return [x["sig"]["t"] for x in ce.day_trades(cfg(ce_wm=True, ce_book="none"), today, s, 1.0)], [c["t"] for c in today]


def test_the_entry_waits_for_the_w():
    got, t = armed_day()
    assert got == []                                                           # no W: no trade
    got, t = armed_day(c4={"broke": True})
    assert got == [t[4]]
    got, t = armed_day(c1={"lately": True}, c4={"broke": True})
    assert got == [t[1]]                                                       # broken just before the turn: at once
    got, t = armed_day(c3={"broke": True, "ok": False}, c5={"broke": True})
    assert got == []                                                           # a filter refused it: the turn is used up


def test_wide_swings_are_skipped():
    cs = market()
    every = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_atr=22, ce_mult=2.0))["trades"]
    kept = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_atr=22, ce_mult=2.0, ce_wide=4))["trades"]
    at = {c["t"]: i for i, c in enumerate(cs)}
    a = ce.atr(cs, 22)
    span = lambda t: (lambda i: (max(c["c"] for c in cs[i - 21: i + 1]) - min(c["c"] for c in cs[i - 21: i + 1])) / a[i])(at[t["signal_t"]])
    assert kept and max(map(span, kept)) <= 4 < max(map(span, every))


def test_half_of_the_body_beyond_the_entry_point():
    assert ce.closed_beyond(bar(0, 98, 103, 97, 102), 100, 1, 50) and not ce.closed_beyond(bar(0, 97, 103, 97, 102), 100, 1, 50)
    assert not ce.closed_beyond(bar(0, 98, 110, 97, 100), 100, 1, 1)            # a wick alone is not a close
    assert ce.closed_beyond(bar(0, 104, 104, 101, 102), 100, 1, 100)            # all of it beyond, whatever its colour
    assert ce.closed_beyond(bar(0, 102, 103, 97, 98), 100, -1, 50) and not ce.closed_beyond(bar(0, 103, 103, 97, 98), 100, -1, 50)


def confirm_day(candles, **kw):
    s = st(len(candles))
    s[1].update(turn=True, level=100)
    return [(x["sig"]["t"] - candles[0]["t"]) // 300 for x in ce.day_trades(cfg(ce_conf=True, ce_book="none", **kw), candles, s, 1.0)]


def test_the_entry_candle_after_the_signal():
    weak, good, end = (95, 102, 94, 101), (100, 104, 99, 103), (103, 104, 102, 103)
    day = lambda *x: [bar(i, *v) for i, v in enumerate(((95, 96, 94, 95),) + x)]
    assert confirm_day(day(good, end, end)) == [1]                              # the signal candle itself
    assert confirm_day(day(weak, good, end, end)) == [2]                        # 1 of 6 beyond: the next one is taken
    assert confirm_day(day(good, end, end, end), ce_conf_at="close") == []      # none closes above 103
    assert confirm_day(day(good, (103, 106, 102, 105), end, end), ce_conf_at="close") == [2]
    assert confirm_day(day(weak, weak, weak, good, end), ce_conf_wait=2) == []


def test_a_turn_drops_the_waiting_entry():
    day = [bar(0, 95, 96, 94, 95), bar(1, 95, 102, 94, 101), bar(2, 101, 101, 94, 99.5), bar(3, 100, 104, 99, 103), bar(4, 103, 104, 102, 103)]
    s = st(5)
    s[1].update(turn=True, level=100)
    for x in s[2:]:
        x["dir"] = -1
    s[2].update(turn=True, level=99)
    assert ce.day_trades(cfg(ce_conf=True, ce_book="none"), day, s, 1.0) == []


def test_the_level_is_the_line_that_was_broken():
    cs = market()
    s = ce.states(cs, cfg())
    turns = [i for i, x in enumerate(s) if x["turn"]]
    assert turns and all(s[i]["level"] == s[i - 1]["short" if s[i]["dir"] > 0 else "long"] for i in turns)
    every = {t["signal_t"] for t in cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg())["trades"]}
    kept = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_conf=True, ce_conf_pct=80))["trades"]
    assert kept and {t["signal_t"] for t in kept} != every


def near_day(candles, d=-1, turn2=None, **kw):
    """Signal on candle 1; the green line at 100 (a CE: the red line at 100), ATR 4, near = under 0.5 ATR = 2 points."""
    s = [{**x, "dir": d, "long": 100 if d < 0 else 80, "short": 120 if d < 0 else 100, "atr": 4.0} for x in st(len(candles))]
    s[1].update(turn=True, level=100)
    for x in s[turn2:] if turn2 else []:
        x["dir"] = -d
    return [(x["sig"]["t"] - candles[0]["t"]) // 300 for x in ce.day_trades(cfg(**{"ce_near": True, "ce_near_atr": 0.5, "ce_book": "none", **kw}), candles, s, 1.0)]


def test_no_entry_near_the_line_until_a_candle_closes_clear_of_it():
    near, back, touch, clear, end = (104, 105, 98, 99), (99, 102, 98, 101), (101, 102, 98, 99.5), (99.5, 100, 96, 97), (97, 98, 96, 97)
    day = lambda *x: [bar(i, *v) for i, v in enumerate(((105, 106, 104, 104),) + x)]
    up = lambda cs: [{**c, "o": 200 - c["o"], "h": 200 - c["l"], "l": 200 - c["h"], "c": 200 - c["c"]} for c in cs]
    for d, view in ((-1, lambda cs: cs), (1, up)):
        assert near_day(view(day((104, 105, 96, 97), end, end)), d) == [1]                      # clear of it: at once
        assert near_day(view(day(near, back, touch, clear, end, end)), d) == [4]
        assert near_day(view(day(near, back, touch, clear, end, end)), d, ce_near_by="close") == [3]
        assert near_day(view(day(near, back, touch, clear, end, end)), d, ce_near_wait=2) == []
        assert near_day(view(day(near, (95, 98, 94, 97), end, end)), d) == []                   # beyond the line, but a green candle (CE: a red one)
        assert near_day(view(day(near, back, clear, end, end)), d, turn2=2) == []


def test_the_line_and_the_half_candle_rules_together():
    day = [bar(i, *v) for i, v in enumerate(((105, 106, 104, 104), (104, 105, 98, 99), (106, 106, 96, 97), (99, 100, 96, 97), (97, 98, 96, 97)))]
    assert near_day(day) == [2] and near_day(day, ce_conf=True) == [3]                          # candle 2: 3 of its 9 points are below the line


def test_the_chart_gets_all_three_levels_of_a_trade():
    cs = market()
    trades = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_book="half"))["trades"]
    assert {t["dir"] for t in trades} == {1, -1}
    for t in trades:
        assert [x["name"] for x in t["plan"]] == ["TP1", "TP2", "TP3"] and [x["book"] for x in t["plan"]] == [True, True, False]
        assert all(abs(x["price"] - (t["entry"] + t["dir"] * k * t["risk"])) < 0.05 for k, x in enumerate(t["plan"], 1))
        assert abs(t["plan"][0]["price"] - t["t1"]) < 0.02 and abs(t["plan"][1]["price"] - t["target"]) < 0.02
    assert not any(x["book"] for t in cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(ce_book="none"))["trades"] for x in t["plan"])
    fixed = cb.simulate(cs, "NIFTY", 65, 0.5, cfg=cfg(target_mode="points", target_pts=40))["trades"]
    assert fixed and all(len(t["plan"]) == 1 and abs(t["plan"][0]["price"] - t["target"]) < 0.02 for t in fixed)


def test_the_chart_shows_s8_on_its_own_candles_and_every_signal():
    s8, other = cfg(max_trades=1), cb.Settings(strategy="vwap", max_trades=2)
    runs = [("mine", s8, 5), ("other", other, 5)]
    got, note = cb.on_chart(runs, 1)
    assert [(n, c.max_trades, tf) for n, c, tf in got] == [("mine", 1000, 1), ("other", 2, 5)] and note == {"shown": 1, "saved": [5]}
    assert cb.on_chart(runs, 5)[1] is None and cb.on_chart(runs, 5)[0][0][1].max_trades == 1000
    assert cb.on_chart(runs, 0) == (runs, None) and cb.on_chart(runs, 240) == (runs, None)      # not said, or no such candles


def test_a_signal_before_half_past_nine_needs_the_earlier_start():
    today = [{**bar(i, 100, 101, 99, 100), "t": int(dt.datetime(2026, 12, 29, 9, 15, tzinfo=ds._IST).timestamp()) + i * 60} for i in range(30)]
    s = st(30)
    s[13]["turn"] = True                                                       # 09:28, entry 09:29
    assert ce.day_trades(cfg(), today, s, 1.0) == [] and len(ce.day_trades(cfg(first_entry="09:15"), today, s, 1.0)) == 1


def test_a_late_last_signal_never_enters_at_or_after_the_square_off():
    t0 = int(dt.datetime(2026, 12, 29, 15, 0, tzinfo=ds._IST).timestamp())
    today = [{**bar(i, 100, 101, 99, 100), "t": t0 + i * 60} for i in range(30)]
    for turn, n in ((6, 1), (13, 1), (14, 0), (20, 0)):                        # 15:06 and 15:13 enter; 15:14 would enter at 15:15
        s = st(30)
        s[turn]["turn"] = True
        got = ce.day_trades(cfg(last_signal="15:15"), today, s, 1.0)
        assert len(got) == n and all(ds._minute({"t": x["exit_t"]}) <= ds.EXIT_MIN for x in got)
