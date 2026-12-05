"""Backtest and chart history for the CPR sweep strategy (cpr_sweep.py). The rules are NOT changed here: every signal comes from
cpr_sweep.evaluate() and every stop from cpr_sweep.plan(), so this simulates exactly what the live paper test does:

  each day, the first signal whose stop is not too wide (plan() is None for those, and the next signal is tried);
  entry at the open of the candle after the signal candle (the live test buys right after the candle closes);
  exit when the underlying trades at / beyond the stop (at the stop, or at the open if it gaps through), else at the first candle from 15:15;
  one trade a day per symbol.

Results are in underlying points, plus a MODELLED option P&L per lot (no historical option prices exist): an ATM option, delta 0.5, premium a share
of the price (0.55% for indices, 2% for stocks), time decay, Rs 40 brokerage a round trip and a bid-ask spread on the premium.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import math
import time
from typing import Callable, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import autotrader
import cpr_sweep as cs

router = APIRouter(prefix="/api/cpr")
hooks: dict = {"history": None, "lot": None}        # set by main.py: async (price_symbol, days) -> 5-minute candles {t (s), o, h, l, c, v}; und -> lot size
INDEX_PREM, STOCK_PREM, INDEX_THETA, STOCK_THETA, DELTA = 0.0055, 0.02, 0.07, 0.03, 0.5
ANGEL = {"NIFTY 50": "^NSEI", "BANK NIFTY": "^NSEBANK", "SENSEX": "^BSESN"}


def price_symbol(sym: str) -> str:
    s = sym.strip().upper()
    if s in ANGEL:
        return ANGEL[s]
    return s if s.startswith("^") or s.endswith(".NS") else s + ".NS"


def _minute(c: dict) -> int:
    t = cs._ist(c)
    return t.hour * 60 + t.minute


def option_pnl(points: float, entry: float, held_days: float, is_index: bool, lot: int, spread_pct: float) -> float:
    """Modelled P&L of 1 lot of the ATM option for a move of `points` in the trade's direction."""
    p0 = entry * (INDEX_PREM if is_index else STOCK_PREM)
    theta = INDEX_THETA if is_index else STOCK_THETA
    exit_p = max(0.0, p0 + DELTA * points - theta * held_days * p0)
    return lot * (exit_p - p0) - 40.0 - lot * p0 * spread_pct / 100


def simulate(candles: list, und: str, lot: int = 1, spread_pct: float = 0.5, start: Optional[dt.date] = None, end: Optional[dt.date] = None) -> dict:
    """candles: 5-minute candles {t (s), o, h, l, c, v}, oldest first, covering the period plus a few sessions before it.
    Returns {days: [{day, levels, vwap_close, trade | None, skipped}], trades: [...]}."""
    by = cs.sessions(candles)
    days = sorted(by)
    is_index = und in ("NIFTY", "BANKNIFTY", "SENSEX")
    out_days, trades = [], []
    for k, day in enumerate(days):
        if k < 2 or (start and day < start) or (end and day > end):
            continue
        window = [c for d in days[max(0, k - 3): k + 1] for c in by[d]]       # three earlier sessions: the previous day's levels and recent swings
        r = cs.evaluate(window, day, weighted=und != cs.UNDERLYING)
        today = by[day]
        row = {"day": day.isoformat(), "levels": r["levels"], "trade": None, "skipped": 0}
        for sig in r["signals"]:
            p = cs.plan(sig, sig["close"], und)
            if not p:
                row["skipped"] += 1
                continue
            nxt = [c for c in today if c["t"] > sig["t"]]
            if not nxt:
                break
            d, entry_c = sig["dir"], nxt[0]
            entry = entry_c["o"]
            stop = p["stop"]
            if d * (entry - stop) <= 0:                                      # opened beyond the stop: out at once
                exit_px, exit_c, why = entry, entry_c, "SL (gap)"
            else:
                exit_px, exit_c, why = None, None, None
                for c in nxt:
                    if _minute(c) >= cs.EXIT_MIN:
                        exit_px, exit_c, why = c["o"], c, "15:15"
                        break
                    far = c["l"] if d > 0 else c["h"]
                    if d * (far - stop) <= 0:
                        gapped = d * (c["o"] - stop) <= 0
                        exit_px, exit_c, why = (c["o"] if gapped else stop), c, "SL"
                        break
                if exit_px is None:
                    exit_c = nxt[-1]
                    exit_px, why = exit_c["c"], "end of data"
            points = d * (exit_px - entry)
            held = (exit_c["t"] - entry_c["t"]) / 86400
            trade = {"day": day.isoformat(), "dir": d, "signal_t": sig["t"], "entry_t": entry_c["t"], "entry": round(entry, 2), "stop": round(stop, 2),
                     "risk": round(p["risk"], 2), "exit_t": exit_c["t"], "exit": round(exit_px, 2), "why": why, "points": round(points, 2),
                     "pct": round(points / entry * 100, 3), "pnl": round(option_pnl(points, entry, held, is_index, lot, spread_pct), 2)}
            row["trade"] = trade
            trades.append(trade)
            break
        out_days.append(row)
    return {"days": out_days, "trades": trades}


def summarise(trades: list) -> dict:
    n = len(trades)
    pnl = [t["pnl"] for t in trades]
    pts = [t["points"] for t in trades]
    wins = [x for x in pnl if x > 0]
    gw, gl = sum(wins), -sum(x for x in pnl if x <= 0)
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda t: t["exit_t"]):
        eq += t["pnl"]
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    return {"n": n, "pnl": round(sum(pnl), 2), "avg": round(sum(pnl) / n, 2) if n else 0, "win": round(len(wins) / n * 100, 1) if n else 0,
            "pf": round(gw / gl, 2) if gl else None, "points": round(sum(pts), 2), "avg_points": round(sum(pts) / n, 2) if n else 0,
            "avg_pct": round(sum(t["pct"] for t in trades) / n, 3) if n else 0, "max_dd": round(dd, 2),
            "stops": sum(1 for t in trades if t["why"].startswith("SL")), "squareoffs": sum(1 for t in trades if t["why"] == "15:15")}


def group(trades: list, key: Callable) -> list:
    m: dict = {}
    for t in trades:
        m.setdefault(key(t), []).append(t)
    return [{"key": k, **summarise(v)} for k, v in sorted(m.items())]


# ───────────── endpoints ─────────────
async def _candles(sym: str, days: int) -> list:
    if not hooks["history"]:
        raise HTTPException(status_code=503, detail="Candle source not ready")
    return await hooks["history"](price_symbol(sym), days) or []


@router.get("/history")
async def history(symbol: str, days: int = 10):
    """Each session's CPR levels and the strategy's trade, for the chart. days = calendar days of 5-minute candles (max 60)."""
    days = max(3, min(60, days))
    und = autotrader.underlying_of(symbol) or symbol.strip().upper()
    candles = await _candles(symbol, days + 5)
    if not candles:
        raise HTTPException(status_code=503, detail=f"No 5-minute candles for {symbol}")
    lot = (hooks["lot"](und) if hooks["lot"] else None) or 1
    return {"symbol": symbol, **simulate(candles, und, lot)}


class BacktestReq(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=20)
    start: dt.date
    end: dt.date
    spread_pct: float = Field(default=0.5, ge=0, le=10)


job: dict = {"running": False, "progress": "", "result": None, "error": None, "started": None}


async def _run(req: BacktestReq) -> None:
    job.update(running=True, progress="starting", result=None, error=None, started=time.time())
    try:
        today = autotrader.now_ist().date()
        days = min(1500, (today - req.start).days + 7)
        per, all_trades, missing = {}, [], []
        for k, sym in enumerate(req.symbols):
            job["progress"] = f"Loading 5-minute candles: {sym} ({k + 1} of {len(req.symbols)}){', long ranges take about a minute each' if days > 90 else ''}"
            und = autotrader.underlying_of(sym) or sym.strip().upper()
            candles = await _candles(sym, days)
            if not candles:
                missing.append(sym)
                continue
            lot = (hooks["lot"](und) if hooks["lot"] else None) or 1
            r = await asyncio.to_thread(simulate, candles, und, lot, req.spread_pct, req.start, req.end)
            for t in r["trades"]:
                t["sym"], t["lot"] = sym, lot
            per[sym] = summarise(r["trades"])
            all_trades += r["trades"]
            await asyncio.sleep(1.0)
        all_trades.sort(key=lambda t: t["entry_t"])
        job["result"] = {"summary": summarise(all_trades), "by_symbol": [{"key": s, **v} for s, v in per.items()],
                         "by_month": group(all_trades, lambda t: t["day"][:7]), "by_side": group(all_trades, lambda t: "BUY CE" if t["dir"] > 0 else "BUY PE"),
                         "by_exit": group(all_trades, lambda t: t["why"]), "trades": all_trades, "missing": missing,
                         "params": {"symbols": req.symbols, "start": req.start.isoformat(), "end": req.end.isoformat(), "spread_pct": req.spread_pct}}
        job["progress"] = "done"
    except HTTPException as e:
        job["error"] = e.detail
    except Exception as e:
        job["error"] = str(e)
    finally:
        job["running"] = False


@router.post("/backtest")
async def backtest(req: BacktestReq):
    if job["running"]:
        raise HTTPException(status_code=409, detail="A backtest is already running.")
    if req.start > req.end:
        raise HTTPException(status_code=422, detail="The start date must be on or before the end date.")
    asyncio.create_task(_run(req))
    return {"started": True}


@router.get("/backtest/status")
async def backtest_status():
    return job
