"""Strategies run on the indices only, and the alert settings keep every kind."""
import asyncio

import autotrader
import main
import notify
import strategy_live as sl

RUNNING = [{"name": "A", "approved": True, "settings": type("S", (), {"strategy": "ema"})()}]
SAVED = {"RELIANCE": {"strategies": ["A"], "paper": True, "alert": True}}


def test_there_is_no_setting_for_it():
    assert "stock_strategies" not in autotrader.USER_KEYS and "stock_strategies" not in autotrader.merge_settings("{}")


def test_a_stock_runs_no_strategy_but_what_was_saved_is_kept():
    off = sl.active_cfg("RELIANCE", RUNNING, SAVED)
    assert off["strategies"] == [] and off["paper"] is False and off["alert"] is True          # its indicator alerts stay
    assert SAVED["RELIANCE"]["strategies"] == ["A"]
    for index in ("NIFTY 50", "BANKNIFTY", "SENSEX"):
        assert sl.active_cfg(index, RUNNING, {}) == sl.symbol_cfg(index, RUNNING, {})
    assert not sl.allowed("RELIANCE") and sl.allowed("NIFTY") and sl.allowed("SENSEX")


def test_saving_the_alert_settings_keeps_every_kind():
    fields = main.NotifySettings.model_fields
    assert set(notify.KINDS) <= set(fields)                                     # a kind left out was reset to its default on every save
    assert {k: fields[k].default for k in notify.KINDS} == {k: notify.DEFAULTS[k] for k in notify.KINDS}
    assert main.NotifySettings(indicators=True, sector=False).model_dump()["indicators"] is True


def test_the_message_for_a_paper_trade_that_was_not_placed():
    t = {"entry_t": 1797482100, "dir": 1}                                                       # 10:05 IST
    text = sl.not_placed_text({"name": "VWAP SR S1", "und": "NIFTY"}, t, "SKIPPED", "Risk rule: one lot risks ₹1,865, over your ₹500 a trade (NIFTY22DEC2625550CE)")
    assert "PAPER TRADE NOT PLACED: VWAP SR S1" in text and "BUY CE · NIFTY · signal at 10:05" in text and "Skipped: Risk rule: one lot risks ₹1,865" in text
    assert "Failed: boom" in sl.not_placed_text({"name": "A", "und": "SENSEX"}, t, "FAILED", "boom")
