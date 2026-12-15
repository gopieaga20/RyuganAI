"""One broker fetch of recent candles for everything that asks: alerts, strategies, scanner and charts. Angel refuses callers who ask too often, and a refused
fetch waits up to a minute, by which time a signal is too old to send."""
import asyncio
import contextlib
import time

TTL_S = 45                 # a fetch is reused this long, and never past the close of a candle
DAYS = 15                  # short histories are all fetched this long, so callers asking for 9, 10 or 14 days share one call
_GAP_S = 0.35

_cache: dict = {}          # (price symbol, interval) -> (time fetched, candles)
_locks: dict = {}          # one fetch per key at a time: the others wait for it instead of asking again
_gate = asyncio.Semaphore(2)


async def recent(fetch, price_sym: str, interval: str, days: int) -> list:
    """The last `days` (at most DAYS) of 1, 3 or 5-minute candles. fetch(price_sym, interval, days) is the blocking broker call. A failed fetch is not kept."""
    key, bar = (price_sym, interval), int(interval[:-1]) * 60
    async with _locks.setdefault(key, asyncio.Lock()):
        hit = _cache.get(key)
        now = time.time()
        if not hit or now - hit[0] >= TTL_S or int(now // bar) != int(hit[0] // bar):
            gate = contextlib.nullcontext() if price_sym.startswith("^") else _gate      # an index never waits behind the stocks
            async with gate:
                candles = await asyncio.to_thread(fetch, price_sym, interval, DAYS) or []
                await asyncio.sleep(_GAP_S)
            if not candles:
                return []
            hit = _cache[key] = (now, candles)
    since = now - days * 86400
    return [c for c in hit[1] if c["t"] >= since]
