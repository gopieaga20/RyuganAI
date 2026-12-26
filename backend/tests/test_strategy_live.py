"""The saved strategy running live (strategy_live.py): the engine's trades on today's candles become paper trades, once each."""
import asyncio
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import auth
import autotrader
import cpr_sweep as cs
import notify
import strategy_live as sl
from test_cpr_backtest import bar, session, vwap_day


@pytest.fixture(autouse=True)
def stocks_allowed(monkeypatch):
    """The stock code still exists, switched off by sl.STOCKS_ALLOWED (test_stock_strategies.py checks that); these tests exercise it."""
    monkeypatch.setattr(sl, "STOCKS_ALLOWED", True)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SAVED = {"strategy": "cpr_vwap_rules", "vwap_entry": "hl", "stop_mode": "vwap", "vwap_stop": 25, "unit": "pts", "room_min": 0, "cpr_side": "close", "target_mode": "none",
         "rules_move": 0, "rules_early": 0, "rules_break": 0, "rules_hammer": 0, "tf": 5, "lots": 2}


class Conn:
    def __init__(self, rows):
        self.rows = rows

    async def fetch(self, sql, *args):
        return [dict(r) for r in self.rows if "WHERE day = $1" not in sql or r["day"] == args[0]]

    async def execute(self, sql, *args):
        if sql.startswith("INSERT INTO strat_trades"):
            cols = [c.strip() for c in re.search(r"\((.*?)\) VALUES", sql).group(1).split(",")]
            row = dict(zip(cols, args))
            if not any(r["day"] == row["day"] and r["entry_t"] == row["entry_t"] and r["preset"] == row["preset"] and r["symbol"] == row["symbol"] for r in self.rows):
                self.rows.append(row)
        elif sql.startswith("UPDATE strat_trades SET"):
            sets = re.findall(r"(\w+) = \$(\d+)", sql.split("WHERE")[0])
            for r in self.rows:
                if r["day"] == args[0] and r["entry_t"] == args[1] and r["preset"] == args[2] and r["symbol"] == args[3]:
                    r.update({k: args[int(i) - 1] for k, i in sets})


class Pool:
    def __init__(self):
        self.rows = []

    def acquire(self):
        pool = self

        class Ctx:
            async def __aenter__(self):
                return Conn(pool.rows)

            async def __aexit__(self, *a):
                return False
        return Ctx()


@pytest.fixture
def live(monkeypatch):
    pool, state = Pool(), {"candles": [], "closed": [], "opened": []}

    async def get_setting(_pool, key, default=""):
        if key == "risk.rules":                                       # no option candles here: the price rules are tested below
            return json.dumps({"risk_pct": 0, "min_rr": 0})
        return json.dumps(state.get("saved") or {"enabled": True, "name": "My setup", "cfg": SAVED})

    async def candles():
        return state["candles"]

    async def ltp(sym):
        return 100.0

    async def open_(_pool, symbol, qty, premium, sl_, tp, setup):
        state["opened"].append((symbol, qty, premium))
        return 7

    async def close(_pool, pid, price, why):
        state["closed"].append((pid, price, why))
        return 500.0

    async def silent(*a, **k):
        return None
    async def auto_on(_pool):
        return {"enabled": state["auto"]}
    state["auto"] = True
    monkeypatch.setattr(auth, "get_setting", get_setting)
    monkeypatch.setattr(autotrader, "load_settings", auto_on)
    monkeypatch.setattr(notify, "notify", silent)
    contracts = [{"type": t, "expiry": "10Nov2026", "strike": 25000, "symbol": f"NIFTY10NOV2625000{t}"} for t in ("CE", "PE")]
    monkeypatch.setitem(cs.hooks, "candles", candles)
    monkeypatch.setitem(cs.hooks, "lot", lambda u: 75)
    monkeypatch.setitem(cs.hooks, "contracts", lambda u: contracts)
    monkeypatch.setitem(cs.hooks, "ltp", ltp)
    monkeypatch.setitem(cs.hooks, "close", close)
    monkeypatch.setitem(sl.hooks, "open", open_)
    return pool, state


def at(h, m):
    return dt.datetime(2026, 11, 5, h, m, tzinfo=IST)


def test_a_trade_the_engine_opens_is_entered_once_and_closed_when_its_stop_is_touched(live):
    pool, state = live
    base = session(2) + session(3) + session(4) + vwap_day()
    state["candles"] = base + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]            # the 09:45 candle is still forming
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened"]
    assert len(pool.rows) == 1 and pool.rows[0]["status"] == "OPEN" and pool.rows[0]["dir"] == 1 and pool.rows[0]["preset"] == "My setup"
    assert state["opened"] == [("NIFTY10NOV2625000CE", 150, 100.0)]                  # 2 lots of 75
    assert asyncio.run(sl.tick(pool, at(9, 47))) == [] and len(pool.rows) == 1           # the same trade is not entered twice
    state["candles"] = base + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9), bar(5, 9, 50, 100.9, 101.0, 70.0, 80.0)]
    assert asyncio.run(sl.tick(pool, at(9, 51))) == ["closed"]
    assert pool.rows[0]["status"] == "CLOSED" and pool.rows[0]["pnl"] == 460 and state["closed"][0][0] == 7
    assert asyncio.run(sl.tick(pool, at(9, 52))) == []


def test_a_trade_found_late_is_recorded_as_missed_not_entered(live):
    pool, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9), bar(5, 9, 50, 100.9, 101.0, 100.8, 100.9)]
    assert asyncio.run(sl.tick(pool, at(9, 58))) == ["missed"]
    assert pool.rows[0]["status"] == "MISSED" and state["opened"] == []


def test_the_signal_candle_must_have_closed():
    base = session(2) + session(3) + session(4) + vwap_day()
    cfg = sl.to_settings(SAVED)
    forming = base[:-1] + [{**base[-1]}]                                                  # the 09:40 signal candle still forming at 09:42
    assert sl.todays_trades(forming, 75, cfg, at(9, 42)) == []
    done = sl.todays_trades(base + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)], 75, cfg, at(9, 46))
    assert len(done) == 1 and done[0]["open"] and not done[0]["final"]


def test_only_5_minute_candles_without_the_sector_check_can_run():
    with pytest.raises(ValueError, match="can run live"):
        sl.to_settings({**SAVED, "tf": 10})
    with pytest.raises(ValueError, match="sector"):
        sl.to_settings({**SAVED, "sectors": "all"})


def test_nothing_happens_when_switched_off_or_outside_market_hours(live, monkeypatch):
    pool, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    assert asyncio.run(sl.tick(pool, at(8, 50))) == []
    assert asyncio.run(sl.tick(pool, dt.datetime(2026, 11, 7, 9, 46, tzinfo=IST))) == []   # a Saturday

    async def off(_pool, key, default=""):
        return json.dumps({"enabled": False, "name": "x", "cfg": SAVED})
    monkeypatch.setattr(auth, "get_setting", off)
    assert asyncio.run(sl.tick(pool, at(9, 46))) == [] and pool.rows == []


def test_it_trades_only_while_the_auto_paper_trading_switch_is_on(live):
    pool, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    state["auto"] = False
    assert asyncio.run(sl.tick(pool, at(9, 46))) == [] and pool.rows == []
    state["auto"] = True
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened"]


def test_a_picked_saved_strategy_stops_the_auto_trader_acting_on_the_cpr_call(live):
    asyncio.run(sl.load(live[0]))
    assert sl.selected() is True


def test_with_option_exits_the_engine_does_not_close_the_position_before_1515(live, monkeypatch):
    pool, state = live
    levels = []

    async def auto_on(_pool):
        return {"enabled": True, "exit_levels": "option_day"}

    async def option_candles(sym):
        return [{"t": int(at(9, 30).timestamp()), "o": 95, "h": 120, "l": 80, "c": 100}]

    async def open_(_pool, symbol, qty, premium, sl_, tp, setup):
        levels.append((sl_, tp, setup))
        return 7
    monkeypatch.setattr(autotrader, "load_settings", auto_on)
    monkeypatch.setitem(cs.hooks, "option_candles", option_candles)
    monkeypatch.setitem(sl.hooks, "open", open_)
    base = session(2) + session(3) + session(4) + vwap_day()
    state["candles"] = base + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened"]
    assert levels == [(80, 120, "My setup: option day low 80.00, target 120.00")] and pool.rows[0]["opt_exit"] is True
    state["candles"] = base + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9), bar(5, 9, 50, 100.9, 101.0, 70.0, 80.0)]
    assert asyncio.run(sl.tick(pool, at(9, 51))) == [] and pool.rows[0]["status"] == "OPEN"      # the Nifty stop no longer closes it
    assert asyncio.run(sl.tick(pool, at(15, 16))) == ["closed"]


def approve(monkeypatch, state, approved=True, universe=("NIFTY 50",)):
    """The picked setting, approved or only picked; Telegram on; returns the list of messages sent."""
    sent = []

    async def get_setting(_pool, key, default=""):
        return json.dumps(state.get("saved") or {"enabled": True, "name": "My setup", "cfg": SAVED, "approved": approved})

    async def settings(_pool):
        return {"enabled": True, "universe": list(universe)}

    async def wanted(_pool, kind):
        return kind == "approved"

    async def send(_pool, kind, text, key=None):
        sent.append((kind, text, key))
        return True

    async def candles(symbol, tf):
        assert tf == 5
        return state["candles"]
    monkeypatch.setattr(auth, "get_setting", get_setting)
    monkeypatch.setattr(autotrader, "load_settings", settings)
    monkeypatch.setattr(notify, "wanted", wanted)
    monkeypatch.setattr(notify, "notify", send)
    monkeypatch.setitem(sl.hooks, "candles", candles)
    return sent


def test_an_approved_setting_sends_its_entry_to_telegram_while_it_is_fresh(live, monkeypatch):
    _, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    sent = approve(monkeypatch, state)
    assert [sym for _, sym, _ in asyncio.run(sl.alerts(None, at(9, 46)))] == ["NIFTY 50"]
    kind, text, key = sent[0]
    assert kind == "approved" and key.startswith("approved:My setup:NIFTY 50:")
    assert "STRATEGY SIGNAL: My setup" in text and "BUY CE · NIFTY 50" in text and "No real order" in text
    assert asyncio.run(sl.alerts(None, at(9, 55))) == [] and len(sent) == 1                 # too old by then


def test_only_approval_sends_signals_and_pauses_the_standing_vwap_alerts(live, monkeypatch):
    _, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day()
    sent = approve(monkeypatch, state, approved=False)
    assert asyncio.run(sl.alerts(None, at(9, 46))) == [] and sent == []
    assert sl.selected() and not sl.vwap_sr.hooks["approved"]()
    approve(monkeypatch, state, approved=True)
    asyncio.run(sl.load(None))
    assert sl.vwap_sr.hooks["approved"]()


STOCK = {"strategy": "vwap_sr_stock", "stop_mode": "rule", "target_mode": "rule", "tf": 5, "max_trades": 2, "unit": "pts"}


def two(approved=True, max_open=2, extra=None):
    return {"strategies": [{"name": "A", "cfg": SAVED, "approved": approved}, {"name": "B", "cfg": SAVED, "approved": approved}] + (extra or []), "max_open": max_open}


def test_several_strategies_each_enter_their_own_trade_even_in_the_same_minute(live):
    pool, state = live
    state["saved"] = two()
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened", "opened"]
    assert sorted((r["preset"], r["status"]) for r in pool.rows) == [("A", "OPEN"), ("B", "OPEN")]
    assert asyncio.run(sl.tick(pool, at(9, 47))) == []                                          # neither is entered twice


def test_the_open_limit_covers_all_strategies_together(live):
    pool, state = live
    state["saved"] = two(max_open=1)
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened", "skipped"]
    skipped = next(r for r in pool.rows if r["status"] == "SKIPPED")
    assert skipped["preset"] == "B" and "limit is 1" in skipped["note"] and len(state["opened"]) == 1


def test_a_stock_strategy_never_trades_the_nifty_and_leaves_the_indices_out_of_its_alerts(live, monkeypatch):
    pool, state = live
    state["saved"] = {"strategies": [{"name": "Stocks", "cfg": STOCK, "approved": True}], "max_open": 2}
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    assert asyncio.run(sl.tick(pool, at(9, 46))) == [] and state["opened"] == []
    sent = approve(monkeypatch, state)
    assert asyncio.run(sl.alerts(None, at(9, 46))) == [] and sent == []


def test_each_approved_strategy_alerts_by_name_and_names_the_ones_that_agree(live, monkeypatch):
    _, state = live
    state["saved"] = two()
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    sent = approve(monkeypatch, state)
    got = asyncio.run(sl.alerts(None, at(9, 46)))
    assert sorted(name for name, _, _ in got) == ["A", "B"]
    texts = {k.split(":")[1]: t for _, t, k in sent}
    assert "STRATEGY SIGNAL: A" in texts["A"] and "Also signalled the same way today by: B" in texts["A"]
    assert "Also signalled the same way today by: A" in texts["B"]


def test_a_single_strategy_saved_by_the_earlier_version_still_loads(live):
    pool, state = live
    s = asyncio.run(sl.load(pool))
    assert [e["name"] for e in s["strategies"]] == ["My setup"] and s["max_open"] == 2 and s["enabled"]


def test_by_default_the_nifty_alerts_every_strategy_and_a_stock_only_the_approved_ones(live, monkeypatch):
    _, state = live
    state["saved"] = two(approved=False)
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    approve(monkeypatch, state, universe=("NIFTY 50", "RELIANCE"))
    got = asyncio.run(sl.alerts(None, at(9, 46)))
    assert sorted({sym for _, sym, _ in got}) == ["NIFTY 50"]
    state["saved"] = two(approved=True)
    got = asyncio.run(sl.alerts(None, at(9, 46)))
    assert sorted({sym for _, sym, _ in got}) == ["NIFTY 50", "RELIANCE"]


def test_the_scanner_call_follows_the_picked_strategies(live, monkeypatch):
    pool, state = live
    state["saved"] = two(approved=True)
    approve(monkeypatch, state, universe=("NIFTY 50", "RELIANCE"))
    asyncio.run(sl.load(pool))
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    r = asyncio.run(sl.scan_call("NIFTY 50", at(9, 46)))
    assert r["call"] == "BUY CE" and r["confidence"] == 100 and r["rule"] == "strategy" and "A" in r["note"] and "B" in r["note"]
    state["candles"] = session(2) + session(3) + session(4) + vwap_day()
    r = asyncio.run(sl.scan_call("NIFTY 50", at(9, 46)))
    assert r["call"] == "WAIT" and r["confidence"] == 0


def per_symbol(**reliance):
    return {"RELIANCE": {"strategies": ["B"], "paper": True, "alert": True, "lots": 3, "max_trades": 1, **reliance},
            "NIFTY": {"strategies": [], "paper": False, "alert": False, "lots": None, "max_trades": None}}


def stock_hooks(monkeypatch, state):
    contracts = {u: [{"type": t, "expiry": "10Nov2026", "strike": k, "symbol": f"{u}10NOV26{k}{t}"} for t in ("CE", "PE")] for u, k in (("NIFTY", 25000), ("RELIANCE", 100))}
    monkeypatch.setitem(cs.hooks, "lot", lambda u: {"NIFTY": 75, "RELIANCE": 500}.get(u))
    monkeypatch.setitem(cs.hooks, "contracts", lambda u: contracts[u])

    async def settings(_pool):
        return {"enabled": True, "universe": ["RELIANCE"]}
    monkeypatch.setattr(autotrader, "load_settings", settings)

    async def candles(symbol, tf):
        return state["candles"]
    monkeypatch.setitem(sl.hooks, "candles", candles)

    async def get_setting(_pool, key, default=""):
        return json.dumps(state["symbols"] if key == sl.SYMBOLS_KEY else state.get("risk", {"risk_pct": 0, "min_rr": 0}) if key == "risk.rules" else state["saved"])
    monkeypatch.setattr(auth, "get_setting", get_setting)


def test_a_stock_trades_its_own_strategies_with_its_lots_and_the_nifty_switched_off_does_not(live, monkeypatch):
    pool, state = live
    state["saved"], state["symbols"] = two(approved=False), per_symbol()
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    stock_hooks(monkeypatch, state)
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened"]
    assert [(r["symbol"], r["preset"]) for r in pool.rows] == [("RELIANCE", "B")]
    assert state["opened"] == [("RELIANCE10NOV26100CE", 1500, 100.0)]
    assert asyncio.run(sl.tick(pool, at(9, 47))) == []


def test_a_symbols_saved_trades_a_day_no_longer_limits_paper_trades(live, monkeypatch):
    pool, state = live
    state["saved"], state["symbols"] = two(approved=False), per_symbol(strategies=["A", "B"])
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    stock_hooks(monkeypatch, state)
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened", "opened"]      # saved with max_trades 1; only "Max trades a day" limits


def test_alerts_and_the_scanner_follow_each_symbols_choice(live, monkeypatch):
    pool, state = live
    state["saved"], state["symbols"] = two(approved=True), per_symbol(paper=False)
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    approve(monkeypatch, state, universe=("RELIANCE",))
    stock_hooks(monkeypatch, state)
    got = asyncio.run(sl.alerts(None, at(9, 46)))
    assert [(n, sym) for n, sym, _ in got] == [("B", "RELIANCE")]
    asyncio.run(sl.load(pool))
    r = asyncio.run(sl.scan_call("RELIANCE", at(9, 46)))
    assert r["call"] == "BUY CE" and r["note"] == "Confirmed by B"
    assert asyncio.run(sl.scan_call("NIFTY 50", at(9, 46)))["call"] == "WAIT"
    assert asyncio.run(sl.tick(pool, at(9, 46))) == []


def test_the_auto_trader_does_not_order_a_strategy_confirmed_call():
    import autotrader as at_
    ok, why = at_.decide({"ok": True, "sym": "RELIANCE", "call": "BUY CE", "rule": "strategy", "confidence": 100}, at_.DEFAULTS, [], dt.datetime(2026, 11, 5, 10, 0, tzinfo=IST))
    assert not ok and "strategy" in why


def test_selecting_a_saved_setting_on_a_row_runs_it_for_that_symbol_only_and_drops_it_when_unused(live, monkeypatch):
    pool, state = live
    store = {sl.KEY: json.dumps({"strategies": [{"name": "A", "cfg": SAVED, "approved": False}], "max_open": 2})}

    async def get_setting(_pool, key, default=""):
        return store.get(key, default)

    async def set_setting(_pool, key, value):
        store[key] = value

    async def user(_pool, _request):
        return {"id": 1}

    async def presets(_pool, _user):
        return [{"name": "B", "settings": SAVED}]

    async def settings(_pool):
        return {"enabled": True, "universe": ["RELIANCE"]}
    monkeypatch.setattr(auth, "get_setting", get_setting)
    monkeypatch.setattr(auth, "set_setting", set_setting)
    monkeypatch.setattr(auth, "user_for_request", user)
    monkeypatch.setattr(sl.cb, "_presets", presets)
    monkeypatch.setattr(autotrader, "load_settings", settings)
    request = type("R", (), {"app": type("A", (), {"state": type("S", (), {"pool": pool})()})()})()

    def save(**kw):
        asyncio.run(sl.set_symbol(sl.SymbolBody(**kw), request))
        return asyncio.run(sl.load(pool))
    s = save(symbol="RELIANCE", strategies=["B"], paper=True, alert=True)
    assert [e["name"] for e in s["strategies"]] == ["A", "B"]
    assert sl.symbol_cfg("RELIANCE", s["strategies"], s["symbols"])["strategies"] == ["B"]
    assert sl.symbol_cfg("NIFTY 50", s["strategies"], s["symbols"])["strategies"] == ["A"]          # the Nifty did not take the new one
    s = save(symbol="RELIANCE", strategies=[], paper=True, alert=True)
    assert [e["name"] for e in s["strategies"]] == ["A"]


def option_day(monkeypatch, low, high):
    """The bought option's own 5-minute candle of the day: the premium is 100 in these tests."""
    async def option_candles(sym):
        return [bar(5, 9, 30, 100.0, high, low, 100.0)]
    monkeypatch.setitem(cs.hooks, "option_candles", option_candles)


def test_the_risk_rules_are_measured_on_the_option_not_on_the_stock(live, monkeypatch):
    pool, state = live
    state["saved"], state["symbols"] = two(approved=False), per_symbol()
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    stock_hooks(monkeypatch, state)
    option_day(monkeypatch, 90.0, 130.0)                                     # one lot of 500 risks (100 - 90) x 500 = 5,000
    state["risk"] = {"capital": 100_000, "risk_pct": 1}
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["skipped"] and "over your ₹1,000" in pool.rows[0]["note"]
    pool.rows.clear()
    state["risk"] = {"capital": 600_000, "risk_pct": 1}                      # room for one of the three lots asked
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["opened"] and state["opened"] == [("RELIANCE10NOV26100CE", 500, 100.0)]
    pool.rows.clear()
    option_day(monkeypatch, 90.0, 110.0)                                     # the option pays 1 for 1
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["skipped"] and "reward to risk 1.00" in pool.rows[0]["note"]


def test_the_strict_fundamental_check_stops_a_stock_ce_without_data(live, monkeypatch):
    pool, state = live
    state["saved"], state["symbols"] = two(approved=False), per_symbol(fund_check="gate")
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    stock_hooks(monkeypatch, state)
    assert asyncio.run(sl.tick(pool, at(9, 46))) == ["skipped"] and "unknown or old" in pool.rows[0]["note"]


def test_the_alert_gives_the_stocks_levels_and_the_options_risk(live, monkeypatch):
    _, state = live
    state["candles"] = session(2) + session(3) + session(4) + vwap_day() + [bar(5, 9, 45, 100.9, 101.0, 100.85, 100.9)]
    sent = approve(monkeypatch, state)
    option_day(monkeypatch, 90.0, 110.0)
    asyncio.run(sl.alerts(None, at(9, 46)))
    text = sent[0][1]
    assert "Stop-loss " in text and "Option: NIFTY10NOV2625000CE at 100.00" in text and "2 lots (150 qty), risk ₹1,500" in text and "day low 90.00, day high 110.00" in text
    assert "Breaks your risk rules: the option's reward to risk 1.00" in text and "Why:" not in text and "Risks:" not in text
