"""A research note for every strategy signal: what it was, why it fired, what can go wrong, and how it ended.

One row per signal (strategy, symbol, entry candle, side), whether it was alerted, paper traded or both. The app never deletes a note. These are the owner's own
rule-based notes: the app is not a SEBI registered research analyst or adviser and must not present itself as one (DISCLOSURE goes on every alert).
"""
import csv
import datetime as dt
import io
import json
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import Response

import autotrader
import doc_strategies
import own_strategies
import risk
import vwap_sr

router = APIRouter(prefix="/api/research")
DISCLOSURE = "Fixed rules, no AI. Not SEBI registered; not a recommendation. No real order was placed."
SCHEMA = """
CREATE TABLE IF NOT EXISTS research_notes (
    id           SERIAL PRIMARY KEY,
    key          TEXT UNIQUE NOT NULL,
    day          DATE NOT NULL,
    entry_t      BIGINT NOT NULL,
    symbol       TEXT NOT NULL,
    strategy     TEXT NOT NULL,
    dir          INTEGER NOT NULL,
    entry        NUMERIC(14, 2) NOT NULL,
    stop         NUMERIC(14, 2) NOT NULL,
    target       NUMERIC(14, 2),
    reward_risk  NUMERIC(8, 2),
    rationale    TEXT NOT NULL,
    risks        TEXT NOT NULL,
    flags        TEXT NOT NULL DEFAULT '',
    fundamentals JSONB,
    alerted      BOOLEAN NOT NULL DEFAULT FALSE,
    traded       BOOLEAN NOT NULL DEFAULT FALSE,
    watch_key    TEXT,
    result       TEXT,
    result_price NUMERIC(14, 2),
    result_t     BIGINT,
    pnl          NUMERIC(14, 2),
    option_line  TEXT NOT NULL DEFAULT '',
    created      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE research_notes ADD COLUMN IF NOT EXISTS option_line TEXT NOT NULL DEFAULT ''
"""
_NAMES = {"cpr": "CPR sweep", "vwap": "VWAP cross", "cpr_vwap": "VWAP cross on the CPR's side", "cpr_vwap_late": "CPR + VWAP, not chasing", "cpr_vwap_rules": "CPR + VWAP with entry rules",
          "cpr_vwap_ab": "CPR + VWAP with entry rules", "vwap_early": "early VWAP cross", "vwap_simple": "VWAP breakout with follow-through", "vwap_trendline": "trendline breakout",
          "vwap_sr": "VWAP + support / resistance", "vwap_sr_cpr": "VWAP + support / resistance, clear of the CPR", "vwap_sr_stock": "VWAP + support / resistance for stocks", "ema": "EMA 9/21", "vwma": "EMA 9 + VWMA 20", "fib": "Fibonacci extension"}


def key_of(strategy: str, und: str, entry_t: int, d: int) -> str:
    return f"{strategy}|{und}|{int(entry_t)}|{d}"


def rationale(cfg, t: dict) -> str:
    """Why the signal fired, from the strategy's own rule."""
    d = t["dir"]
    side = "above" if d > 0 else "below"
    if cfg.strategy == "smc":
        what = {"ob": "Retest of the order block, closing back out", "all": "Break of internal structure (CHoCH or BOS)"}.get(cfg.smc_entry, "Change of character (CHoCH) in internal structure")
        return f"{what}; close {side} the session VWAP; stop beyond the order block."
    if cfg.strategy == "ema":
        return f"9 EMA crossed {side} the 21 EMA, a {'green' if d > 0 else 'red'} candle retested the 9 without touching the 21 and closed back {side} it, then the next candle broke its {'high' if d > 0 else 'low'}; stop beyond that candle."
    if cfg.strategy == "vwma":
        return f"9 EMA crossed {side} the 20 VWMA, a {'green' if d > 0 else 'red'} candle retested the 9, then price broke its {'high' if d > 0 else 'low'}; stop beyond the crossover candle."
    if cfg.strategy == "fib":
        return f"Retracement to 0.618 of the {'rise from the day low' if d > 0 else 'fall from the day high'}, then a candle closed {side} the one before; stop beyond 0.5; targets 1.0 and 2.0."
    if cfg.strategy in own_strategies.NAMES:
        return f"{own_strategies.NAMES[cfg.strategy]}: stop {t['stop']:,.2f}{' (a candle opening and closing beyond VWAP)' if t.get('full_stop') else (' (a candle close beyond the crossover candle)' if cfg.strategy in ('r_pivot', 'r_orb') else ' (a candle close beyond VWAP)') if t.get('close_stop') else ''}."
    if cfg.strategy == "doc_pivot_pe":
        return f"Gap-up pivot fade: a close below the pivot and VWAP, then the break of that candle's low; stop {t['stop']:,.2f}."
    if cfg.strategy in doc_strategies.NAMES:
        return f"Strategy sheet {doc_strategies.NAMES[cfg.strategy]}; stop on a candle close beyond {t['stop']:,.2f}."
    if cfg.strategy == "liq":
        return f"Liquidity taken {'below' if d > 0 else 'above'}, then a fair value gap; entry on the return to the gap / order block; stop beyond the sweep."
    if cfg.strategy in vwap_sr.STRATEGIES:
        rule = vwap_sr.HEADINGS.get(t.get("rule"), "")
        return f"{_NAMES[cfg.strategy]}{': ' + rule if rule else ''}; price {side} the VWAP."
    return f"{_NAMES.get(cfg.strategy, cfg.strategy)}: {'bullish' if d > 0 else 'bearish'} signal candle, entry at the next one."


def risk_lines(t: dict, und: str, events: dict) -> list:
    out = [f"stop {abs(t['entry'] - t['stop']):,.1f} points ({abs(t['entry'] - t['stop']) / t['entry'] * 100:.2f}%)", "an option bought loses value with time", "a gap can pass the stop"]
    if und in events and und not in risk.INDEX_NAMES:
        out.append(f"event today: {events[und]}")
    return out


def option_text(o: Optional[dict]) -> str:
    """"RELIANCE...CE at 100.00, 2 lots (1,000 qty), risk Rs 5,000 down to the day low 95.00, day high 112.00"."""
    if not o:
        return ""
    head = f"{o['contract']} at {o['premium']:,.2f}"
    if o.get("stop") is None:
        return f"{head}, option risk unknown"
    high = f"day high {o['target']:,.2f}" if o["target"] is not None else "already at its day high"
    size = f"{o['lots']} lot{'s' if o['lots'] != 1 else ''} ({o['qty']:,} qty), risk ₹{(o['premium'] - o['stop']) * o['qty']:,.0f}" if o["lots"] else "no lot fits your risk"
    return f"{head}, {size}, day low {o['stop']:,.2f}, {high}"


async def record(pool, *, name: str, und: str, cfg, t: dict, events: dict, flags: list = (), funds: Optional[dict] = None,
                 alerted: bool = False, traded: bool = False, watch_key: Optional[str] = None, option: Optional[dict] = None) -> None:
    """Write (or complete) the note of one signal. Never raises."""
    try:
        rr = risk.reward_risk(option["premium"], option["stop"], option["target"]) if option and option.get("stop") is not None else None      # the option's, never the stock's
        f = (funds or {}).get(und)
        async with pool.acquire() as conn:
            await conn.execute(
                """INSERT INTO research_notes (key, day, entry_t, symbol, strategy, dir, entry, stop, target, reward_risk, rationale, risks, flags, fundamentals, alerted, traded, watch_key, option_line)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb, $15, $16, $17, $18)
                   ON CONFLICT (key) DO UPDATE SET alerted = research_notes.alerted OR EXCLUDED.alerted, traded = research_notes.traded OR EXCLUDED.traded,
                       watch_key = COALESCE(research_notes.watch_key, EXCLUDED.watch_key),
                       option_line = CASE WHEN research_notes.option_line = '' THEN EXCLUDED.option_line ELSE research_notes.option_line END""",
                key_of(name, und, t["entry_t"], t["dir"]), dt.datetime.fromtimestamp(t["entry_t"], autotrader.IST).date(), int(t["entry_t"]), und, name, t["dir"],
                t["entry"], t["stop"], t.get("target"), None if rr is None else round(rr, 2), rationale(cfg, t), "; ".join(risk_lines(t, und, events)),
                "; ".join(flags), json.dumps(f) if f else None, alerted, traded, watch_key, option_text(option))
    except Exception as e:
        print(f"[WARN] research note not saved: {e}")


async def watched_result(pool, watch_key: str, status: str, price: float, t: int) -> None:
    """The follow-up saw the target or the stop of an alerted signal (a paper trade's own result takes precedence). Never raises."""
    try:
        async with pool.acquire() as conn:
            await conn.execute("UPDATE research_notes SET result = $2, result_price = $3, result_t = $4 WHERE watch_key = $1 AND pnl IS NULL",
                               watch_key, "Target hit" if status == "TARGET" else "Stop hit", price, int(t))
    except Exception as e:
        print(f"[WARN] research result not saved: {e}")


async def traded_result(pool, name: str, und: str, entry_t: int, d: int, why: str, price: Optional[float], pnl: float) -> None:
    """A paper trade closed. `price`: the symbol's price at the exit when known. Never raises."""
    try:
        async with pool.acquire() as conn:
            await conn.execute("UPDATE research_notes SET result = $2, result_price = $3, result_t = $4, pnl = $5 WHERE key = $1",
                               key_of(name, und, entry_t, d), why, price, int(dt.datetime.now(dt.timezone.utc).timestamp()), pnl)
    except Exception as e:
        print(f"[WARN] research result not saved: {e}")


COLUMNS = ("day", "time", "symbol", "side", "strategy", "entry", "stop", "target", "reward_risk", "option_line", "rationale", "risks", "flags", "alerted", "traded", "result", "result_price", "pnl")


def plain(r: dict) -> dict:
    num = lambda v: None if v is None else float(v)
    f = r.get("fundamentals")
    return {"day": r["day"].isoformat(), "time": dt.datetime.fromtimestamp(r["entry_t"], autotrader.IST).strftime("%H:%M"), "symbol": r["symbol"],
            "side": "BUY CE" if r["dir"] > 0 else "BUY PE", "strategy": r["strategy"], "entry": num(r["entry"]), "stop": num(r["stop"]), "target": num(r["target"]),
            "reward_risk": num(r["reward_risk"]), "option_line": r.get("option_line") or "", "rationale": r["rationale"], "risks": r["risks"], "flags": r["flags"], "alerted": r["alerted"], "traded": r["traded"],
            "result": r["result"], "result_price": num(r["result_price"]), "pnl": num(r["pnl"]), "fundamentals": json.loads(f) if isinstance(f, str) else f}


def to_csv(notes: list) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v           # a spreadsheet must not run a cell
    for n in notes:
        w.writerow([safe(n[k]) for k in COLUMNS])
    return out.getvalue()


FEW = 10                                       # fewer decided signals than this: too few to say anything


def outcome(result: Optional[str]) -> str:
    """target | stop | other | pending. `result` is the follow-up's ("Target hit", "Stop hit") or a paper trade's own exit ("Target", "SL Hit", "SL (close)", "Square-off 15:15", ...)."""
    r = (result or "").strip().lower()
    if not r:
        return "pending"
    if r.startswith("target"):
        return "target"
    if r.startswith("stop") or r.startswith("sl"):
        return "stop"
    return "other"


def performance(notes: list, symbol: Optional[str] = None) -> list:
    """One row per strategy, best first. A signal that reached its target counts +(target - entry) / (entry - stop) R, one that reached its stop -1 R (on the symbol's own price,
    as the alert said); a signal that ended some other way (square-off, a strategy exit, closed by hand) or has not ended is counted but has no R.
    `paper_pnl` is the money of the strategy's closed paper trades (the option, after costs)."""
    by: dict = {}
    for n in notes:
        if symbol and n["symbol"] != symbol:
            continue
        r = by.setdefault(n["strategy"], {"strategy": n["strategy"], "signals": 0, "target": 0, "stop": 0, "other": 0, "pending": 0, "net_r": 0.0, "r_n": 0, "paper_trades": 0, "paper_pnl": 0.0})
        o = outcome(n["result"])
        r["signals"] += 1
        r[o] += 1
        risk_pts = abs((n["entry"] or 0) - (n["stop"] or 0))
        if o == "stop" and risk_pts:
            r["net_r"] -= 1
            r["r_n"] += 1
        elif o == "target" and risk_pts and n["target"] is not None:
            r["net_r"] += abs(n["target"] - n["entry"]) / risk_pts
            r["r_n"] += 1
        if n["traded"]:
            r["paper_trades"] += 1
            r["paper_pnl"] += n["pnl"] or 0
    rows = []
    for r in by.values():
        decided = r["target"] + r["stop"]
        rows.append({**r, "decided": decided, "win_rate": round(r["target"] / decided * 100, 1) if decided else None,
                     "avg_r": round(r["net_r"] / r["r_n"], 2) if r["r_n"] else None, "net_r": round(r["net_r"], 2), "paper_pnl": round(r["paper_pnl"], 2), "few": decided < FEW})
    return sorted(rows, key=lambda r: (r["avg_r"] is None, -(r["avg_r"] or 0), -r["signals"]))


async def _notes(pool, start: Optional[dt.date], end: Optional[dt.date], limit: int) -> list:
    today = autotrader.now_ist().date()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM research_notes WHERE day BETWEEN $1 AND $2 ORDER BY entry_t DESC, id DESC LIMIT $3",
                                start or today - dt.timedelta(days=30), end or today, limit)
    return [plain(dict(r)) for r in rows]


@router.get("")
async def notes(request: Request, start: Optional[dt.date] = None, end: Optional[dt.date] = None):
    return {"notes": await _notes(request.app.state.pool, start, end, 500)}


@router.get("/performance")
async def performance_rows(request: Request, days: int = 30, symbol: Optional[str] = None):
    """Which strategies did better: their signals of the last `days` days (alerted or traded), by outcome."""
    today = autotrader.now_ist().date()
    notes = await _notes(request.app.state.pool, today - dt.timedelta(days=max(1, min(days, 365))), today, 100_000)
    return {"days": days, "symbol": symbol, "rows": performance(notes, symbol.strip().upper() if symbol else None)}


@router.get("/export")
async def export(request: Request, start: Optional[dt.date] = None, end: Optional[dt.date] = None):
    text = to_csv(await _notes(request.app.state.pool, start, end, 100_000))
    return Response(content="﻿" + text, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=research-notes.csv"})
