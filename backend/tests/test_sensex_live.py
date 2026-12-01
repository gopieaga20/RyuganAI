"""Sensex comes from Angel's live BSE feed (Yahoo's BSE data is about 15 minutes late)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import angel_broker as ab


def test_sensex_quote_uses_the_bse_index_token(monkeypatch):
    seen = []
    monkeypatch.setattr(ab, "get_angel_client", lambda: object())
    monkeypatch.setattr(ab, "_is_loaded", True)
    monkeypatch.setattr(ab, "_master_lookup", {})                  # BSE is never in the NSE/NFO lookup

    def fake(method, **kw):
        seen.append(kw)
        return {"status": True, "data": {"ltp": 84455.12, "close": 85021.02}}
    monkeypatch.setattr(ab, "call_angel", fake)
    q = ab.get_quote("^BSESN")
    assert seen == [{"exchange": "BSE", "tradingsymbol": "SENSEX", "symboltoken": "99919000"}]
    m = q["chart"]["result"][0]["meta"]
    assert m["regularMarketPrice"] == 84455.12 and m["chartPreviousClose"] == 85021.02
    seen.clear()
    ab.get_quote("^NSEI")
    assert seen[0]["exchange"] == "NSE" and seen[0]["symboltoken"] == "99926000"


def test_index_chart_payload_uses_the_previous_session_close():
    import main
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    t = lambda d, h, m: int(dt.datetime(2026, 11, d, h, m, tzinfo=ist).timestamp())
    cs = [{"t": t(27, 15, 15), "o": 1, "h": 1, "l": 1, "c": 100.0, "v": 0}, {"t": t(30, 15, 15), "o": 1, "h": 1, "l": 1, "c": 110.0, "v": 0},
          {"t": t(30, 9, 15) + 86400, "o": 1, "h": 1, "l": 1, "c": 105.0, "v": 0}]
    j = main.index_chart_payload("^BSESN", cs)
    m = j["chart"]["result"][0]["meta"]
    assert m["regularMarketPrice"] == 105.0 and m["chartPreviousClose"] == 110.0
    assert len(j["chart"]["result"][0]["timestamp"]) == 3
    assert main.index_chart_payload("^BSESN", []) is None


def test_history_window_ends_at_india_time_even_on_a_utc_server(monkeypatch):
    windows = []
    monkeypatch.setattr(ab, "get_angel_client", lambda: object())
    monkeypatch.setattr(ab, "_is_loaded", True)
    monkeypatch.setattr(ab, "_fetch_window", lambda client, info, iv, start, end: (windows.append(end) or [], None))
    ab.get_historical("^BSESN", "15m", 2)
    ist_now = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).replace(tzinfo=None)
    assert abs((windows[0] - ist_now).total_seconds()) < 60
