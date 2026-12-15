"""Sector report sent to Telegram at 09:15 IST on trading days: every sector index at the open (against yesterday's close), yesterday and over 5 sessions,
strongest first, with how the Nifty 50 stocks opened. Numbers only, no AI and no advice.

Prices are Upstox's (UPSTOX_ANALYTICS_TOKEN in backend/.env): without that token there is no report. build() is pure; collect() does the I/O.

Print it without sending:  python backend/sector_report.py
"""
import asyncio
import datetime as dt
import os
import sys
from typing import Optional
from urllib.parse import quote

import autotrader
import candle_source
import daily_jobs
import nifty50
import notify
import premarket

QUOTES = "https://api.upstox.com/v2/market-quote/quotes"
NIFTY, VIX = "NSE_INDEX|Nifty 50", "NSE_INDEX|India VIX"
SECTORS = {                                                  # words in the report -> Upstox instrument key
    "Bank": "NSE_INDEX|Nifty Bank", "Private bank": "NSE_INDEX|Nifty Pvt Bank", "PSU bank": "NSE_INDEX|Nifty PSU Bank",
    "Financial services": "NSE_INDEX|Nifty Fin Service", "IT": "NSE_INDEX|Nifty IT", "Auto": "NSE_INDEX|Nifty Auto",
    "Pharma": "NSE_INDEX|Nifty Pharma", "Healthcare": "NSE_INDEX|NIFTY HEALTHCARE", "FMCG": "NSE_INDEX|Nifty FMCG",
    "Consumer durables": "NSE_INDEX|NIFTY CONSR DURBL", "Metal": "NSE_INDEX|Nifty Metal", "Energy": "NSE_INDEX|Nifty Energy",
    "Oil and gas": "NSE_INDEX|NIFTY OIL AND GAS", "Infra": "NSE_INDEX|Nifty Infra", "Realty": "NSE_INDEX|Nifty Realty", "Media": "NSE_INDEX|Nifty Media",
}
MOVERS = 5
HISTORY_DAYS = 20                                            # calendar days: enough for 5 sessions


def _pct(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:+.2f}%"


def quote_of(row: dict) -> Optional[dict]:
    """{price, change_pct, day} from one Upstox quote, or None when it has no price."""
    price, change = row.get("last_price"), row.get("net_change")
    if not price or change is None or price == change:
        return None
    traded = row.get("last_trade_time")
    day = dt.datetime.fromtimestamp(int(traded) / 1000, candle_source.IST).date() if traded else None
    return {"price": price, "change_pct": change / (price - change) * 100, "day": day}


def moves(price: float, closes: list) -> tuple:
    """(yesterday's % change, % change over 5 sessions up to now) from the daily closes of the sessions before today."""
    yesterday = (closes[-1] / closes[-2] - 1) * 100 if len(closes) >= 2 else None
    week = (price / closes[-5] - 1) * 100 if len(closes) >= 5 else None
    return yesterday, week


def build(d: dict) -> str:
    """d: {date, nifty, vix, sectors: [(name, quote, closes)], stocks: [(symbol, change_pct)]}."""
    lines = [f"Sector report, {d['date']:%a %d %b}"]
    head = [f"{label} {q['price']:,.2f} ({_pct(q['change_pct'])})" for label, q in (("Nifty 50", d.get("nifty")), ("India VIX", d.get("vix"))) if q]
    if head:
        lines.append(" | ".join(head))
    rows = sorted(d["sectors"], key=lambda s: -s[1]["change_pct"])
    if rows:
        lines += ["", "Sectors, strongest first: at the open | yesterday | 5 days"]
        for name, q, closes in rows:
            yesterday, week = moves(q["price"], closes)
            mark = "▲" if q["change_pct"] > 0 else "▼" if q["change_pct"] < 0 else "•"
            lines.append(f"{mark} {name}: {_pct(q['change_pct'])} | {_pct(yesterday)} | {_pct(week)}")
        up = sum(q["change_pct"] > 0 for _, q, _ in rows)
        lines.append(f"{up} of {len(rows)} sectors up.")
    stocks = sorted(d.get("stocks") or [], key=lambda s: -s[1])
    if stocks:
        lines += ["", f"Nifty 50 stocks: {sum(c > 0 for _, c in stocks)} up, {sum(c < 0 for _, c in stocks)} down"]
        lines.append("Top up: " + ", ".join(f"{s} {_pct(c)}" for s, c in stocks[:MOVERS] if c > 0))
        lines.append("Top down: " + ", ".join(f"{s} {_pct(c)}" for s, c in stocks[::-1][:MOVERS] if c < 0))
    lines += ["", "Opening prices, which can change quickly. Numbers only, not advice."]
    return "\n".join(lines)


# ───────────── I/O ─────────────
def _quotes(keys: list) -> dict:
    """{instrument key: quote} of those Upstox has a price for."""
    r = candle_source._http.get(QUOTES, params={"instrument_key": ",".join(keys)},
                                headers={"Authorization": f"Bearer {candle_source.token()}", "Accept": "application/json"})
    body = r.json() if r.content else {}
    if r.status_code != 200 or body.get("status") != "success":
        raise RuntimeError(f"Upstox quotes returned HTTP {r.status_code}")
    out = {}
    for row in (body.get("data") or {}).values():
        q = quote_of(row)
        if q:
            out[row.get("instrument_token")] = q
    return out


def _closes(key: str, before: dt.date) -> list:
    """Daily closes of the sessions before `before`, oldest first; [] when they cannot be had."""
    try:
        end, start = before - dt.timedelta(days=1), before - dt.timedelta(days=HISTORY_DAYS)
        rows = candle_source._call(f"{quote(key, safe='')}/days/1/{end.isoformat()}/{start.isoformat()}")
        return [c["c"] for c in sorted(rows, key=lambda c: c["t"])]
    except Exception as e:
        print(f"[WARN] sector report: history of {key}: {e}")
        return []


def _collect(today: dt.date, fresh: bool) -> dict:
    if not candle_source.token():
        raise RuntimeError("UPSTOX_ANALYTICS_TOKEN is not set")
    stock_keys = {}
    for s in nifty50.STOCKS:
        key = candle_source.instrument_key(f"{s}.NS")
        if key:
            stock_keys[key] = s
    got = _quotes([NIFTY, VIX, *SECTORS.values(), *stock_keys])
    nifty = got.get(NIFTY)
    if not nifty or (fresh and nifty["day"] != today):
        raise RuntimeError("no prices of today yet")
    day = nifty["day"] or today
    sectors = [(name, got[key], _closes(key, day)) for name, key in SECTORS.items() if key in got]
    stocks = [(s, got[k]["change_pct"]) for k, s in stock_keys.items() if k in got and (not fresh or got[k]["day"] == today)]
    return {"date": day, "nifty": nifty, "vix": got.get(VIX), "sectors": sectors, "stocks": stocks}


async def collect(today: dt.date, fresh: bool = True) -> dict:
    """fresh: refuse prices that are not of today (the scheduled send)."""
    return await asyncio.to_thread(_collect, today, fresh)


async def daily(pool, today: dt.date) -> str:
    """Today's report: what happened, for daily_jobs."""
    if not await notify.wanted(pool, "sector"):
        return daily_jobs.OFF
    ok, _ = await premarket.should_send(today)
    if not ok:
        return daily_jobs.HOLIDAY
    return await notify.report(pool, "sector", build(await collect(today)))


async def loop(pool) -> None:
    """09:15 IST on trading days; a failure is tried again a minute later."""
    await daily_jobs.loop(pool, "sector", lambda today: daily(pool, today), retry_s=60)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(build(asyncio.run(collect(autotrader.now_ist().date(), fresh=False))))
