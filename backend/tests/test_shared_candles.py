import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import candle_cache as cc


def run(monkeypatch, fetched, calls, now=1_000_000_200.0):
    """calls: [(seconds after now, days)]; returns (what each got, how many broker calls were made)."""
    cc._cache.clear()
    cc._locks.clear()
    asked, clock = [], {"t": now}
    monkeypatch.setattr(cc.time, "time", lambda: clock["t"])
    monkeypatch.setattr(cc, "_GAP_S", 0)

    def fetch(sym, interval, days):
        asked.append((sym, interval, days))
        return fetched

    async def go():
        out = []
        for after, days in calls:
            clock["t"] = now + after
            out.append(await cc.recent(fetch, "^NSEI", "5m", days))
        return out

    return asyncio.run(go()), asked


def test_callers_share_one_fetch_and_each_gets_its_own_days(monkeypatch):
    now = 1_000_000_200.0
    old, new = {"t": now - 12 * 86400}, {"t": now - 86400}
    got, asked = run(monkeypatch, [old, new], [(0, 14), (10, 9), (20, 10)], now)
    assert got == [[old, new], [new], [new]] and asked == [("^NSEI", "5m", cc.DAYS)]


def test_a_fetch_is_not_reused_past_its_time_or_a_candle_close(monkeypatch):
    candles = [{"t": 1_000_000_000}]
    _, asked = run(monkeypatch, candles, [(0, 9), (cc.TTL_S, 9)])
    assert len(asked) == 2
    _, asked = run(monkeypatch, candles, [(0, 9), (10, 9)], now=1_000_000_495.0)      # the 5-minute candle closes in between
    assert len(asked) == 2


def test_a_failed_fetch_is_not_kept(monkeypatch):
    got, asked = run(monkeypatch, None, [(0, 9), (1, 9)])
    assert got == [[], []] and len(asked) == 2
