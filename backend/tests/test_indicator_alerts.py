"""Telegram alerts for the EMA 9/21, VWAP and CPR crossings."""
import asyncio
import datetime as dt

import autotrader
import indicator_alerts as ia
import notify

DAY1, DAY2 = dt.date(2026, 12, 14), dt.date(2026, 12, 15)


def ts(day, hh, mm):
    return int(dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=autotrader.IST).timestamp())


def candle(day, i, close):
    return {"t": ts(day, 9, 15) + i * 300, "o": close, "h": close + 0.5, "l": close - 0.5, "c": close, "v": 0}


def test_vwap_and_cpr_crossings_on_the_second_day():
    day1 = [candle(DAY1, i, 100 + (i % 3)) for i in range(10)]            # the previous session: its CPR is about 101
    day2 = [candle(DAY2, 0, 100), candle(DAY2, 1, 99), candle(DAY2, 2, 103), candle(DAY2, 3, 98)]
    found = [(f["kind"], f["dir"], f["t"]) for f in ia.crossings(day1 + day2) if f["t"] >= day2[0]["t"]]
    assert ("VWAP", 1, day2[2]["t"]) in found and ("VWAP", -1, day2[3]["t"]) in found
    assert any(k == "CPR" and d == 1 and t == day2[2]["t"] for k, d, t in found)
    assert all(f["t"] != day2[0]["t"] for f in ia.crossings(day1 + day2))     # nothing crosses on a session's first candle


def test_the_ema_crossing_waits_for_the_warm_up():
    flat_then_up = [candle(DAY1, i, 100) for i in range(30)] + [candle(DAY2, i, 100 + 4 * i) for i in range(1, 6)]
    assert [f for f in ia.crossings(flat_then_up) if f["kind"] == "EMA"] == []          # 9 and 21 never cross when they begin equal and only rise
    down_up = [candle(DAY1, i, 130 - i) for i in range(30)] + [candle(DAY2, i, 100 + 6 * i) for i in range(1, 12)]
    ema = [f for f in ia.crossings(down_up) if f["kind"] == "EMA"]
    assert len(ema) == 1 and ema[0]["dir"] == 1


def test_the_message_names_each_crossing_and_says_it_is_not_a_signal():
    text = ia.message("RELIANCE", [{"t": ts(DAY2, 10, 30), "kind": "EMA", "dir": 1, "close": 1250.5, "level": 1249.0},
                                   {"t": ts(DAY2, 10, 30), "kind": "VWAP", "dir": -1, "close": 1250.5, "level": 1252.0}])
    assert "RELIANCE" in text and "10:30" in text and "EMA 9 crossed above EMA 21" in text and "below the VWAP 1,252.00" in text
    assert "not a trade signal" in text and "Not SEBI registered" in text


def test_only_the_candle_that_just_closed_is_sent_once(monkeypatch):
    day1 = [candle(DAY1, i, 100 + (i % 3)) for i in range(10)]
    day2 = [candle(DAY2, 0, 100), candle(DAY2, 1, 99), candle(DAY2, 2, 103)]
    sent = []

    async def wanted(pool, kind):
        return True

    async def send(pool, kind, text, key=None):
        if key in {k for _, _, k in sent}:
            return False
        sent.append((kind, text, key))
        return True

    async def load(pool):
        return {"strategies": [], "symbols": {}}

    async def settings(pool):
        return {"universe": ["RELIANCE"]}

    async def candles(symbol, tf):
        return day1 + day2
    monkeypatch.setattr(notify, "wanted", wanted)
    monkeypatch.setattr(notify, "notify", send)
    monkeypatch.setattr(ia.sl, "load", load)
    monkeypatch.setattr(autotrader, "load_settings", settings)
    monkeypatch.setitem(ia.sl.hooks, "candles", candles)
    just_after = dt.datetime.fromtimestamp(day2[2]["t"] + 300 + 20, autotrader.IST)         # the candle closed 20 seconds ago
    assert {s for s, _ in asyncio.run(ia.alerts(None, just_after))} == {"NIFTY 50"}                  # the indices only: an individual stock gets no crossing alert
    assert [k for k, _, _ in sent] == ["indicators"] and "crossed above the VWAP" in sent[0][1]
    assert asyncio.run(ia.alerts(None, just_after)) == []                                    # the same candle again: already sent
    later = dt.datetime.fromtimestamp(day2[2]["t"] + 300 + 600, autotrader.IST)
    assert asyncio.run(ia.alerts(None, later)) == []                                         # ten minutes later it is stale


def test_the_alert_kind_exists_and_is_off_until_ticked():
    assert ia.KIND in notify.KINDS and notify.DEFAULTS[ia.KIND] is False
