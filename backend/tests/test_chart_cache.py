"""Option chart candles are remembered: shown at once when seen before, one broker request at a time, never lost to a refusal."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main


def test_chart_candles_are_shared_reused_and_kept_when_the_broker_refuses(monkeypatch):
    calls, answer = [], [[{"t": 1}], [{"t": 2}], None]

    def history(symbol, interval, days):
        calls.append(symbol)
        return answer[len(calls) - 1]
    monkeypatch.setattr(main, "get_angel_historical", history)
    monkeypatch.setattr(main, "_chart_store", {})
    monkeypatch.setattr(main, "_chart_fetching", {})

    def age(seconds):
        key, (at, candles) = next(iter(main._chart_store.items()))
        main._chart_store[key] = (at - seconds, candles)

    async def go():
        ask = lambda: main._chart_candles("X", "5m", 7)
        assert await asyncio.gather(ask(), ask()) == [[{"t": 1}]] * 2 and len(calls) == 1      # one request for both
        assert await ask() == [{"t": 1}] and len(calls) == 1                                   # still fresh
        age(60)
        assert await ask() == [{"t": 1}]                                                       # shown at once ...
        await asyncio.gather(*main._chart_fetching.values())
        assert await ask() == [{"t": 2}] and len(calls) == 2                                   # ... and refreshed behind
        age(3600)
        assert await ask() == [{"t": 2}] and len(calls) == 3                                   # refused: the old candles
    asyncio.run(go())
