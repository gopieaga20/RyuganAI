"""The Chart page's switches (POST /api/strategy/apply): a strategy is saved, run and applied to one symbol."""
import asyncio
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import auth
import autotrader
import cpr_backtest as cb
import cpr_sweep as cs
import strategy_live as sl


@pytest.fixture(autouse=True)
def stocks_allowed(monkeypatch):
    """The stock code still exists, switched off by sl.STOCKS_ALLOWED (test_stock_strategies.py checks that); these tests exercise it."""
    monkeypatch.setattr(sl, "STOCKS_ALLOWED", True)


class Pool:
    def acquire(self):
        class Ctx:
            async def __aenter__(self):
                return types.SimpleNamespace(fetch=self.fetch)

            async def __aexit__(self, *a):
                return False

            async def fetch(self, *a):
                return []
        return Ctx()


@pytest.fixture
def app(monkeypatch):
    stored, auto = {}, {"enabled": False, "universe": ["NIFTY 50"]}

    async def get_setting(_pool, key, default=""):
        return stored.get(key, default)

    async def set_setting(_pool, key, value):
        stored[key] = value

    async def user(_pool, _request):
        return {"id": 1}

    async def load_settings(_pool):
        return dict(auto)

    async def save_settings(_pool, changes):
        auto.update(changes)
        return dict(auto)

    monkeypatch.setattr(auth, "get_setting", get_setting)
    monkeypatch.setattr(auth, "set_setting", set_setting)
    monkeypatch.setattr(auth, "user_for_request", user)
    monkeypatch.setattr(autotrader, "load_settings", load_settings)
    monkeypatch.setattr(autotrader, "save_settings", save_settings)
    monkeypatch.setitem(cs.hooks, "lot", lambda u: 25)
    before = dict(sl._active)
    request = types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(pool=Pool())))

    def call(**body):
        return asyncio.run(sl.apply_strategy(sl.ApplyBody(**body), request))

    yield call, stored, auto
    sl._active.update(before)


def test_applying_saves_runs_and_turns_paper_trading_on(app):
    call, stored, auto = app
    out = call(symbol="TCS", name="CPR sweep", settings={"strategy": "cpr"}, apply=True)
    assert out["applied"] == ["CPR sweep"] and out["auto_on"]
    assert auto["universe"] == ["NIFTY 50", "TCS"]
    assert [p["name"] for p in json.loads(stored[cb._preset_key({"id": 1})])] == ["CPR sweep"]
    out = call(symbol="TCS", name="CPR sweep", apply=False)
    assert out["applied"] == []


def test_alerts_change_without_applying_anything(app):
    call, _, auto = app
    assert call(symbol="TCS", alert=True)["alert"] is True
    assert auto["universe"] == ["NIFTY 50", "TCS"] and not auto["enabled"]                  # listed, or it would never be looked at
    out = call(symbol="TCS", alert=False)
    assert out["applied"] == [] and out["alert"] is False and not auto["enabled"]


def test_a_changed_setting_reaches_the_running_copy(app):
    call, _, _ = app
    call(symbol="TCS", name="CPR sweep", settings={"strategy": "cpr"}, apply=True)
    pool = Pool()
    assert asyncio.run(sl.refresh(pool, "CPR sweep", {"strategy": "cpr", "max_trades": 3}))
    assert asyncio.run(sl.load(pool))["strategies"][0]["cfg"]["max_trades"] == 3
    assert not asyncio.run(sl.refresh(pool, "CPR sweep", {"strategy": "cpr", "tf": 10}))
