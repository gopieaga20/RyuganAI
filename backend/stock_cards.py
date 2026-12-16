"""What the Dashboard's stock cards show on top of the price: today's 5-minute candles, the pivot levels, a zone and whether five simple checks lean
bullish or bearish. Arithmetic on the candles, not a prediction.

Built for the Nifty 50 index (Angel candles) and its 50 stocks (Upstox candles; without the Upstox token only the index has a card of this kind, as 50
stocks would use up Angel's allowance).

Building all of them takes the better part of a minute, so nobody waits for it: each card is shown as soon as it is ready, the set is built when the server
starts and kept fresh in market hours, and the last one is saved so a restart does not empty the Dashboard."""
import asyncio
import datetime as dt
import json
import time
from typing import Optional

from fastapi import APIRouter

import auth
import autotrader
import candle_source
import nifty50
import premarket

router = APIRouter(prefix="/api/market")
CACHE_S = 300
RETRY_S = 30                               # sooner when the index's card could not be built (Angel is often not signed in yet at start)
SAVED = "stock_cards"
BARS = 75                                  # one session of 5-minute candles
hooks: dict = {"candles": None, "history": None}          # main.py: (price_sym, interval, days) -> candles
_cache: dict = {"at": 0.0, "data": {}}
_task: Optional[asyncio.Task] = None


def _day(c: dict) -> dt.date:
    return dt.datetime.fromtimestamp(c["t"], autotrader.IST).date()


def _ema(values: list, n: int) -> float:
    k, out = 2 / (n + 1), values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def analyse(candles: list, levels: dict) -> Optional[dict]:
    """candles: 5-minute, oldest first, the last day being the one shown. levels: the pivots from the session before it (premarket.day_levels)."""
    if not candles or not levels:
        return None
    day = _day(candles[-1])
    today = [c for c in candles if _day(c) == day][-BARS:]
    vwap, pv, vol = [], 0.0, 0.0
    for c in today:
        typical, v = (c["h"] + c["l"] + c["c"]) / 3, c.get("v") or 1
        pv, vol = pv + typical * v, vol + v
        vwap.append(pv / vol)
    closes = [c["c"] for c in candles]
    price, fast, slow = closes[-1], _ema(closes, 9), _ema(closes, 21)
    mid = (max(c["h"] for c in today) + min(c["l"] for c in today)) / 2
    up = sum((price > levels["c"], price > vwap[-1], fast > slow, price > levels["P"], price >= mid))
    bull = up >= 3
    p, h, l = levels["P"], levels["h"], levels["l"]
    ladder = sorted([l - 2 * (h - p), levels["S2"], levels["S1"], p, levels["R1"], levels["R2"], h + 2 * (p - l)])
    below, above = [x for x in ladder if x < price], [x for x in ladder if x > price]
    behind, ahead = (below[::-1], above) if bull else (above, below[::-1])              # nearest first
    stop, target = behind[0] if behind else None, ahead[:2][-1] if ahead else None
    risk = abs(price - stop) if stop is not None else 0
    return {"bias": "BULLISH" if bull else "BEARISH", "agree": up if bull else 5 - up, "date": day.isoformat(),
            "S1": round(levels["S1"], 2), "S2": round(levels["S2"], 2), "R1": round(levels["R1"], 2), "R2": round(levels["R2"], 2),
            "zone": [round(x, 2) for x in sorted((vwap[-1], slow))],
            "stop": None if stop is None else round(stop, 2), "target": None if target is None else round(target, 2),
            "risk_pct": round(risk / price * 100, 2) if risk else None,
            "rr": round(abs(target - price) / risk, 1) if risk and target is not None else None,
            "candles": [[c["o"], c["h"], c["l"], c["c"]] for c in today], "vwap": [round(v, 2) for v in vwap]}


async def _one(symbol: str, price_sym: str) -> Optional[dict]:
    try:
        candles = await hooks["candles"](price_sym, "5m", 7)
        if not candles:
            return None
        return analyse(candles, await premarket.day_levels(price_sym, _day(candles[-1]), hooks["history"]))
    except Exception as e:
        print(f"[WARN] stock card {symbol}: {e}")
        return None


async def build() -> None:
    wanted = list(nifty50.INDEX.items())
    if candle_source.token():
        wanted += [(s, f"{s}.NS") for s in nifty50.STOCKS]
    built = set()

    async def one(symbol: str, price_sym: str) -> None:
        card = await _one(symbol, price_sym)
        if card:                                                  # shown at once; one that failed keeps what it had
            built.add(symbol)
            _cache["data"] = {**_cache["data"], symbol: card}

    await asyncio.gather(*(one(s, price_sym) for s, price_sym in wanted))
    _cache["at"] = time.time() if "NIFTY 50" in built else time.time() - CACHE_S + RETRY_S


def refresh() -> None:
    """Start a build unless the set is fresh or one is running."""
    global _task
    if hooks["candles"] and time.time() - _cache["at"] >= CACHE_S and (_task is None or _task.done()):
        _task = asyncio.create_task(build())


async def loop(pool) -> None:
    """The saved set, then a build at start and every CACHE_S while the market is open."""
    try:
        _cache["data"] = _cache["data"] or json.loads(await auth.get_setting(pool, SAVED, "") or "{}")
    except Exception as e:
        print(f"[WARN] saved stock cards not read: {e}")
    await asyncio.sleep(10)                                       # let the broker logins go first
    saved_at, first = 0.0, True
    while True:
        try:
            now = autotrader.now_ist()
            if first or autotrader.market_open(now):
                refresh()
                first = False
            if _task and _task.done() and _cache["at"] > saved_at and _cache["data"]:
                await auth.set_setting(pool, SAVED, json.dumps(_cache["data"]))
                saved_at = _cache["at"]
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] stock cards: {e}")
        await asyncio.sleep(20)


@router.get("/signals")
async def signals():
    """What is ready now; an old or missing set is rebuilt in the background ("loading")."""
    refresh()
    return {"stocks": _cache["data"], "loading": bool(_task and not _task.done())}
