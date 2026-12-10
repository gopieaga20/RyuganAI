"""Risk rules for the strategy trades and alerts, and the fundamentals shown beside each stock.

The rules (all editable, 0 = off) are applied before a paper trade of any strategy (strategy_live and the CPR sweep): a refused trade is recorded as skipped with
the reason. Alerts are still sent, with a line naming the rules the call breaks. The stock or index chart only decides entry, stop-loss and exit; money and reward to
risk are measured on the option contract: its stop is the option's own day low and its target its day high. Lots are cut so that the loss down to that low stays
within `risk_pct` of the capital; the symbol's own lots setting is the most that is taken.

Fundamentals come from the screener's table (Yahoo, screener_fund): a score, valuation multiples and the quality gate. They say which stocks are sound, not when to
enter an intraday trade.
"""
import asyncio
import datetime as dt
import json
import math
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import auth
import autotrader
import screener
import screener_fund as sfund

router = APIRouter(prefix="/api/risk")
KEY = "risk.rules"
INDEX_NAMES = ("NIFTY", "BANKNIFTY", "SENSEX", "FINNIFTY", "MIDCPNIFTY")
DEFAULTS = {"capital": 0.0,            # 0: the paper portfolio's capital
            "risk_pct": 1.0,           # of the capital, the most one trade may lose at its stop
            "daily_loss_pct": 3.0,     # no new trade once today's closed strategy trades have lost this
            "loss_streak": 3,          # ... or after this many losses in a row today
            "max_trades": 6,           # strategy trades a day, all symbols
            "min_rr": 1.5,             # the target is at least this many times the stop away
            "skip_events": True}       # no new trade on a stock with results / a board meeting today
hooks: dict = {"events": None}         # async (date) -> {symbol: purpose}


def clean(raw: Optional[dict]) -> dict:
    out = dict(DEFAULTS)
    raw = raw if isinstance(raw, dict) else {}
    for k, hi in (("capital", 1e10), ("risk_pct", 100.0), ("daily_loss_pct", 100.0), ("min_rr", 20.0), ("loss_streak", 50), ("max_trades", 100)):
        try:
            v = float(raw.get(k, out[k]))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            v = min(hi, max(0.0, v))
            out[k] = int(v) if k in ("loss_streak", "max_trades") else v
    if "skip_events" in raw:
        out["skip_events"] = bool(raw["skip_events"])
    return out


async def load(pool) -> dict:
    try:
        return clean(json.loads(await auth.get_setting(pool, KEY, "") or "{}"))
    except Exception:
        return dict(DEFAULTS)


async def capital_of(pool, rules: dict) -> float:
    if rules["capital"] > 0:
        return rules["capital"]
    try:
        async with pool.acquire() as conn:
            return float(await conn.fetchval("SELECT capital FROM portfolio WHERE id = 1") or 1_000_000)
    except Exception:
        return 1_000_000.0


async def events_today(day: dt.date) -> dict:
    try:
        return (await hooks["events"](day) or {}) if hooks["events"] else {}
    except Exception as e:                                            # the calendar is a filter: without it, trade as before
        print(f"[WARN] event calendar unavailable: {e}")
        return {}


def reward_risk(entry: float, stop: float, target: Optional[float]) -> Optional[float]:
    risk = abs(entry - stop)
    return None if target is None or not risk else abs(target - entry) / risk


def day_state(rows: list) -> dict:
    """Today's strategy trades: {pnl of the closed ones, losses in a row at the end, trades taken}."""
    closed = sorted((r for r in rows if r.get("status") == "CLOSED" and r.get("pnl") is not None), key=lambda r: str(r.get("exit_time") or ""))
    streak = 0
    for r in reversed(closed):
        if float(r["pnl"]) >= 0:
            break
        streak += 1
    return {"pnl": round(sum(float(r["pnl"]) for r in closed), 2), "streak": streak, "taken": sum(1 for r in rows if r.get("status") in ("OPEN", "CLOSED"))}


def needs_option(rules: dict) -> bool:
    """Is a rule on that needs the option's own levels?"""
    return bool(rules["risk_pct"] or rules["min_rr"])


async def levels_of(option_candles, contract: str, premium: float, now: dt.datetime) -> Optional[dict]:
    """{stop: the option's day low, target: its day high or None} from the contract's own 5-minute candles; None when they cannot be read."""
    try:
        return autotrader.option_exit_levels(await option_candles(contract) or [], int(now.timestamp()) // 300 * 300, premium)
    except Exception as e:
        print(f"[WARN] option candles of {contract}: {e}")
        return None


def lots_for(rules: dict, capital: float, premium: float, levels: Optional[dict], lot: int, max_lots: int) -> tuple:
    """(lots to take, loss of one lot from the premium to the option's day low). 0 lots: one lot already risks more than the rule allows."""
    one = (premium - levels["stop"]) * lot if levels else 0.0
    if not rules["risk_pct"] or one <= 0:
        return max_lots, one
    return min(max_lots, int(capital * rules["risk_pct"] / 100 // one)), one


def day_broken(rules: dict, capital: float, state: dict, und: str, events: dict) -> list:
    """The rules about the day and the symbol that a new trade would break, in words."""
    out = []
    limit = capital * rules["daily_loss_pct"] / 100
    if limit and state["pnl"] <= -limit:
        out.append(f"today's loss of ₹{-state['pnl']:,.0f} reached your daily limit of ₹{limit:,.0f}")
    if rules["loss_streak"] and state["streak"] >= rules["loss_streak"]:
        out.append(f"{state['streak']} losses in a row today")
    if rules["max_trades"] and state["taken"] >= rules["max_trades"]:
        out.append(f"already {state['taken']} trades today (your limit is {rules['max_trades']})")
    if rules["skip_events"] and und not in INDEX_NAMES and und in events:
        out.append(f"{und} has an event today ({events[und]})")
    return out


def option_broken(rules: dict, capital: float, premium: float, levels: Optional[dict], lot: int) -> list:
    """The price rules, measured on the option contract only (never on the stock or index price)."""
    if not needs_option(rules):
        return []
    if not levels:
        return ["the option's risk cannot be measured (no day low below its price yet)"]
    out = []
    rr = reward_risk(premium, levels["stop"], levels["target"])          # no target: the option is at its day high, nothing to judge
    if rr is not None and rules["min_rr"] and rr + 0.005 < rules["min_rr"]:
        out.append(f"the option's reward to risk {rr:.2f} is under your {rules['min_rr']:g}")
    n, one = lots_for(rules, capital, premium, levels, lot, 1)
    if not n:
        out.append(f"one lot risks ₹{one:,.0f}, over your ₹{capital * rules['risk_pct'] / 100:,.0f} a trade")
    return out


async def today_rows(pool, day: dt.date) -> list:
    """Today's trades of every strategy: the saved strategies and the CPR sweep."""
    out = []
    for table in ("strat_trades", "cpr_trades"):
        try:
            async with pool.acquire() as conn:
                out += [dict(r) for r in await conn.fetch(f"SELECT * FROM {table} WHERE day = $1", day)]
        except Exception as e:
            print(f"[WARN] risk: {table} not read: {e}")
    return out


# ───────────── fundamentals ─────────────
def view(raw: dict, today: Optional[dt.date] = None) -> dict:
    """One stock's fundamentals as the page shows them."""
    info = raw.get("info") or {}
    bucket = "FINANCIALS" if info.get("sector") == "Financial Services" else "CORPORATE"
    m = sfund.compute_metrics(raw, today)
    score, gate = sfund.fundamental_score(m, bucket), sfund.fundamental_gate(m, bucket)
    num = lambda v: round(float(v), 2) if isinstance(v, (int, float)) and math.isfinite(v) else None
    return {"score": score["score"], "pass": gate["pass"], "failed": gate["failed"], "stale": m["stale"], "as_of": m.get("as_of"),
            "pe": num(info.get("pe")), "pb": num(info.get("pb")), "ev_ebitda": num(info.get("ev_ebitda")), "debt_equity": m.get("debt_equity"), "roe": m.get("roe")}


async def fundamentals(pool) -> dict:
    """{symbol: view} for every stock the screener has fundamentals for."""
    try:
        data, _ = await screener.load_fundamentals(pool)
    except Exception:
        return {}
    out = {}
    for sym, raw in data.items():
        try:
            out[sym] = view(raw)
        except Exception:
            continue
    return out


def fund_refusal(check: str, d: int, und: str, funds: dict) -> Optional[str]:
    """The "CE only if it passes" check of one symbol: a reason to refuse, or None. PE trades and indices are not checked."""
    if check != "gate" or d <= 0 or und in INDEX_NAMES:
        return None
    f = funds.get(und)
    if not f or f["stale"]:
        return f"fundamentals of {und} are unknown or old"
    return None if f["pass"] else f"{und} fails the fundamental check: {'; '.join(f['failed']) or 'too little data'}"


# ───────────── endpoints ─────────────
class RulesBody(BaseModel):
    capital: float = Field(default=0, ge=0, le=1e10)
    risk_pct: float = Field(default=1, ge=0, le=100)
    daily_loss_pct: float = Field(default=3, ge=0, le=100)
    loss_streak: int = Field(default=3, ge=0, le=50)
    max_trades: int = Field(default=6, ge=0, le=100)
    min_rr: float = Field(default=1.5, ge=0, le=20)
    skip_events: bool = True


@router.get("")
async def get_rules(request: Request):
    pool = request.app.state.pool
    rules = await load(pool)
    rows = await today_rows(pool, autotrader.now_ist().date())
    return {"rules": rules, "capital_used": await capital_of(pool, rules), "today": day_state(rows),
            "fundamentals_running": bool(screener.state.get("fund_running"))}


@router.post("")
async def save_rules(body: RulesBody, request: Request):
    rules = clean(body.model_dump())
    await auth.set_setting(request.app.state.pool, KEY, json.dumps(rules))
    return {"rules": rules}


@router.post("/fundamentals/refresh")
async def refresh(request: Request):
    """Fetch the fundamentals of the stocks in the scan list (Yahoo, one at a time)."""
    pool = request.app.state.pool
    if screener.state.get("fund_running"):
        raise HTTPException(status_code=409, detail="A fundamentals refresh is already running.")
    universe = (await autotrader.load_settings(pool))["universe"]
    stocks = sorted({u for u in (autotrader.underlying_of(x) or x.strip().upper() for x in universe) if u not in INDEX_NAMES})[:60]
    if not stocks:
        raise HTTPException(status_code=422, detail="No stocks in the scan list.")
    asyncio.create_task(screener.refresh_fundamentals(pool, stocks))
    return {"started": len(stocks)}
