"""Once-a-day jobs (the Telegram reports and the nightly screener) that survive a restart.

Each job is due on weekdays from its time until a latest time: an app that was down or restarting at the exact minute still runs it, a failure is
tried again, and the outcome is kept in app_settings (and printed to the server log) so a missing message can be explained.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Awaitable, Callable, Optional

import auth
import autotrader

SENT = "sent"
OFF = "not sent: Telegram alerts or this message are switched off"
HOLIDAY = "not sent: market holiday"
KEY = "daily."
RETRY_S = 300
CHECK_S = 60
# name -> (words for the page, due from, latest)
JOBS = {
    "premarket": ("Pre-market report", (8, 45), (11, 0)),
    "sector": ("Sector report 9:15", (9, 15), (10, 30)),
    "movers": ("Top 5 gainers and losers 9:20", (9, 20), (10, 0)),
    "trend_pre": ("Heavyweights trend 9:00", (9, 0), (9, 44)),
    "trend_open": ("Heavyweights trend 9:45", (9, 45), (12, 0)),
    "signal_summary": ("Signals of the day: target / stop-loss / pending", (15, 25), (18, 0)),
    "screener": ("Evening screener and 52-week lists", (18, 30), (23, 55)),
}


async def last(pool, name: str) -> dict:
    try:
        return json.loads(await auth.get_setting(pool, KEY + name, "") or "{}")
    except ValueError:
        return {}


async def tick(pool, name: str, now: dt.datetime, job: Callable[[dt.date], Awaitable[str]], retry_s: int = RETRY_S) -> Optional[str]:
    """Run `job` if it is due now and has not been done today. Returns its outcome, or None when nothing ran."""
    _, start, end = JOBS[name]
    if now.weekday() >= 5 or not start <= (now.hour, now.minute) <= end:
        return None
    today = now.date().isoformat()
    before = await last(pool, name)
    if before.get("day") == today:
        result = before.get("result", "")
        if result.startswith("failed"):
            if now.timestamp() - before.get("ts", 0) < retry_s:
                return None
        elif result != OFF:                      # done; a job that was switched off is looked at again (it may be switched on)
            return None
    try:
        result = await job(now.date())
    except asyncio.CancelledError:
        raise
    except Exception as e:
        result = f"failed: {type(e).__name__}: {e}"[:200]
    if before.get("day") != today or before.get("result") != result:
        print(f"[INFO] {JOBS[name][0]}: {result}")
    await auth.set_setting(pool, KEY + name, json.dumps({"day": today, "at": now.strftime("%H:%M"), "ts": now.timestamp(), "result": result}))
    return result


async def loop(pool, name: str, job: Callable[[dt.date], Awaitable[str]], retry_s: int = RETRY_S) -> None:
    while True:
        try:
            await asyncio.sleep(CHECK_S)
            await tick(pool, name, autotrader.now_ist(), job, retry_s)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] {name}: {e}")


async def report(pool) -> list:
    """The last outcome of every job, for the Telegram settings panel."""
    out = []
    for name, (words, start, _) in JOBS.items():
        out.append({"name": name, "label": words, "due": "%02d:%02d" % start, **{k: v for k, v in (await last(pool, name)).items() if k in ("day", "at", "result")}})
    return out
