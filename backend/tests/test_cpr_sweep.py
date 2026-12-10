import asyncio
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import autotrader as at
import cpr_sweep as cs

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
D1, D2 = dt.date(2026, 12, 7), dt.date(2026, 12, 8)


@pytest.fixture
def first_rules(monkeypatch):
    """The mechanics tests use small made-up prices, sized for the first rules: stop 5 beyond the sweep, 15..150, no room check."""
    for k, v in (("BUFFER", 5.0), ("MIN_RISK", 15.0), ("MAX_RISK", 150.0), ("ROOM_MIN", 0.0)):
        monkeypatch.setattr(cs, k, v)


def bar(day, k, o, h, l, c):
    return {"t": int(dt.datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST).timestamp()) + 300 * k, "o": o, "h": h, "l": l, "c": c}


def market(sweep_close=101.5):
    """Day 1: range 90..110 closing 100 (CPR = 100..100, previous low 90). Day 2 drifts above it, then a candle at 09:55 dips under that swing low and closes back."""
    d1 = [bar(D1, k, 100, 100.5, 99.5, 100) for k in range(20)]
    d1[3] = bar(D1, 3, 100, 110, 99.5, 100)
    d1[6] = bar(D1, 6, 100, 100.5, 90, 100)
    d2 = [bar(D2, k, 101, 101.2, 100.8, 101) for k in range(8)]
    d2[4] = bar(D2, 4, 101, 101.2, 100.4, 101)                     # swing low 100.4, confirmed 3 candles later
    d2.append(bar(D2, 8, 101, 101.8, 100.1, sweep_close))          # 09:55
    return d1 + d2


def test_levels():
    r = cs.cpr_levels([bar(D1, 0, 100, 110, 90, 105)])
    assert round(r["pivot"], 3) == 101.667 and r["top"] > r["bottom"] and round(r["r1"], 2) == 113.33 and round(r["s1"], 2) == 93.33


def test_a_sweep_above_cpr_and_vwap_is_a_ce_signal():
    r = cs.evaluate(market(), D2)
    assert [(s["dir"], s["extreme"]) for s in r["signals"]] == [(1, 100.1)]
    assert r["last"]["c"] == 101.5 and r["vwap"] is not None
    assert cs.evaluate(market(sweep_close=100.2), D2)["signals"] == []          # closed under the swing low it swept: no reclaim
    assert cs.evaluate(market()[:20], D2)["signals"] == []                      # no candles today
    assert cs.evaluate(market()[20:], D2)["levels"] is None                     # no previous session


def test_signals_stop_after_1430():
    m = market()
    m[-1] = bar(D2, 63, 101, 101.8, 100.1, 101.5)                               # the 14:30 candle is the last one that counts
    assert len(cs.evaluate(m, D2)["signals"]) == 1
    m[-1] = bar(D2, 64, 101, 101.8, 100.1, 101.5)
    assert cs.evaluate(m, D2)["signals"] == []


def test_plan_stop_beyond_the_sweep_with_limits(first_rules):
    sig = {"dir": 1, "extreme": 100.0}
    assert cs.plan(sig, 130.0) == {"stop": 95.0, "risk": 35.0, "target": 180.0}
    assert cs.plan(sig, 102.0) == {"stop": 87.0, "risk": 15.0, "target": 152.0}                  # never tighter than 15
    assert cs.plan(sig, 250.0) is None                                          # wider than 150: skipped
    assert cs.plan({"dir": -1, "extreme": 200.0}, 170.0) == {"stop": 205.0, "risk": 35.0, "target": 120.0}


def test_exit_rules():
    at = lambda h, m, day=D2: dt.datetime(day.year, day.month, day.day, h, m, tzinfo=IST)
    assert cs.exit_reason(1, 95, D2, at(11, 0), 96) is None
    assert cs.exit_reason(1, 95, D2, at(11, 0), 95).startswith("SL")
    assert cs.exit_reason(-1, 205, D2, at(11, 0), 206).startswith("SL")
    assert cs.exit_reason(1, 95, D2, at(11, 0), None) is None                   # no index price: do nothing yet
    assert cs.exit_reason(1, 95, D2, at(15, 15), 120) == "Square-off 15:15"
    assert cs.exit_reason(1, 95, D1, at(9, 20), 120) == "Square-off 15:15"      # left over from an earlier day


def test_only_completed_candles_count():
    m = market()
    assert cs.completed(m, m[-1]["t"] + 299) == m[:-1] and cs.completed(m, m[-1]["t"] + 300) == m


def fake_store(monkeypatch, rows, paper=True):
    async def row(pool, day):
        return rows.get(day)

    async def claim(pool, day, sig, status, note="", spot=None, p=None):
        if day in rows:
            return False
        rows[day] = {"status": status, "dir": sig["dir"], "stop": p["stop"], "note": note}
        return True

    async def set_(pool, day, **f):
        rows[day].update(f)

    async def settings(pool):
        return {"paper_trade": paper}

    async def note(*a, **k):
        return True
    for name, fn in (("_row", row), ("_claim", claim), ("_set", set_), ("settings", settings)):
        monkeypatch.setattr(cs, name, fn)
    monkeypatch.setattr(cs.notify, "notify", note)

    async def no_price_rules(pool):                                  # no option candles in most of these tests: the price rules have their own
        return cs.risk.clean({"risk_pct": 0, "min_rr": 0})
    monkeypatch.setattr(cs.risk, "load", no_price_rules)


def hooks(monkeypatch, opened, candles):
    async def get():
        return candles

    async def ltp(sym):
        return 120.0

    async def open_(pool, symbol, qty, premium, sl, tp, setup):
        opened.append((symbol, qty, premium, sl, tp, setup))
        return 7
    contracts = [{"symbol": f"NIFTY15DEC26{k}CE", "strike": k, "type": "CE", "expiry": "15DEC2026"} for k in (50, 100, 150)]
    monkeypatch.setattr(cs, "CANDLE_WAIT", 0)
    monkeypatch.setattr(cs, "hooks", {"candles": get, "contracts": lambda u: contracts, "lot": lambda u: 65, "ltp": ltp, "open": open_, "close": None})


def test_the_first_fresh_signal_opens_one_paper_trade(monkeypatch, first_rules):
    rows, opened, m = {}, [], market()
    fake_store(monkeypatch, rows)
    hooks(monkeypatch, opened, m)
    now = dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST)
    assert asyncio.run(cs.check(None, now)) == "opened"
    assert opened[0][:3] == ("NIFTY15DEC26100CE", 65, 120.0) and opened[0][3] == 0.05 and opened[0][4] == 6000.0
    assert rows[D2]["status"] == "OPEN" and rows[D2]["position_id"] == 7
    assert asyncio.run(cs.check(None, now)) is None and len(opened) == 1          # one trade a day


def test_a_signal_seen_late_is_logged_not_traded_and_the_switch_is_respected(monkeypatch, first_rules):
    m = market()
    late = m + [bar(D2, 9, 101.5, 101.7, 101.4, 101.6)]
    rows, opened = {}, []
    fake_store(monkeypatch, rows)
    hooks(monkeypatch, opened, late)
    assert asyncio.run(cs.check(None, dt.datetime.fromtimestamp(late[-1]["t"] + 308, IST))) == "missed"
    assert rows[D2]["status"] == "MISSED" and opened == []
    rows.clear()
    fake_store(monkeypatch, rows, paper=False)
    hooks(monkeypatch, opened, m)
    assert asyncio.run(cs.check(None, dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST))) == "signal" and opened == []


def test_describe_calls_only_on_the_candle_that_just_closed(first_rules):
    m = market()
    at = lambda secs: dt.datetime.fromtimestamp(m[-1]["t"] + secs, IST)
    new = cs.describe("NIFTY 50", "NIFTY", m, at(308))
    assert new["call"] == "BUY CE" and new["rule"] == "cpr" and new["stop"] < new["price"] and new["score"] is None
    later = m + [bar(D2, 9, 101.5, 101.7, 101.4, 101.6)]
    old = cs.describe("NIFTY 50", "NIFTY", later, dt.datetime.fromtimestamp(later[-1]["t"] + 308, IST))
    assert old["call"] == "WAIT" and "CE at 10:00" in old["note"] and "open" in old["note"]
    assert cs.describe("X", "X", [], at(308))["ok"] is False


def test_limits_scale_with_price_outside_the_nifty(first_rules):
    assert cs.limits("NIFTY", 30000) == (5.0, 15.0, 150.0)
    assert [round(x, 2) for x in cs.limits("SBIN", 1000)] == [0.2, 0.6, 6.0]


class RuleStore(at.Store):
    def __init__(self):
        self.placed = []

    async def open_auto_positions(self):
        return []

    async def acted_on(self, symbol, ts):
        return False

    async def orders_today(self, day):
        return 0

    async def place(self, symbol, qty, price, sl, tp, product="NRML", setup=None):
        self.placed.append((symbol, qty, price, sl, tp, product, setup))
        return len(self.placed), 1000.0

    async def log(self, row):
        pass


def test_the_auto_trader_orders_on_the_rule_but_never_the_nifty():
    recorded = []

    async def sig(sym):
        return {"sym": sym, "ok": True, "rule": "cpr", "call": "BUY CE", "confidence": 0, "score": None, "price": 1000.0, "stop": 995.0, "risk": 5.0, "candle_ts": 1}

    async def ltp(sym):
        return 20.0

    async def record(*a):
        recorded.append(a)
    deps = at.Deps(fetch_candles=None, fetch_headlines=None, fetch_ltp=ltp, get_lot_size=lambda u: 500, signal=sig, record_signal_trade=record,
                   get_contracts=lambda u: [{"symbol": f"{u}29DEC261000CE", "strike": 1000, "type": "CE", "expiry": "29DEC2026"}])
    store = RuleStore()
    cfg = {**at.merge_settings(None), "universe": ["NIFTY 50", "RELIANCE"], "auto_stocks": True}
    now = dt.datetime(2026, 12, 8, 9, 40, tzinfo=IST)                       # before the old 11:30 window: the rule has its own
    out = {r["symbol"]: r for r in asyncio.run(at.run_cycle(store, cfg, deps, now=now))}
    assert out["NIFTY 50"]["action"] == "SKIP" and "its own switch" in out["NIFTY 50"]["detail"]
    assert out["RELIANCE"]["action"] == "ORDER" and len(store.placed) == 1
    _, qty, price, sl, tp, product, setup = store.placed[0]
    assert (sl, tp, product, setup) == (0.05, 1000.0, "MIS", "RELIANCE stop 995.00")
    assert recorded[0][0] == "RELIANCE" and recorded[0][3] == 1


def test_room_measures_the_next_level():
    L = {"pivot": 100.0, "top": 101.0, "bottom": 99.0, "r1": 120.0, "s1": 80.0, "pdh": 130.0, "pdl": 70.0}
    assert cs.room(102.0, 1, L) == 18.0                     # CE above the CPR: next is R1 at 120
    assert cs.room(100.5, 1, L) == 0.5                      # CE inside the CPR: the CPR top is right above
    assert cs.room(200.0, 1, L) is None                     # nothing above: unlimited room
    assert cs.room(95.0, -1, L) == 15.0                     # PE below the CPR: next is S1 at 80
    assert cs.room_fields(102.0, 1, L) == {"room_pts": 18.0, "room_ok": True}
    assert cs.room_fields(100.5, 1, L) == {"room_pts": 0.5, "room_ok": False} and cs.room_fields(60.0, 1, L) == {"room_pts": 39.0, "room_ok": True}
    assert cs.room_fields(155.0, 1, L) == {"room_pts": 5.0, "room_ok": False}              # R2 = 160 is next
    assert cs.room_ok(155.0, 1, L) is False and cs.room_ok(102.0, 1, L) is True and cs.room_ok(1.0, 1, None) is True
    assert cs.room_fields(170.0, 1, L) == {"room_pts": None, "room_ok": True} and cs.room_fields(1, 1, None) == {}
    assert cs.ROOM_MIN == 10.0


def test_the_live_rules_since_5_dec_2026():
    assert (cs.BUFFER, cs.MIN_RISK, cs.MAX_RISK, cs.TARGET_PTS, cs.ROOM_MIN) == (30.0, 40.0, 40.0, 50.0, 10.0)
    sig = {"dir": 1, "extreme": 25995.0}
    assert cs.plan(sig, 26000.0) == {"stop": 25960.0, "risk": 40.0, "target": 26050.0}        # 5 + 30 = 35, raised to the 40 minimum
    assert cs.plan({"dir": 1, "extreme": 25990.0}, 26000.0)["risk"] == 40.0                  # exactly 10 + 30
    assert cs.plan({"dir": 1, "extreme": 25989.0}, 26000.0) is None                          # needs 41 > 40: skipped
    assert cs.plan({"dir": -1, "extreme": 26004.0}, 26000.0) == {"stop": 26040.0, "risk": 40.0, "target": 25950.0}
    assert [round(x, 2) for x in cs.limits("SBIN", 1000)] == [1.2, 1.6, 1.6] and round(cs.plan({"dir": 1, "extreme": 999.9}, 1000.0, "SBIN")["target"], 2) == 1002.0
    assert cs.RULES_SINCE == dt.date(2026, 12, 6)


def test_the_target_closes_the_trade_and_the_stop_wins_a_tie():
    assert cs.exit_reason(1, 25965, D2, dt.datetime(2026, 12, 8, 11, 0, tzinfo=IST), 26049, target=26050) is None
    assert cs.exit_reason(1, 25965, D2, dt.datetime(2026, 12, 8, 11, 0, tzinfo=IST), 26050, target=26050).startswith("Target")
    assert cs.exit_reason(-1, 26034, D2, dt.datetime(2026, 12, 8, 11, 0, tzinfo=IST), 25949, target=25950).startswith("Target")
    assert cs.exit_reason(1, 25965, D2, dt.datetime(2026, 12, 8, 11, 0, tzinfo=IST), 26100, target=None) is None    # trades before the change: no target


def test_room_check_skips_the_day_when_the_next_level_is_too_close(monkeypatch, first_rules):
    monkeypatch.setattr(cs, "ROOM_MIN", 10.0)            # market(): the CE closes at 101.5 with R1 / the previous high at 110, 8.5 away
    rows, opened, m = {}, [], market()
    fake_store(monkeypatch, rows)
    hooks(monkeypatch, opened, m)
    assert asyncio.run(cs.check(None, dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST))) == "skipped"
    assert rows[D2]["status"] == "SKIPPED" and "8.5" in rows[D2]["note"] and opened == []
    d = cs.describe("NIFTY 50", "NIFTY", m, dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST))
    assert d["call"] == "WAIT" and "skipped" in d["note"]
    monkeypatch.setattr(cs, "ROOM_MIN", 8.0)
    assert cs.describe("NIFTY 50", "NIFTY", m, dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST))["call"] == "BUY CE"


def test_nifty_only_other_symbols_get_no_call(first_rules):
    m = market()
    now = dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST)
    assert cs.describe("NIFTY 50", "NIFTY", m, now)["call"] == "BUY CE"
    for sym, und in (("RELIANCE", "RELIANCE"), ("BANK NIFTY", "BANKNIFTY")):
        d = cs.describe(sym, und, m, now)                                    # the same candles that give the Nifty a call
        assert d["call"] == "WAIT" and d["ok"] is True and "Nifty only" in d["note"] and d["price"] == m[-1]["c"]


def test_the_auto_trader_can_use_the_options_own_day_low_and_high():
    recorded = []
    now = dt.datetime(2026, 12, 8, 10, 0, tzinfo=IST)
    earlier = int(now.timestamp()) - 600

    async def sig(sym):
        return {"sym": sym, "ok": True, "rule": "cpr", "call": "BUY CE", "confidence": 0, "score": None, "price": 1000.0, "stop": 995.0, "risk": 5.0, "candle_ts": 1}

    async def ltp(sym):
        return 20.0

    async def record(*a, **k):
        recorded.append(k)
    candles = [{"t": earlier, "o": 18, "h": 26, "l": 15, "c": 19}]

    async def option_candles(sym):
        return candles
    deps = at.Deps(fetch_candles=None, fetch_headlines=None, fetch_ltp=ltp, get_lot_size=lambda u: 500, signal=sig, record_signal_trade=record, option_candles=option_candles,
                   get_contracts=lambda u: [{"symbol": f"{u}29DEC261000CE", "strike": 1000, "type": "CE", "expiry": "29DEC2026"}])
    cfg = {**at.merge_settings(None), "universe": ["RELIANCE"], "auto_stocks": True}
    store = RuleStore()
    asyncio.run(at.run_cycle(store, cfg, deps, now=now))
    assert store.placed[0][3:] == (15, 26, "MIS", "Option day low 15.00, target 26.00") and recorded == [{"by_option": True}]
    candles.clear()                                                          # no option candles: no order
    store = RuleStore()
    out = asyncio.run(at.run_cycle(store, cfg, deps, now=now))
    assert store.placed == [] and "no day low" in out[0]["detail"]


def test_the_nifty_paper_trade_can_use_the_options_own_day_low_and_high(monkeypatch, first_rules):
    rows, opened, m = {}, [], market()
    fake_store(monkeypatch, rows)
    hooks(monkeypatch, opened, m)
    now = dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST)

    async def option_candles(sym):
        return [{"t": int(now.timestamp()) - 900, "o": 110, "h": 150, "l": 90, "c": 115}]

    async def yes(pool):
        return True
    monkeypatch.setitem(cs.hooks, "option_candles", option_candles)
    monkeypatch.setattr(cs, "_by_option", yes)
    assert asyncio.run(cs.check(None, now)) == "opened"
    assert opened[0][3:] == (90, 150, "Option day low 90.00, target 150.00") and rows[D2]["opt_exit"] is True


def test_other_symbols_are_answered_without_asking_the_broker_for_candles():
    async def fetch():
        raise AssertionError("no candle request for a symbol the rule does not run on")
    for sym, und in (("RELIANCE", "RELIANCE"), ("BANK NIFTY", "BANKNIFTY"), ("INDIA VIX", None)):
        r = asyncio.run(cs.signal(sym, und, fetch=fetch))
        assert (r["ok"], r["call"], r["note"]) == (True, "WAIT", cs.NIFTY_ONLY)


def test_the_risk_rules_of_the_nifty_trade_are_measured_on_the_option(monkeypatch, first_rules):
    rows, opened, m = {}, [], market()
    fake_store(monkeypatch, rows)
    hooks(monkeypatch, opened, m)
    now = dt.datetime.fromtimestamp(m[-1]["t"] + 308, IST)

    async def option_candles(sym):
        return [{"t": int(now.timestamp()) - 900, "o": 110, "h": 150, "l": 90, "c": 115}]          # bought at 120: risk 30, reward 30

    async def on(pool):
        return cs.risk.clean({"capital": 1_000_000})
    monkeypatch.setitem(cs.hooks, "option_candles", option_candles)
    monkeypatch.setattr(cs.risk, "load", on)
    assert asyncio.run(cs.check(None, now)) == "skipped" and opened == []
    assert rows[D2]["status"] == "SKIPPED" and "reward to risk 1.00" in rows[D2]["note"]
