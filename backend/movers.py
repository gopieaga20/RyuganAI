"""The day's biggest movers among all F&O stocks, at 9:20 IST: top 5 gainers and top 5 losers against yesterday's close, with the share of the waiting
orders that are buys. Sent to Telegram and kept for the watchlist panel ("Movers 9:20"). Numbers only, no advice.

Prices are Upstox's (UPSTOX_ANALYTICS_TOKEN in backend/.env), up to 500 stocks in one call. Without the token there are no movers.

Print it without sending:  python backend/movers.py
"""
import asyncio
import datetime as dt
import json
import os
import sys

from fastapi import APIRouter, Request

import auth
import autotrader
import candle_source
import daily_jobs
import notify
import premarket
import sector_report

router = APIRouter(prefix="/api/movers")
SETTING = "movers.today"
TOP = 5
BATCH = 400


def pick(rows: list, top: int = TOP) -> dict:
    """rows [{symbol, price, change_pct, buy, sell}] -> the biggest rises and the biggest falls, strongest first."""
    ranked = sorted(rows, key=lambda r: r["change_pct"], reverse=True)
    return {"gainers": [r for r in ranked[:top] if r["change_pct"] > 0], "losers": [r for r in ranked[::-1][:top] if r["change_pct"] < 0]}


def _line(r: dict) -> str:
    waiting = (r.get("buy") or 0) + (r.get("sell") or 0)
    return f"{r['symbol']} {r['price']:,.2f} ({r['change_pct']:+.2f}%)" + (f", buyers {r['buy'] / waiting * 100:.0f}%" if waiting else "")


def message(d: dict) -> str:
    lines = [f"Top movers, {d['date']} {d['time']} ({d['scanned']} F&O stocks)"]
    for title, rows in (("Gainers", d["gainers"]), ("Losers", d["losers"])):
        lines += ["", title] + ([_line(r) for r in rows] or ["none"])
    lines += ["", "Buyers = share of the waiting orders that are buys. Numbers only, not advice."]
    return "\n".join(lines)


# ───────────── I/O ─────────────
def _rows(names: list, today: dt.date) -> list:
    keys = {}
    for s in names:
        key = candle_source.instrument_key(f"{s}.NS")
        if key:
            keys[key] = s
    out, wanted = [], list(keys)
    for i in range(0, len(wanted), BATCH):
        r = candle_source._http.get(sector_report.QUOTES, params={"instrument_key": ",".join(wanted[i:i + BATCH])},
                                    headers={"Authorization": f"Bearer {candle_source.token()}", "Accept": "application/json"})
        body = r.json() if r.content else {}
        if r.status_code != 200 or body.get("status") != "success":
            raise RuntimeError(f"Upstox quotes returned HTTP {r.status_code}")
        for row in (body.get("data") or {}).values():
            q = sector_report.quote_of(row)
            key = row.get("instrument_token")
            if q and key in keys and q["day"] == today:                  # a stock not traded today has yesterday's move
                out.append({"symbol": keys[key], "price": q["price"], "change_pct": round(q["change_pct"], 2),
                            "buy": row.get("total_buy_quantity") or 0, "sell": row.get("total_sell_quantity") or 0})
    return out


def collect(now: dt.datetime) -> dict:
    if not candle_source.token():
        raise RuntimeError("UPSTOX_ANALYTICS_TOKEN is not set")
    rows = _rows(candle_source.fo_stocks(), now.date())
    if not rows:
        raise RuntimeError("no prices of today yet")
    return {"date": now.date().isoformat(), "time": now.strftime("%H:%M"), "scanned": len(rows), **pick(rows)}


async def daily(pool, today: dt.date) -> str:
    """Today's movers: kept for the watchlist whether or not the Telegram message is on."""
    ok, _ = await premarket.should_send(today)
    if not ok:
        return daily_jobs.HOLIDAY
    data = await asyncio.to_thread(collect, autotrader.now_ist())
    await auth.set_setting(pool, SETTING, json.dumps(data))
    result = await notify.report(pool, "movers", message(data))
    return "saved for the watchlist; Telegram alert off" if result == daily_jobs.OFF else result


async def loop(pool) -> None:
    await daily_jobs.loop(pool, "movers", lambda today: daily(pool, today), retry_s=60)


@router.get("")
async def latest(request: Request):
    """The last saved movers, or {}."""
    try:
        return json.loads(await auth.get_setting(request.app.state.pool, SETTING, "") or "{}")
    except ValueError:
        return {}


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(message(collect(autotrader.now_ist())))
