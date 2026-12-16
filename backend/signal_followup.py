"""Follow-up of the signals sent to Telegram: did each one reach its target or its stop-loss?

Every signal alert that is sent (the VWAP + S/R signals, the approved strategy's, the scanner's strong calls) is registered here with its entry, stop and
target on the underlying. A check every minute reads the 1-minute candles since the entry and, the moment one is reached, sends "TARGET HIT" or
"STOP-LOSS HIT". After the 15:15 square-off time a closing summary lists every signal of the day: target hit, stop hit, or still pending (neither level
reached). A signal only; nothing here places an order.

Same candle touches both levels: counted as the stop (the pessimistic reading, as in the outcome log and the backtests).
Scanner calls carry no stop or target of their own, so they are scored like the outcome log does: 1 ATR for and 1 ATR against.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import Awaitable, Callable, Optional

import autotrader
import research
import notify

KIND = "results"
SQUAREOFF = 15 * 60 + 15
FIRST_MIN, LAST_MIN = 9 * 60 + 15, 15 * 60 + 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_watch (
    id        SERIAL PRIMARY KEY,
    key       TEXT UNIQUE NOT NULL,
    day       DATE NOT NULL,
    source    TEXT NOT NULL,
    symbol    TEXT NOT NULL,
    dir       INTEGER NOT NULL,
    entry     NUMERIC(14, 2) NOT NULL,
    stop      NUMERIC(14, 2) NOT NULL,
    target    NUMERIC(14, 2) NOT NULL,
    entry_t   BIGINT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'PENDING',
    hit_t     BIGINT,
    hit_price NUMERIC(14, 2),
    notified  BOOLEAN NOT NULL DEFAULT FALSE
)
"""
hooks: dict = {"candles": None}          # symbol -> 1-minute candles [{t, o, h, l, c}]


def levels_from_atr(price: float, d: int, atr: float) -> Optional[tuple]:
    """(stop, target) 1 ATR against / for the call, or None without a usable ATR."""
    if not price or not atr or atr <= 0 or not d:
        return None
    return round(price - d * atr, 2), round(price + d * atr, 2)


def evaluate(candles: list, d: int, stop: float, target: float, entry_t: int, until: Optional[int] = None) -> Optional[dict]:
    """The first candle from the entry on that reached the stop or the target: {status: TARGET | STOP, t, price}, or None (still pending).
    `until`: no candle starting after this time counts (the 15:15 square-off)."""
    for c in candles:
        if c["t"] < entry_t or (until is not None and c["t"] > until):
            continue
        hit_stop = c["l"] <= stop if d > 0 else c["h"] >= stop
        hit_target = c["h"] >= target if d > 0 else c["l"] <= target
        if hit_stop:                                          # both in one candle: the stop
            return {"status": "STOP", "t": c["t"], "price": stop}
        if hit_target:
            return {"status": "TARGET", "t": c["t"], "price": target}
    return None


def _hm(ts) -> str:
    return dt.datetime.fromtimestamp(ts, autotrader.IST).strftime("%H:%M")


def _side(r: dict) -> str:
    return "CE" if r["dir"] > 0 else "PE"


def result_text(r: dict) -> str:
    """The message for one signal that reached its target or its stop. `r`: a signal_watch row with status, hit_t."""
    hit = r["status"] == "TARGET"
    pts = abs(float(r["target"]) - float(r["entry"])) if hit else -abs(float(r["entry"]) - float(r["stop"]))
    return "\n".join([f"SIGNAL RESULT: {'TARGET HIT' if hit else 'STOP-LOSS HIT'}",
                      f"BUY {_side(r)} · {r['symbol']} ({r['source']})",
                      f"Entry {float(r['entry']):,.2f} at {_hm(r['entry_t'])} → {'target' if hit else 'stop'} {float(r['hit_price']):,.2f} at {_hm(r['hit_t'])} ({pts:+,.1f} points)",
                      "A signal only, not a recommendation. Nothing was ordered."])


def summary_text(rows: list, day: dt.date) -> str:
    """The closing summary of the day's signals: targets, stops and the ones still pending."""
    hit = [r for r in rows if r["status"] == "TARGET"]
    stopped = [r for r in rows if r["status"] == "STOP"]
    pending = [r for r in rows if r["status"] == "PENDING"]
    lines = [f"SIGNALS TODAY ({day.strftime('%d %b')}): {len(rows)} sent · {len(hit)} target hit · {len(stopped)} stop-loss hit · {len(pending)} pending"]
    for r in rows:
        base = f"BUY {_side(r)} {r['symbol']} {float(r['entry']):,.2f} at {_hm(r['entry_t'])}"
        if r["status"] == "TARGET":
            lines.append(f"✅ {base} → target {float(r['hit_price']):,.2f} at {_hm(r['hit_t'])}")
        elif r["status"] == "STOP":
            lines.append(f"❌ {base} → stop {float(r['hit_price']):,.2f} at {_hm(r['hit_t'])}")
        else:
            lines.append(f"⏳ {base} · neither reached (stop {float(r['stop']):,.2f}, target {float(r['target']):,.2f})")
    lines.append("Pending = neither level was reached by the 15:15 square-off.")
    return "\n".join(lines)


def split(text: str, limit: int = 3800) -> list:
    """`text` as parts of at most `limit` characters, cut between lines."""
    parts = [""]
    for line in text.split("\n"):
        if parts[-1] and len(parts[-1]) + len(line) + 1 > limit:
            parts.append(line)
        else:
            parts[-1] = f"{parts[-1]}\n{line}" if parts[-1] else line
    return parts


async def ensure_schema(pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(SCHEMA)


async def register(pool, key: str, source: str, symbol: str, d: int, entry: float, stop: float, target: Optional[float], entry_t: int) -> None:
    """Start following one signal that was sent. Sending it again (same key) changes nothing. Never raises."""
    if target is None or not entry or not d:
        return
    try:
        day = dt.datetime.fromtimestamp(entry_t, autotrader.IST).date()
        async with pool.acquire() as conn:
            await conn.execute(
                """INSERT INTO signal_watch (key, day, source, symbol, dir, entry, stop, target, entry_t)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) ON CONFLICT (key) DO NOTHING""",
                key, day, source, symbol, d, entry, stop, target, int(entry_t))
    except Exception as e:
        print(f"[WARN] signal follow-up not registered: {e}")


async def check(pool, now: Optional[dt.datetime] = None) -> list:
    """Look at today's pending signals once; send and record each one that reached its target or stop. Returns the rows that resolved."""
    now = now or autotrader.now_ist()
    async with pool.acquire() as conn:
        rows = [dict(r) for r in await conn.fetch("SELECT * FROM signal_watch WHERE day = $1 AND status = 'PENDING' ORDER BY id", now.date())]
    until = dt.datetime.combine(now.date(), dt.time(SQUAREOFF // 60, SQUAREOFF % 60), autotrader.IST).timestamp()
    cache: dict = {}
    done = []
    for r in rows:
        try:
            if r["symbol"] not in cache:
                cache[r["symbol"]] = await hooks["candles"](r["symbol"]) or []
            res = evaluate(cache[r["symbol"]], r["dir"], float(r["stop"]), float(r["target"]), int(r["entry_t"]), until)
        except Exception as e:
            print(f"[WARN] signal follow-up {r['symbol']}: {e}")
            continue
        if not res:
            continue
        r.update(status=res["status"], hit_t=res["t"], hit_price=res["price"])
        async with pool.acquire() as conn:
            await conn.execute("UPDATE signal_watch SET status = $2, hit_t = $3, hit_price = $4 WHERE id = $1 AND status = 'PENDING'", r["id"], res["status"], res["t"], res["price"])
        await research.watched_result(pool, r["key"], res["status"], res["price"], res["t"])
        if await notify.notify(pool, KIND, result_text(r), key=f"result:{r['key']}"):
            async with pool.acquire() as conn:
                await conn.execute("UPDATE signal_watch SET notified = TRUE WHERE id = $1", r["id"])
        done.append(r)
    return done


async def loop(pool) -> None:
    """Every minute while the market is open."""
    await ensure_schema(pool)
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time(), every=60, settle=20))
            now = autotrader.now_ist()
            minute = now.hour * 60 + now.minute
            if now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN:
                continue
            await check(pool, now)                          # recorded even when the result messages are switched off
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] signal follow-up: {e}")


async def daily(pool, day: Optional[dt.date] = None) -> str:
    """The closing summary (a daily job, 15:25 on): one message listing every signal of the day. Nothing to say on a day without signals."""
    import daily_jobs
    day = day or autotrader.now_ist().date()
    if not await notify.wanted(pool, KIND):
        return daily_jobs.OFF
    await check(pool)                                       # one last look, so the summary is right
    async with pool.acquire() as conn:
        rows = [dict(r) for r in await conn.fetch("SELECT * FROM signal_watch WHERE day = $1 ORDER BY entry_t, id", day)]
    if not rows:
        return "no signals were sent today, so no summary"
    result = daily_jobs.SENT
    for part in split(summary_text(rows, day)):                 # a busy day is longer than one Telegram message
        result = await notify.report(pool, KIND, part)
        if result != daily_jobs.SENT:
            break
    return result


async def summary_loop(pool) -> None:
    import daily_jobs
    await daily_jobs.loop(pool, "signal_summary", lambda day: daily(pool, day))
