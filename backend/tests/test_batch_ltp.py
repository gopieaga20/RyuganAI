"""One batched Angel call prices many symbols (angel_broker.get_ltps), shared through main._batch_ltp."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import angel_broker as ab
import main

PE, CE = "NIFTY15DEC2626000PE", "NIFTY15DEC2626000CE"


@pytest.fixture
def angel(monkeypatch):
    calls = []

    def call(method, **kw):
        calls.append((method, kw))
        fetched = [{"exchange": e, "symbolToken": t, "ltp": 100.0 + int(t) % 1000 / 100} for e, ids in kw["exchangeTokens"].items() for t in ids if t != "999"]
        return {"status": True, "data": {"fetched": fetched}}
    monkeypatch.setattr(ab, "get_angel_client", lambda force=False: object())
    monkeypatch.setattr(ab, "_is_loaded", True)
    monkeypatch.setattr(ab, "MD_GAP_S", 0)
    monkeypatch.setattr(ab, "call_angel", call)
    monkeypatch.setattr(ab, "_master_lookup", {PE: {"exch": "NFO", "token": "52819"}, CE: {"exch": "NFO", "token": "52818"}, "GONE": {"exch": "NFO", "token": "999"}})
    return calls


def test_many_symbols_cost_one_call(angel):
    got = ab.get_ltps([PE, CE, "^NSEI", PE, "NOSUCHCONTRACT"])
    assert set(got) == {PE, CE, "^NSEI"}                        # an unknown contract is left out, a repeat is asked once
    assert [c[0] for c in angel] == ["getMarketData"]           # the options and the index share one call
    assert sorted(angel[0][1]["exchangeTokens"]["NFO"]) == ["52818", "52819"] and "NSE" in angel[0][1]["exchangeTokens"]


def test_no_session_or_nothing_asked_makes_no_call(angel, monkeypatch):
    assert ab.get_ltps([]) == {} and angel == []
    monkeypatch.setattr(ab, "get_angel_client", lambda force=False: None)
    assert ab.get_ltps([PE]) == {} and angel == []


def test_a_symbol_angel_cannot_price_falls_back_and_a_fresh_price_is_reused(monkeypatch):
    asked = {"angel": 0, "single": []}

    def get_ltps(symbols):
        asked["angel"] += 1
        return {s: 150.0 for s in symbols if s == PE}

    async def single(sym):
        asked["single"].append(sym)
        return 7.0
    monkeypatch.setattr(main._angel_broker, "get_ltps", get_ltps)
    monkeypatch.setattr(main, "_fetch_ltp", single)
    monkeypatch.setattr(main, "_ltp_cache", {})
    assert asyncio.run(main._batch_ltp([PE, "TCS"])) == {PE: 150.0, "TCS": 7.0}
    assert asked["single"] == ["TCS"]                           # only the one Angel could not price
    assert asyncio.run(main._batch_ltp([PE, "TCS"])) == {PE: 150.0, "TCS": 7.0} and asked["angel"] == 1       # reused within 1.5 s
