"""The "Strategies on stocks" setting, and the alert settings keeping every kind."""
import asyncio

import autotrader
import main
import notify
import strategy_live as sl

RUNNING = [{"name": "A", "approved": True, "settings": type("S", (), {"strategy": "ema"})()}]
SAVED = {"RELIANCE": {"strategies": ["A"], "paper": True, "alert": True}}


def test_off_is_the_default():
    assert autotrader.merge_settings("{}")["stock_strategies"] is False
    assert "stock_strategies" in autotrader.USER_KEYS


def test_off_stops_strategies_on_stocks_only_and_keeps_what_was_saved():
    off = sl.active_cfg("RELIANCE", RUNNING, SAVED, False)
    assert off["strategies"] == [] and off["paper"] is False and off["alert"] is True          # its indicator alerts stay
    assert sl.active_cfg("RELIANCE", RUNNING, SAVED, True)["strategies"] == ["A"]
    assert SAVED["RELIANCE"]["strategies"] == ["A"]
    for index in ("NIFTY 50", "BANKNIFTY", "SENSEX"):
        assert sl.active_cfg(index, RUNNING, {}, False) == sl.symbol_cfg(index, RUNNING, {})


def test_the_history_hook_follows_the_setting(monkeypatch):
    async def off(pool):
        return {"stock_strategies": False}
    monkeypatch.setattr(autotrader, "load_settings", off)
    assert not asyncio.run(sl.strategies_on(None, "RELIANCE")) and asyncio.run(sl.strategies_on(None, "NIFTY"))


def test_saving_the_alert_settings_keeps_every_kind():
    fields = main.NotifySettings.model_fields
    assert set(notify.KINDS) <= set(fields)                                     # a kind left out was reset to its default on every save
    assert {k: fields[k].default for k in notify.KINDS} == {k: notify.DEFAULTS[k] for k in notify.KINDS}
    assert main.NotifySettings(indicators=True, sector=False).model_dump()["indicators"] is True
