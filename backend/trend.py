"""Daily trend of the ten Nifty heavyweights the owner follows: a pre-market report at 09:00 IST and a check 30 minutes after the open (09:45).

Pre-market (daily candles, completed sessions only):  Up = close > 20-day EMA > 50-day EMA, Down = the mirror, otherwise Sideways.
After the open (5-minute candles of today):           Up = price above both the day's VWAP and today's open, Down = below both, otherwise Sideways.
Overall lean = the index-weight-weighted balance of Up and Down. It describes what these stocks are doing; it does not predict the Nifty.

The helpers are pure; `collect()` does the I/O (Angel candles). Every stock is optional: one that fails prints n/a.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

import autotrader
import daily_jobs
import notify
import premarket

router = APIRouter(prefix="/api/trend")

# Approximate Nifty 50 weights in %. NSE revises them every month: they only decide how much each stock counts in the overall lean.
STOCKS = {"HDFCBANK": 13.0, "ICICIBANK": 8.5, "RELIANCE": 8.5, "INFY": 5.0, "BHARTIARTL": 4.5, "LT": 4.0, "SBIN": 3.5, "AXISBANK": 3.0,
          "KOTAKBANK": 2.7, "M&M": 2.5}
INDEX = "^NSEI"
PRE_TIME, OPEN_TIME = (9, 0), (9, 45)
FLAG_NIFTY_PCT, FLAG_AGAINST, FLAG_POINTS = 0.1, 6, 20       # when to warn that the Nifty and the heavyweights disagree
LEAN = 0.25                 # the weighted balance (-1..+1) beyond which the lean is called Bullish / Bearish
MIN_COVER = 0.5             # share of the listed weight that must have data before a lean is given
CALL_GAP = 1.2              # seconds between Angel calls
CACHE_S = 60
_cache: dict = {}
_lock = asyncio.Lock()


# ───────────── pure helpers ─────────────
def ist(ts: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(ts, autotrader.IST)


def ema(values: list, n: int) -> float:
    k, e = 2 / (n + 1), values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def daily_trend(candles: list, today: dt.date) -> Optional[dict]:
    """candles [{t (s), o,h,l,c,v}] daily, oldest first. Only sessions before `today` count."""
    cs = [c for c in candles or [] if ist(c["t"]).date() < today]
    if len(cs) < 50:
        return None
    closes = [c["c"] for c in cs]
    last, e20, e50 = closes[-1], ema(closes, 20), ema(closes, 50)
    trend = "Up" if last > e20 > e50 else "Down" if last < e20 < e50 else "Sideways"
    return {"trend": trend, "price": last, "change": (last / closes[-2] - 1) * 100, "week": (last / closes[-6] - 1) * 100,
            "high": cs[-1]["h"], "low": cs[-1]["l"], "asof": ist(cs[-1]["t"]).date().isoformat()}


def open_trend(candles: list, today: dt.date, cutoff_min: Optional[int] = None) -> Optional[dict]:
    """candles 5-minute, oldest first, including earlier days (for the previous close). `cutoff_min`: only candles that END by this IST minute of the day."""
    todays, prev_close = [], None
    for c in candles or []:
        t = ist(c["t"])
        if t.date() < today:
            prev_close = c["c"]
        elif t.date() == today and (cutoff_min is None or t.hour * 60 + t.minute + 5 <= cutoff_min):
            todays.append(c)
    if not todays or prev_close is None:
        return None
    pv = vol = 0.0
    for c in todays:
        w = c.get("v") or 1
        pv += (c["h"] + c["l"] + c["c"]) / 3 * w
        vol += w
    vwap, day_open, price = pv / vol, todays[0]["o"], todays[-1]["c"]
    trend = "Up" if price > vwap and price > day_open else "Down" if price < vwap and price < day_open else "Sideways"
    end = ist(todays[-1]["t"]) + dt.timedelta(minutes=5)
    return {"trend": trend, "price": price, "change": (price / prev_close - 1) * 100, "gap": (day_open / prev_close - 1) * 100,
            "from_open": (price / day_open - 1) * 100, "vwap": vwap, "prev_close": prev_close,
            "high": max(c["h"] for c in todays), "low": min(c["l"] for c in todays), "asof": end.strftime("%H:%M")}


def overall(rows: list) -> dict:
    """rows [{symbol, weight, data|None}] -> counts, weighted balance and the lean."""
    total = sum(r["weight"] for r in rows) or 1
    have = [r for r in rows if r["data"]]
    covered = sum(r["weight"] for r in have)
    counts = {k: sum(1 for r in have if r["data"]["trend"] == k) for k in ("Up", "Down", "Sideways")}
    score = sum(r["weight"] * (1 if r["data"]["trend"] == "Up" else -1 if r["data"]["trend"] == "Down" else 0) for r in have) / (covered or 1)
    if covered / total < MIN_COVER:
        lean = "Not enough data"
    else:
        lean = "Bullish" if score >= LEAN else "Bearish" if score <= -LEAN else "Mixed"
    return {"counts": counts, "score": round(score, 2), "lean": lean, "missing": [r["symbol"] for r in rows if not r["data"]]}


def points_from(rows: list, nifty_prev: Optional[float]) -> Optional[float]:
    """Rough Nifty points these stocks added today: weight x change x the index's previous close."""
    if not nifty_prev:
        return None
    return sum(r["weight"] / 100 * r["data"]["change"] / 100 * nifty_prev for r in rows if r["data"])


def add_points(rows: list, nifty_prev: Optional[float]) -> list:
    """Each row gets 'points' (None without data), and the list is ordered by who moved the Nifty most, rows without data last."""
    for r in rows:
        p = points_from([r], nifty_prev) if r["data"] else None
        r["points"] = None if p is None else round(p, 1)
    return sorted(rows, key=lambda r: -1 if r["points"] is None else abs(r["points"]), reverse=True)


def disagreement(rows: list, nifty: Optional[dict], points: Optional[float]) -> Optional[str]:
    """A warning when the Nifty and its heavyweights point different ways: most of them moved against it, or together they pulled the other way."""
    if not nifty or abs(nifty["change"]) < FLAG_NIFTY_PCT:
        return None
    up = nifty["change"] > 0
    have = [r for r in rows if r["data"]]
    against = sum(1 for r in have if (r["data"]["change"] < 0 if up else r["data"]["change"] > 0))
    word, other = ("up", "down") if up else ("down", "up")
    if against >= FLAG_AGAINST:
        return f"Nifty is {word} but {against} of {len(have)} heavyweights are {other}."
    if points is not None and abs(points) >= FLAG_POINTS and (points < 0) == up:
        return f"Nifty is {word} but these stocks together pulled it {other} by about {abs(points):.0f} points."
    return None


def build_report(d: dict) -> str:
    pre = d["mode"] == "daily"
    o = d["overall"]
    L = [("PRE-MARKET TREND" if pre else "30 MINUTES AFTER OPEN" if d.get("cutoff") else "LIVE TREND") + f" · {d['date']:%a %d %b}",
         f"Nifty heavyweights lean: {o['lean'].upper()}  ({o['counts']['Up']} up, {o['counts']['Down']} down, {o['counts']['Sideways']} sideways)"]
    n = d.get("nifty")
    if n:
        L.append(f"Nifty 50 {n['price']:,.2f} ({n['change']:+.2f}%) · {n['trend']}")
    if not pre and d.get("points") is not None:
        L.append(f"These stocks moved Nifty by about {d['points']:+.0f} points")
    if d.get("flag"):
        L.append(f"⚠ {d['flag']}")
    L.append("")
    if not pre:
        L.append("Biggest movers of the Nifty first:")
    mark = {"Up": "▲", "Down": "▼", "Sideways": "▬"}
    for r in d["rows"]:
        x = r["data"]
        if not x:
            L.append(f"? {r['symbol']}: n/a")
        elif pre:
            L.append(f"{mark[x['trend']]} {r['symbol']} {x['price']:,.2f} · day {x['change']:+.2f}% · week {x['week']:+.2f}%")
        else:
            pts = f"{r['points']:+.0f} pts · " if r.get("points") is not None else ""
            L.append(f"{mark[x['trend']]} {r['symbol']} {pts}{x['price']:,.2f} ({x['change']:+.2f}%) · {'above' if x['price'] >= x['vwap'] else 'below'} VWAP")
    L += ["", ("Based on completed daily candles: Up = above the 20 and 50 day averages." if pre else
              f"Data to {d['asof']}: Up = above today's open and VWAP." if d.get("asof") else "No trading data for today yet."),
          "Information only, not a recommendation."]
    return "\n".join(L)


# ───────────── I/O ─────────────
def _angel_symbol(sym: str) -> str:
    return sym if sym.startswith("^") else sym + ".NS"


async def collect(mode: str = "daily", cutoff_min: Optional[int] = None, now: Optional[dt.datetime] = None, fetch=None) -> dict:
    """mode 'daily' (pre-market view) or 'intraday' (today so far; `cutoff_min` freezes it at that IST minute)."""
    if fetch is None:
        import angel_broker
        fetch = angel_broker.get_historical
    now = now or autotrader.now_ist()
    today = now.date()
    interval, days = ("1d", 150) if mode == "daily" else ("5m", 7)

    async def one(sym: str):
        try:
            cs = await asyncio.to_thread(fetch, _angel_symbol(sym), interval, days)
            return daily_trend(cs, today) if mode == "daily" else open_trend(cs, today, cutoff_min)
        except Exception as e:
            print(f"[WARN] trend {sym}: {e}")
            return None

    results = []
    for k, sym in enumerate([INDEX, *STOCKS]):
        if k and CALL_GAP:
            await asyncio.sleep(CALL_GAP)
        results.append(await one(sym))
    nifty = results[0]
    rows = [{"symbol": s, "weight": w, "data": results[i + 1]} for i, (s, w) in enumerate(STOCKS.items())]
    asof = next((r["data"]["asof"] for r in rows if r["data"]), None)
    points = flag = None
    summary = overall(rows)
    if mode == "intraday":
        prev = nifty and nifty.get("prev_close")
        points = points_from(rows, prev)
        flag = disagreement(rows, nifty, points)
        rows = add_points(rows, prev)
    return {"mode": mode, "date": today, "cutoff": cutoff_min, "asof": asof, "nifty": nifty, "rows": rows, "overall": summary, "points": points, "flag": flag}


async def snapshot(mode: str) -> dict:
    """Cached for a minute so a page refresh does not hit Angel again; a result with no data is not cached."""
    async with _lock:
        hit = _cache.get(mode)
        if hit and time.time() - hit[0] < CACHE_S:
            return hit[1]
        d = await collect(mode)
        if any(r["data"] for r in d["rows"]):
            _cache[mode] = (time.time(), d)
        return d


def next_run(now_ist: dt.datetime) -> tuple:
    """(seconds to wait, 'pre' | 'open') for the next weekday 09:00 or 09:45."""
    a = premarket.seconds_to_next(now_ist, *PRE_TIME)
    b = premarket.seconds_to_next(now_ist, *OPEN_TIME)
    return (a, "pre") if a <= b else (b, "open")


async def send(pool, kind: str, today: dt.date) -> bool:
    d = await (collect("daily") if kind == "pre" else collect("intraday", cutoff_min=OPEN_TIME[0] * 60 + OPEN_TIME[1]))
    if not any(r["data"] for r in d["rows"]):
        print(f"[WARN] trend report ({kind}): no data, not sent")
        return False
    return await notify.notify(pool, "trend", build_report(d), key=f"trend:{kind}:{today.isoformat()}")


async def daily(pool, kind: str, today: dt.date) -> str:
    """Today's report of one kind ("pre" | "open"): what happened, for daily_jobs."""
    if not await notify.wanted(pool, "trend"):
        return daily_jobs.OFF
    ok, _ = await premarket.should_send(today)                    # skips weekends and NSE holidays
    if not ok:
        return daily_jobs.HOLIDAY
    d = await (collect("daily") if kind == "pre" else collect("intraday", cutoff_min=OPEN_TIME[0] * 60 + OPEN_TIME[1]))
    if not any(r["data"] for r in d["rows"]):
        return "failed: no market data"
    return await notify.report(pool, "trend", build_report(d))


async def trend_loop(pool) -> None:
    """09:00 and 09:45 IST on trading days (later the same morning if the app was not running then)."""
    await asyncio.gather(daily_jobs.loop(pool, "trend_pre", lambda today: daily(pool, "pre", today)),
                         daily_jobs.loop(pool, "trend_open", lambda today: daily(pool, "open", today)))


# ───────────── endpoints ─────────────
def _json(d: dict) -> dict:
    return {**d, "date": d["date"].isoformat(), "text": build_report(d)}


def _mode(mode: str) -> str:
    if mode not in ("daily", "intraday"):
        raise HTTPException(status_code=400, detail="mode must be 'daily' or 'intraday'.")
    return mode


@router.get("")
async def get_trend(mode: str = "daily"):
    return _json(await snapshot(_mode(mode)))


@router.post("/send")
async def send_now(request: Request, mode: str = "daily"):
    """Send the report to Telegram now (respects the alert switches)."""
    if not notify.configured():
        raise HTTPException(status_code=400, detail="Telegram is not set up on the server (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID).")
    d = await snapshot(_mode(mode))
    if not any(r["data"] for r in d["rows"]):
        raise HTTPException(status_code=503, detail="No market data right now.")
    if not await notify.notify(request.app.state.pool, "trend", build_report(d)):
        raise HTTPException(status_code=400, detail="Not sent: switch on Telegram alerts and the trend reports in Paper > Alerts, and save.")
    return {"sent": True}
