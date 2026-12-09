"""VWAP + support / resistance alerts (vwap_sr.py): the two rules, their mirrors, the messages and the sending."""
import asyncio
import datetime as dt

import autotrader
import notify
import vwap_sr as v

YESTERDAY, TODAY = dt.date(2026, 12, 7), dt.date(2026, 12, 8)


def day(date, rows):
    """rows of (open, high, low, close) -> 5-minute candles from 09:15 IST."""
    start = dt.datetime(date.year, date.month, date.day, 9, 15, tzinfo=autotrader.IST).timestamp()
    return [{"t": int(start) + 300 * i, "o": o, "h": h, "l": l, "c": c, "v": 0} for i, (o, h, l, c) in enumerate(rows)]


PREV = day(YESTERDAY, [(24900, 24910, 24890, 24900)] * 20)

# above VWAP from the open, three candles stop at 25,050, break, come back to it and turn up
RETEST = [(25000, 25012, 24995, 25010), (25010, 25022, 25008, 25020), (25020, 25032, 25018, 25030),
          (25030, 25050, 25028, 25040), (25040, 25049, 25030, 25036), (25036, 25050, 25032, 25042),
          (25042, 25068, 25040, 25065),                      # closes above 25,050
          (25058, 25075, 25052, 25070)]                      # back to the level, closes up

# a rally with one higher low (25,050), HH1 25,200, pullback to 25,150, a sweep to 25,212 that fails, then 25,150 breaks
SWEEP = [(25000, 25030, 24995, 25025), (25025, 25065, 25020, 25060), (25060, 25105, 25058, 25100),
         (25100, 25102, 25050, 25098), (25128, 25165, 25120, 25160), (25160, 25190, 25150, 25185),
         (25185, 25200, 25175, 25190),                       # HH1
         (25190, 25192, 25170, 25175), (25175, 25178, 25155, 25160), (25160, 25165, 25150, 25158), (25158, 25180, 25156, 25178),
         (25178, 25212, 25176, 25188),                       # sweeps HH1, closes back under it
         (25188, 25190, 25160, 25165), (25165, 25168, 25130, 25135)]      # closes under the pullback low


def flip(rows, about=25000):
    return [(2 * about - o, 2 * about - l, 2 * about - h, 2 * about - c) for o, h, l, c in rows]


def run(rows, rule, prev=PREV):
    return v.signals(prev + day(TODAY, rows), "NIFTY", str(rule))


def test_a_price_several_candles_stopped_at_is_a_level():
    assert 25050 in v.levels(day(TODAY, RETEST[:6]), PREV, 1.0)


def test_rule_1_buys_ce_on_the_retest_of_the_broken_resistance():
    (s,) = run(RETEST, 1)
    assert (s["dir"], s["level"], s["entry"]) == (1, 25050, 25070)
    assert s["t"] == day(TODAY, RETEST)[7]["t"]
    assert s["stop"] == s["vwap"] - v.VWAP_STOP and s["stop"] < s["entry"]
    assert run(RETEST[:7], 1) == []                          # the breakout alone is not an entry


def test_rule_1_waits_for_a_close_above_a_retest_candle_that_did_not_turn_up():
    weak = RETEST[:7] + [(25062, 25064, 25048, 25052)]
    assert run(weak, 1) == []
    (s,) = run(weak + [(25052, 25080, 25050, 25076)], 1)
    assert s["entry"] == 25076


def test_rule_1_mirrored_buys_pe_below_vwap():
    prev = day(YESTERDAY, flip([(24900, 24910, 24890, 24900)] * 20))
    (s,) = run(flip(RETEST), 1, prev)
    assert (s["dir"], s["level"], s["entry"]) == (-1, 24950, 24930)
    assert s["stop"] == s["vwap"] + v.VWAP_STOP > s["entry"]


def test_rule_2_buys_pe_after_the_sweep_of_the_days_high():
    (s,) = run(SWEEP, 2)
    assert (s["dir"], s["entry"], s["level"], s["stop"]) == (-1, 25135, 25200, 25200)
    assert (s["pullback"], s["sweep"], s["target"], s["at_level"]) == (25150, 25212, 25135 - v.TARGET, False)
    assert run(SWEEP[:-1], 2) == []                          # nothing until the pullback low breaks


def test_rule_2_mirrored_buys_ce_from_the_days_low():
    (s,) = run(flip(SWEEP), 2)
    assert (s["dir"], s["entry"], s["stop"], s["target"]) == (1, 24865, 24800, 24890)      # the previous day's low comes first


def test_a_real_breakout_is_not_a_sweep():
    run_on = SWEEP[:11] + [(25178, 25215, 25176, 25210)] + [(25210, 25220, 25205, 25214)] * v.SWEEP + SWEEP[12:]
    assert run(run_on, 2) == []


def test_each_rule_has_its_own_heading():
    one, two = v.message("NIFTY 50", run(RETEST, 1)[0]), v.message("RELIANCE", run(SWEEP, 2)[0])
    assert one.startswith("RULE 1: VWAP OPENING + RETEST BREAKOUT\nBUY CE · NIFTY 50")
    assert two.startswith("RULE 2: LIQUIDITY SWEEP REVERSAL\nBUY PE · RELIANCE")
    assert "Stop 25,200.00 (HH1 resistance)" in two and "Target 25,035.00 (fixed target)" in two and "(5-minute close)" in two and "Nothing was ordered" in two


def test_scan_sends_a_fresh_signal_once_and_skips_old_ones(monkeypatch):
    sent = []

    async def send(pool, kind, text, key=None):
        if key in [k for _, _, k in sent]:
            return False
        sent.append((kind, text, key))
        return True

    async def candles(symbol):
        if symbol == "BROKEN":
            raise RuntimeError("no data")
        return PREV + day(TODAY, RETEST)

    monkeypatch.setattr(notify, "notify", send)
    monkeypatch.setitem(v.hooks, "candles", candles)
    closed = dt.datetime.fromtimestamp(day(TODAY, RETEST)[-1]["t"] + 308, autotrader.IST)
    assert len(asyncio.run(v.scan(None, ["BROKEN", "NIFTY 50"], closed))) == 1
    assert asyncio.run(v.scan(None, ["NIFTY 50"], closed)) == []
    sent.clear()
    assert asyncio.run(v.scan(None, ["NIFTY 50"], closed + dt.timedelta(minutes=30))) == []
    assert sent == []


def test_the_alert_switches_can_be_turned_off():
    import main
    body = main.NotifySettings(enabled=True, vwap_sr=False, trend=False, premarket=False)
    cfg = notify.clean_settings(body.model_dump())
    assert (cfg["vwap_sr"], cfg["trend"], cfg["premarket"]) == (False, False, False)


# ───── the Backtest page runs the same rules ─────
def backtest(rows, **settings):
    import cpr_backtest as cb
    two_days = day(dt.date(2026, 12, 4), [(24900, 24910, 24890, 24900)] * 20) + PREV
    cfg = cb.Settings(strategy="vwap_sr", stop_mode="rule", target_mode="rule", max_trades=10, last_signal="15:00", room_min=10, **settings)
    return cb.simulate(two_days + day(TODAY, rows), "NIFTY", 65, 0.5, TODAY, TODAY, cfg)["trades"]


def test_backtest_enters_at_the_next_open_with_the_rules_stop_and_target():
    rows = SWEEP + [(25134, 25136, 25100, 25105), (25105, 25106, 25030, 25045)]
    t = [x for x in backtest(rows) if x["rule"] == 2][0]
    assert (t["dir"], t["entry"], t["stop"], t["target"]) == (-1, 25134, 25200, 25035)
    assert (t["why"], t["exit"], t["points"]) == ("Target", 25035, 99)


def test_backtest_can_run_one_rule_and_swap_the_stop():
    rows = RETEST + [(25071, 25075, 25000, 25005)]
    assert [t["rule"] for t in backtest(rows)] == [1]
    assert backtest(rows, sr_rules="2") == []
    import cpr_backtest as cb
    cfg = cb.Settings(strategy="vwap_sr", stop_mode="points", stop_pts=15, target_mode="none", max_trades=10)
    two_days = day(dt.date(2026, 12, 4), [(24900, 24910, 24890, 24900)] * 20) + PREV
    (t,) = cb.simulate(two_days + day(TODAY, rows), "NIFTY", 65, 0.5, TODAY, TODAY, cfg)["trades"]
    assert (t["stop"], t["target"]) == (25071 - 15, None)


def test_the_rules_own_stop_is_refused_for_other_strategies():
    import main
    from fastapi.testclient import TestClient
    body = {"symbols": ["NIFTY 50"], "start": "2026-12-01", "end": "2026-12-08", "strategy": "cpr", "stop_mode": "rule"}
    r = TestClient(main.app).post("/api/cpr/backtest", json=body)
    assert r.status_code == 422 and "support / resistance" in r.json()["detail"]


def test_only_the_first_ce_and_the_first_pe_of_a_day(monkeypatch):
    def fake(found):                                          # candle index -> as the rule would report it (upside down for the other side)
        return lambda today, vw, level_at, k, opened: [{"rule": found[0], "i": i, "t": today[i]["t"], "entry": today[i]["c"], "level": 1, "vwap": 1,
                                                "stop": 1, "target": None} for i in found[1]]

    monkeypatch.setattr(v, "_rule1_up", fake((1, [4, 9])))     # CE (and its mirror, PE) at candles 4 and 9
    monkeypatch.setattr(v, "_rule2_down", fake((2, [6])))      # PE (mirror: CE) at candle 6
    candles = PREV + day(TODAY, RETEST + RETEST)
    t = [c["t"] for c in day(TODAY, RETEST + RETEST)]
    got = v.signals(candles, "NIFTY")
    assert [(s["dir"], s["rule"], s["t"]) for s in got] == [(1, 1, t[4]), (-1, 1, t[4])]
    assert [(s["dir"], s["t"]) for s in v.signals(candles, "NIFTY", "2")] == [(-1, t[6]), (1, t[6])]


def test_a_15_minute_level_before_100_points_is_the_target():
    prev = day(YESTERDAY, [(24900, 24910, 24890, 24900)] * 19 + [(25090, 25095, 25080, 25090)])
    (s,) = run(SWEEP, 2, prev)
    assert (s["target"], s["at_level"]) == (25095, True)
    assert "Target 25,095.00 (15-minute support)" in v.message("NIFTY 50", s)


def test_target_is_whichever_comes_first_and_passes_over_a_level_too_close():
    assert v.target_for(25000, 1, [25010, 25060, 25090, 25300], 1.0) == (25060, True)
    assert v.target_for(25000, 1, [25010, 25130], 1.0) == (25100, False)
    assert v.target_for(25000, -1, [24990, 24950, 24920], 1.0) == (24950, True)


def test_on_1_minute_candles_the_opening_is_judged_at_0930():
    start = int(day(TODAY, RETEST[:1])[0]["t"])
    rise = [(25000 + i, 25002 + i, 24999 + i, 25001 + i) for i in range(15)]
    later = [(25016, 25050, 25015, 25040), (25040, 25049, 25030, 25036), (25036, 25050, 25032, 25042), (25042, 25068, 25040, 25065), (25058, 25075, 25052, 25070)]

    def minute(rows):
        return [{"t": start + 60 * i, "o": o, "h": h, "l": l, "c": c, "v": 0} for i, (o, h, l, c) in enumerate(rows)]

    (s,) = v.signals(PREV + minute(rise + later), "NIFTY", "1")
    assert (s["dir"], s["level"], s["bar"], s["entry"]) == (1, 25050, 60, 25070)
    weak = rise[:14] + [(25014, 25015, 24950, 24955)]
    assert [x for x in v.signals(PREV + minute(weak + later), "NIFTY", "1") if x["dir"] == 1] == []


def test_cpr_ahead_of_the_entry_or_around_it():
    cpr = {"bottom": 25000, "top": 25020}
    assert [v.cpr_ahead(p, 1, cpr, 30) for p in (24960, 24970, 25010, 25021)] == [False, True, True, False]      # CE: the CPR above
    assert [v.cpr_ahead(p, -1, cpr, 30) for p in (25060, 25050, 25010, 24999)] == [False, True, True, False]     # PE: the CPR below


def test_the_cpr_strategy_skips_a_signal_with_the_cpr_ahead():
    clear = PREV + day(TODAY, RETEST)                                     # the CPR (24,900) is far below this CE
    assert [s["dir"] for s in v.signals(clear, "NIFTY", "1", v.CPR_NEAR)] == [1]
    ahead = day(YESTERDAY, [(24900, 25400, 24890, 24900)] + [(24900, 24910, 24890, 24900)] * 19) + day(TODAY, RETEST)      # CPR 24,977 to 25,145: the entry at 25,070 is inside it
    assert [s["dir"] for s in v.signals(ahead, "NIFTY", "1")] == [1]
    assert v.signals(ahead, "NIFTY", "1", v.CPR_NEAR) == []


def test_the_cpr_strategy_runs_in_the_backtest():
    import cpr_backtest as cb
    cfg = cb.Settings(strategy="vwap_sr_cpr", stop_mode="rule", target_mode="rule", max_trades=2, last_signal="15:00")
    two_days = day(dt.date(2026, 12, 4), [(24900, 24910, 24890, 24900)] * 20) + PREV
    rows = RETEST + [(25071, 25075, 25000, 25005)]
    assert [t["rule"] for t in cb.simulate(two_days + day(TODAY, rows), "NIFTY", 65, 0.5, TODAY, TODAY, cfg)["trades"]] == [1]
    assert cb.BacktestReq(symbols=["NIFTY 50"], start=TODAY, end=TODAY, strategy="vwap_sr_cpr", tf=1).strategy == "vwap_sr_cpr"


def test_rejected_ahead_means_20_to_30_points_the_trades_way():
    assert [v.rejected_ahead(25000, 1, [p], 30) for p in (25019, 25020, 25030, 25031, 24975)] == [False, True, True, False, False]
    assert [v.rejected_ahead(25000, -1, [p], 30) for p in (24981, 24980, 24970, 24969, 25025)] == [False, True, True, False, False]


def test_an_entry_under_an_earlier_rejection_is_skipped_only_when_asked():
    def prev(high):
        return day(YESTERDAY, [(24900, high, 24890, 24900)] + [(24900, 24910, 24890, 24900)] * 19)

    near = prev(25095) + day(TODAY, RETEST)                               # yesterday's high 25 points above the CE entry at 25,070
    assert [s["target"] for s in v.signals(near, "NIFTY", "1")] == [25095]
    assert v.signals(near, "NIFTY", "1", reject_near=30) == []
    assert [s["dir"] for s in v.signals(prev(25200) + day(TODAY, RETEST), "NIFTY", "1", reject_near=30)] == [1]


def test_the_backtest_passes_the_rejection_setting_on():
    import cpr_backtest as cb
    assert cb.Settings().sr_skip == 0
    req = cb.BacktestReq(symbols=["NIFTY 50"], start=TODAY, end=TODAY, strategy="vwap_sr", tf=1, sr_skip=30)
    assert req.settings().sr_skip == 30


def test_target_for_with_custom_room_and_fixed_points():
    import vwap_sr
    # level 35 ahead: found with room 20, passed over with room 40 (then the fixed points), and beyond a shorter fixed distance
    assert vwap_sr.target_for(1000, 1, [1035], 1.0, 20, 100) == (1035, True)
    assert vwap_sr.target_for(1000, 1, [1035], 1.0, 40, 100) == (1100, False)
    assert vwap_sr.target_for(1000, 1, [1035], 1.0, 20, 30) == (1030, False)
    assert vwap_sr.target_for(1000, -1, [960, 985], 1.0, 20, 100) == (960, True)      # 985 is only 15 away: passed over


def test_turning_levels_are_the_previous_day_ends_and_closed_15_minute_swings():
    import vwap_sr
    prev = [{"t": 1, "o": 1, "h": 25100, "l": 24900, "c": 1, "v": 0}]
    turned = vwap_sr.turning([], prev, 60)
    assert sorted(turned(10**10)) == [24900, 25100]
    assert vwap_sr.turning([], [], 60)(10**10) == []


def test_turn_target_in_the_backtest_uses_the_level_or_the_fixed_points():
    import cpr_backtest as cb
    prev = [{"t": 1, "o": 1, "h": 25100, "l": 24900, "c": 1, "v": 0}]
    cfg = cb.Settings(target_mode="turn", target_min=20, target_pts=150)
    assert cb.turn_target(25000, 1, 1.0, 10**9, [], prev, cfg) == 25100            # yesterday's high, 100 ahead
    assert cb.turn_target(25090, 1, 1.0, 10**9, [], prev, cfg) == 25240            # too close (10 < 20): the fixed 150
    assert cb.turn_target(25000, -1, 1.0, 10**9, [], prev, cfg) == 24900


def test_the_stock_strategy_widens_a_tight_stop_and_aims_at_a_level_or_twice_the_stop():
    (plain,) = run(SWEEP, 2)
    (s,) = v.signals(PREV + day(TODAY, SWEEP), "NIFTY", "2", floor_pct=v.STOCK_FLOOR, target_r=v.STOCK_R)
    d, e = s["dir"], s["entry"]
    risk = d * (e - s["stop"])
    assert risk >= e * v.STOCK_FLOOR / 100 - 1e-6 and risk >= d * (plain["entry"] - plain["stop"]) - 1e-6        # never tighter than the rule's own stop
    reach = d * (s["target"] - e)
    assert reach <= v.STOCK_R * risk + 1e-6 and (s["at_level"] and reach >= risk - 1e-6 or abs(reach - v.STOCK_R * risk) < 1e-6)


def test_the_stock_strategy_runs_in_the_backtest_with_rule_1_only():
    import cpr_backtest as cb
    two_days = day(dt.date(2026, 12, 4), [(24900, 24910, 24890, 24900)] * 20) + PREV
    cfg = cb.Settings(strategy="vwap_sr_stock", stop_mode="rule", target_mode="rule", max_trades=10, last_signal="15:00", room_min=10)
    trades = cb.simulate(two_days + day(TODAY, SWEEP), "NIFTY", 65, 0.5, TODAY, TODAY, cfg)["trades"]
    assert trades == []                                                           # the sweep is Rule 2: this strategy takes Rule 1 only
