"""CPR + liquidity sweep + VWAP: calls and PAPER option trades only (never a broker order).

The Nifty has its own paper test (this module's loop and switch). NIFTY ONLY since 5 Dec 2026 (owner's choice): signal() / describe() answer WAIT
for every other symbol, so the Dashboard, scanner and auto-trader give no stock calls. Other symbols showed NO edge in the backtests (the CPR sweep on
ten heavyweights, and VWAP + support/resistance on 33 stocks and Bank Nifty: about -90 Rs a trade over 4 years).

Exits changed on 5 Dec 2026 at the owner's choice (from the Backtest page): stop 30 beyond the sweep, 30..40 points, a 50-point target and a skip
when the next level is under 10 points away (least stop raised from 30 to 40 the same day). Backtest of these exits (Nifty, modelled option prices): last 3 months 9 trades, 6 won, +576 Rs a
trade; the 4 years before 216 trades, 46% won, +15 Rs a trade (about break-even). Not a proven edge. The paper test counts from RULES_SINCE.

Rules, on completed 5-minute candles:
  CPR from the previous session: P=(H+L+C)/3, BC=(H+L)/2, TC=2P-BC.
  Liquidity sweep: the low goes under the previous day's low or the last swing low and the candle closes back above it (mirror for highs).
  A swing is the highest / lowest of 3 candles each side, known 3 candles later.
  CE: a bullish sweep, close above the top of the CPR and above the day's VWAP.  PE: the mirror.
  Signal candles 09:30-14:30, ONE trade a day (the first). Buy 1 lot of the at-the-money option.
  Stop: 40 points from the entry (30 beyond the sweep candle's extreme, never closer than 40); setups needing more than 40 are skipped.
  Room: skipped when the next level in the trade's direction (CPR, pivot, R1/R2 or S1/S2, previous high/low) is under 10 points away.
  Exit: the Nifty reaches the stop, or 50 points in the trade's favour (target), else 15:15.
  Other symbols: the points are scaled by price / 25,000.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
from typing import Callable, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

import auth
import autotrader
import notify
import risk

router = APIRouter(prefix="/api/cpr")
SOURCE, INDEX, UNDERLYING = "cpr", "^NSEI", "NIFTY"
SETTINGS_KEY = "cpr_sweep_settings"
FIRST_MIN, LAST_MIN, EXIT_MIN = 9 * 60 + 30, 14 * 60 + 30, 15 * 60 + 15      # signal candle start times; square-off
BUFFER, MIN_RISK, MAX_RISK = 30.0, 40.0, 40.0                           # Nifty points (other symbols: scaled by price / 25,000)
TARGET_PTS = 50.0                                                           # underlying points in the trade's favour
ROOM_MIN = 10.0                                                             # skip when the next level is closer than this
RULES_SINCE = dt.date(2026, 12, 6)                                          # trades before this day ran on the first rules (stop 5 / 15..150, no target)
TARGET_TRADES = 50
CANDLE_WAIT = 12                                                             # seconds between retries for a late candle
hooks: dict = {"signal": None, "candles": None, "contracts": None, "lot": None, "ltp": None, "open": None, "close": None}     # set by main.py


# ───────────── pure rules ─────────────
def _ist(c: dict) -> dt.datetime:
    return dt.datetime.fromtimestamp(c["t"], autotrader.IST)


def sessions(candles: list) -> dict:
    out: dict = {}
    for c in candles:
        out.setdefault(_ist(c).date(), []).append(c)
    return out


def cpr_levels(prev: list) -> dict:
    h, l, c = max(x["h"] for x in prev), min(x["l"] for x in prev), prev[-1]["c"]
    p, bc = (h + l + c) / 3, (h + l) / 2
    tc = 2 * p - bc
    return {"pivot": p, "top": max(tc, bc), "bottom": min(tc, bc), "r1": 2 * p - l, "s1": 2 * p - h, "pdh": h, "pdl": l}


def evaluate(candles: list, today: dt.date, weighted: bool = False) -> dict:
    """candles: completed 5-minute candles {t(s),o,h,l,c}, oldest first, several sessions ending with today.
    Returns {levels, vwap, last, signals: [{t, dir, extreme, close}] for today in time order}. A signal says nothing about risk yet."""
    by = sessions(candles)
    days = sorted(by)
    prior = [d for d in days if d < today]
    if not prior:
        return {"levels": None, "vwap": None, "last": None, "signals": []}
    levels = cpr_levels(by[prior[-1]])
    prev_of = {d: (max(x["h"] for x in by[days[i - 1]]), min(x["l"] for x in by[days[i - 1]])) for i, d in enumerate(days) if i}
    swing_high = swing_low = None
    day, total, weight, vwap, signals = None, 0.0, 0.0, None, []
    for i, c in enumerate(candles):
        when = _ist(c)
        if when.date() != day:
            day, total, weight = when.date(), 0.0, 0.0
        w = (c.get("v") or 1) if weighted else 1                     # the Nifty has no volume: each candle counts the same
        total += (c["h"] + c["l"] + c["c"]) / 3 * w
        weight += w
        vwap = total / weight
        if i >= 6:
            if day == today and day in prev_of:
                pdh, pdl = prev_of[day]
                found = None
                for d in (1, -1):                                    # as in the backtest: if one candle sweeps both sides the bearish one counts
                    marks = (pdl, swing_low) if d > 0 else (pdh, swing_high)
                    if any(m is not None and ((c["l"] < m < c["c"]) if d > 0 else (c["h"] > m > c["c"])) for m in marks):
                        found = d
                minute = when.hour * 60 + when.minute
                if found and FIRST_MIN <= minute <= LAST_MIN:
                    beyond_cpr = c["c"] > levels["top"] if found > 0 else c["c"] < levels["bottom"]
                    if beyond_cpr and found * (c["c"] - vwap) > 0:
                        signals.append({"t": c["t"], "dir": found, "extreme": c["l"] if found > 0 else c["h"], "close": c["c"]})
            window = candles[i - 6: i + 1]
            mid = candles[i - 3]
            if mid["h"] == max(x["h"] for x in window):
                swing_high = mid["h"]
            if mid["l"] == min(x["l"] for x in window):
                swing_low = mid["l"]
    todays = by.get(today)
    return {"levels": levels, "vwap": vwap if todays else None, "last": todays[-1] if todays else None, "signals": signals}


def room(price: float, direction: int, levels: dict) -> Optional[float]:
    """SHADOW rule: points from `price` to the nearest level in the trade's direction (CE: CPR top/bottom, pivot, R1, R2, previous high above it;
    PE: CPR top/bottom, pivot, S1, S2, previous low below it), or None when no level is that way (unlimited room). Never changes a trade."""
    rng = levels["pdh"] - levels["pdl"]
    if direction > 0:
        ahead = [x for x in (levels["top"], levels["bottom"], levels["pivot"], levels["r1"], levels["pivot"] + rng, levels["pdh"]) if x >= price]
        return min(ahead) - price if ahead else None
    ahead = [x for x in (levels["top"], levels["bottom"], levels["pivot"], levels["s1"], levels["pivot"] - rng, levels["pdl"]) if x <= price]
    return price - max(ahead) if ahead else None


def scale(und: str, price: float) -> float:
    """Price units per Nifty point: 1 for the Nifty, price / 25,000 for anything else."""
    return 1.0 if und == UNDERLYING else price / 25000


def room_ok(price: float, direction: int, levels: Optional[dict], und: str = UNDERLYING) -> bool:
    if not levels:
        return True
    pts = room(price, direction, levels)
    return pts is None or pts >= ROOM_MIN * scale(und, price)


def room_fields(price: float, direction: int, levels: Optional[dict]) -> dict:
    if not levels:
        return {}
    pts = room(price, direction, levels)
    return {"room_pts": round(pts, 2) if pts is not None else None, "room_ok": pts is None or pts >= ROOM_MIN}


def limits(und: str, price: float) -> tuple:
    """(buffer, min risk, max risk) in price units. Nifty: the tested points. Anything else: the same as a share of a 25,000 Nifty."""
    k = scale(und, price)
    return BUFFER * k, MIN_RISK * k, MAX_RISK * k


def plan(signal: dict, price: float, und: str = UNDERLYING) -> Optional[dict]:
    """Stop, risk and target (in the underlying) if entered at `price`, or None when the setup needs too wide a stop."""
    d = signal["dir"]
    buffer, least, most = limits(und, price)
    risk = max(least, d * (price - signal["extreme"]) + buffer)
    if risk > most:
        return None
    return {"stop": price - d * risk, "risk": risk, "target": price + d * TARGET_PTS * scale(und, price)}


def exit_reason(direction: int, stop: float, trade_day: dt.date, now: dt.datetime, index_price: Optional[float], und: str = UNDERLYING,
                target: Optional[float] = None) -> Optional[str]:
    if now.date() > trade_day or now.hour * 60 + now.minute >= EXIT_MIN:
        return "Square-off 15:15"
    name = "Nifty" if und == UNDERLYING else und
    if index_price is not None and direction * (index_price - stop) <= 0:
        return f"SL: {name} beyond the sweep"
    if index_price is not None and target is not None and direction * (index_price - target) >= 0:
        return f"Target: {name} reached {target:,.2f}"
    return None


def completed(candles: list, now_ts: float) -> list:
    return [c for c in candles if c["t"] + 300 <= now_ts]


# ───────────── storage ─────────────
async def ensure_schema(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS cpr_trades (
            day DATE NOT NULL, und TEXT NOT NULL DEFAULT 'NIFTY', dir INT NOT NULL, signal_time TIMESTAMPTZ NOT NULL, spot NUMERIC(12,2), stop NUMERIC(12,2), risk NUMERIC(8,2),
            contract TEXT, position_id INT, qty INT, entry_premium NUMERIC(12,2), status TEXT NOT NULL, note TEXT,
            exit_time TIMESTAMPTZ, exit_spot NUMERIC(12,2), exit_premium NUMERIC(12,2), pnl NUMERIC(12,2), PRIMARY KEY (day, und))""")
    await conn.execute("ALTER TABLE cpr_trades ADD COLUMN IF NOT EXISTS room_pts NUMERIC(8,2)")     # the shadow room check (ROOM_MIN), recorded, never traded on
    await conn.execute("ALTER TABLE cpr_trades ADD COLUMN IF NOT EXISTS room_ok BOOLEAN")
    await conn.execute("ALTER TABLE cpr_trades ADD COLUMN IF NOT EXISTS target NUMERIC(12,2)")       # the underlying target (from 5 Dec 2026)
    await conn.execute("ALTER TABLE cpr_trades ADD COLUMN IF NOT EXISTS opt_exit BOOLEAN")           # exits on the option's own day low / high, not by watch()


async def settings(pool) -> dict:
    raw = await auth.get_setting(pool, SETTINGS_KEY, "")
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    return {"paper_trade": bool(saved.get("paper_trade", True))}


async def _row(pool, day: dt.date) -> Optional[dict]:
    async with pool.acquire() as conn:
        r = await conn.fetchrow("SELECT * FROM cpr_trades WHERE day = $1 AND und = 'NIFTY'", day)
    return dict(r) if r else None


async def _claim(pool, day, sig, status, note="", spot=None, p=None) -> bool:
    """One row a day: False if today's trade is already taken."""
    async with pool.acquire() as conn:
        r = await conn.fetchrow(
            "INSERT INTO cpr_trades (day, dir, signal_time, spot, stop, risk, status, note) VALUES ($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT (day, und) DO NOTHING RETURNING day",
            day, sig["dir"], dt.datetime.fromtimestamp(sig["t"] + 300, dt.timezone.utc), spot, p and p["stop"], p and p["risk"], status, note)
    return r is not None


async def _set(pool, day, of: str = UNDERLYING, **fields) -> None:
    keys = list(fields)
    sql = ", ".join(f"{k} = ${i + 3}" for i, k in enumerate(keys))
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE cpr_trades SET {sql} WHERE day = $1 AND und = $2", day, of, *(fields[k] for k in keys))


async def owns(pool, position_id: int) -> bool:
    """Is this open position one of the strategy's (also the auto-trader's), to be exited by watch()?"""
    async with pool.acquire() as conn:
        return bool(await conn.fetchval("SELECT 1 FROM cpr_trades WHERE position_id = $1 AND status = 'OPEN' AND opt_exit IS NOT TRUE", position_id))


async def record_auto(pool, und: str, result: dict, contract: str, position_id: int, qty: int, premium: float, by_option: bool = False) -> None:
    """The auto-trader opened a position on a call from signal(): remember its stop level so watch() can exit it.
    by_option: its stop and target are on the option's own price, so watch() leaves it alone; the row still counts as the day's trade
    (no second one from check()) and reconcile() records its result."""
    when = dt.datetime.fromtimestamp(result["candle_ts"] / 1000 + 300, dt.timezone.utc)
    async with pool.acquire() as conn:
        if by_option:                        # DO NOTHING: a trade check() already opened today keeps its own row
            await conn.execute(
                "INSERT INTO cpr_trades (day, und, dir, signal_time, spot, stop, risk, contract, position_id, qty, entry_premium, status, note, target, opt_exit) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'OPEN',$13,$12,TRUE) ON CONFLICT (day, und) DO NOTHING",
                when.astimezone(autotrader.IST).date(), und, 1 if result["call"] == "BUY CE" else -1, when, result["price"], result["stop"], result["risk"],
                contract, position_id, qty, premium, result.get("target"), "Exits on the option's day low / high")
            return
        await conn.execute(
            "INSERT INTO cpr_trades (day, und, dir, signal_time, spot, stop, risk, contract, position_id, qty, entry_premium, status, note, target) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'OPEN','',$12) ON CONFLICT (day, und) DO UPDATE SET position_id = EXCLUDED.position_id, "
            "contract = EXCLUDED.contract, qty = EXCLUDED.qty, entry_premium = EXCLUDED.entry_premium, stop = EXCLUDED.stop, target = EXCLUDED.target, "
            "status = 'OPEN', note = ''",
            when.astimezone(autotrader.IST).date(), und, 1 if result["call"] == "BUY CE" else -1, when, result["price"], result["stop"], result["risk"],
            contract, position_id, qty, premium, result.get("target"))


# ───────────── one answer per symbol: Dashboard, scanner, auto-trader ─────────────
NIFTY_ONLY = "The CPR sweep runs on the Nifty only"


def describe(sym: str, und: str, candles: list, now: dt.datetime) -> dict:
    """What the rules say about one symbol now. `call` is BUY CE / BUY PE only while the signal candle is the one that just closed;
    afterwards the day's signal is described in `note`. candles: completed 5-minute candles, several sessions."""
    base = {"sym": sym, "ok": False, "rule": "cpr", "call": "WAIT", "confidence": 0, "score": None, "maxScore": None, "candle_ts": None, "note": "No candle data"}
    if not candles:
        return base
    if und != UNDERLYING:                                              # Nifty only: no stock / other index calls
        return {**base, "ok": True, "price": candles[-1]["c"], "candle_ts": candles[-1]["t"] * 1000, "note": NIFTY_ONLY}
    today = now.date()
    day = today if _ist(candles[-1]).date() == today else _ist(candles[-1]).date()
    r = evaluate(candles, day, weighted=und != UNDERLYING)
    if not r["levels"] or not r["last"]:
        return {**base, "note": "Needs the previous session's candles"}
    last = r["last"]
    out = {**base, "ok": True, "price": last["c"], "candle_ts": last["t"] * 1000, "note": "No setup yet today"}
    for s in r["signals"]:                                            # the day's first tradable signal; later ones are ignored
        p = plan(s, s["close"], und)
        if not p:
            continue
        side, at = ("CE" if s["dir"] > 0 else "PE"), _ist({"t": s["t"] + 300}).strftime("%H:%M")
        when = "Today" if day == today else day.strftime("%d %b")
        if not room_ok(s["close"], s["dir"], r["levels"], und):            # too close to the next level: no trade today
            pts = room(s["close"], s["dir"], r["levels"])
            return {**out, "note": f"{when}: {side} at {at} skipped, next level only {pts:,.1f} away"}
        levels = {"entry": s["close"], "sl": p["stop"], "tp": p["target"]}
        if s["t"] == last["t"] and day == today and now.timestamp() - (last["t"] + 300) < 300:
            return {**out, "call": f"BUY {side}", "stop": p["stop"], "risk": p["risk"], "target": p["target"], "levels": levels,
                    "note": f"New signal: stop {p['stop']:,.2f}, target {p['target']:,.2f}, else exit 15:15"}
        state = None
        for c in (c for c in candles if c["t"] > s["t"] and _ist(c).date() == day):    # the stop is checked first, as in the backtest
            far, best = (c["l"], c["h"]) if s["dir"] > 0 else (c["h"], c["l"])
            if s["dir"] * (far - p["stop"]) <= 0:
                state = "stopped out"; break
            if s["dir"] * (best - p["target"]) >= 0:
                state = "target hit"; break
        state = state or ("closed at 15:15" if day < today or now.hour * 60 + now.minute >= EXIT_MIN else f"open, stop {p['stop']:,.2f}, target {p['target']:,.2f}")
        return {**out, "levels": levels, "note": f"{when}: {side} at {at}, {state}"}
    if day != today:
        out["note"] = f"No signal on {day.strftime('%d %b')}"
    return out


async def signal(sym: str, und: Optional[str], now: Optional[dt.datetime] = None, fetch: Optional[Callable] = None) -> dict:
    if (und or sym) != UNDERLYING:          # nothing to work out, so no candle request: the broker limits them and the watchlist is long
        return {"sym": sym, "ok": True, "rule": "cpr", "call": "WAIT", "confidence": 0, "score": None, "maxScore": None, "candle_ts": None, "note": NIFTY_ONLY}
    now = now or autotrader.now_ist()
    candles = await _latest_candles(now.timestamp(), fetch) if autotrader.market_open(now) else completed(await fetch() or [], now.timestamp())
    return describe(sym, und or sym, candles, now)


# ───────────── signal -> paper order (Nifty test) ─────────────
async def _latest_candles(now_ts: float, fetch: Optional[Callable] = None) -> list:
    """Completed candles, waiting a little if the broker has not published the one that just closed (it would otherwise be seen 5 minutes late)."""
    due = int(now_ts) // 300 * 300 - 300
    candles: list = []
    for attempt in range(4):
        if attempt:
            await asyncio.sleep(CANDLE_WAIT)
        candles = completed(await (fetch or hooks["candles"])() or [], now_ts)
        if candles and candles[-1]["t"] >= due:
            break
    return candles


async def check(pool, now: Optional[dt.datetime] = None) -> Optional[str]:
    """Look at the latest completed candle; on the day's first signal record it and (if switched on) open the paper trade. Returns what happened."""
    now = now or autotrader.now_ist()
    today = now.date()
    if now.weekday() >= 5 or await _row(pool, today):
        return None
    candles = await _latest_candles(now.timestamp())
    r = evaluate(candles, today)
    if not r["signals"] or not r["last"]:
        return None
    price = r["last"]["c"]
    for sig in r["signals"]:                                          # setups needing too wide a stop are skipped, as in the backtest
        fresh = sig["t"] == r["last"]["t"]
        p = plan(sig, price if fresh else sig["close"])
        if not p:
            continue
        side = "CE" if sig["dir"] > 0 else "PE"
        at = price if fresh else sig["close"]
        if not room_ok(at, sig["dir"], r["levels"]):                          # next level too close: the day's trade is skipped
            if await _claim(pool, today, sig, "SKIPPED", f"Next level only {room(at, sig['dir'], r['levels']):,.1f} points away (under {ROOM_MIN:.0f})", at, p):
                await _set(pool, today, target=p["target"], **room_fields(at, sig["dir"], r["levels"]))
            return "skipped"
        if not fresh:
            await _claim(pool, today, sig, "MISSED", "The app was not running when the day's first signal came", sig["close"], p)
            await _set(pool, today, target=p["target"], **room_fields(sig["close"], sig["dir"], r["levels"]))
            return "missed"
        if not await _claim(pool, today, sig, "SIGNAL", "", price, p):
            return None
        await _set(pool, today, target=p["target"], **room_fields(price, sig["dir"], r["levels"]))
        text = (f"CPR sweep: BUY NIFTY {side} (paper) at Nifty {price:,.2f}, stop {p['stop']:,.2f} ({p['risk']:.0f} points), "
                f"target {p['target']:,.2f}, else exit 15:15.")
        if await _by_option(pool):
            text = f"CPR sweep: BUY NIFTY {side} (paper) at Nifty {price:,.2f}, stop and target at the option's day low / high, else exit 15:15."
        await notify.notify(pool, "calls", text, key=f"cpr:{today.isoformat()}")
        if not (await settings(pool))["paper_trade"]:
            await _set(pool, today, note="Call only: paper trading is switched off")
            return "signal"
        try:
            rules = await risk.load(pool)
            capital = await risk.capital_of(pool, rules)
            why = risk.day_broken(rules, capital, risk.day_state(await risk.today_rows(pool, today)), UNDERLYING, {})
            if why:
                raise RiskRefused(why[0])
            await _open(pool, today, sig["dir"], price, p, now, await _by_option(pool), (rules, capital))
        except RiskRefused as e:
            await _set(pool, today, status="SKIPPED", note=f"Risk rule: {e}"[:200])
            return "skipped"
        except Exception as e:
            await _set(pool, today, status="FAILED", note=str(getattr(e, "detail", e))[:200])
            return "failed"
        return "opened"
    return None


async def _by_option(pool) -> bool:
    """The auto-trade setting "exit_levels": stop and target on the option's own day low / high instead of the Nifty levels."""
    return pool is not None and (await autotrader.load_settings(pool)).get("exit_levels") == "option_day"


class RiskRefused(Exception):
    """A risk rule (risk.py) refuses the paper trade."""


async def _open(pool, today, direction, spot, p, now, by_option: bool = False, guard: Optional[tuple] = None) -> None:
    side = "CE" if direction > 0 else "PE"
    contract = autotrader.pick_contract(hooks["contracts"](UNDERLYING), spot, today, side, 1)
    lot = hooks["lot"](UNDERLYING)
    if not contract or not lot:
        raise RuntimeError("No option contract or lot size (contract list still loading?)")
    premium = None
    for _ in range(3):
        premium = await hooks["ltp"](contract["symbol"])
        if premium and premium > 0:
            break
        await asyncio.sleep(2)
    if not premium or premium <= 0:
        raise RuntimeError(f"No live price for {contract['symbol']}")
    # The premium stop / target are set so far away that nothing closes on them: the exit follows the Nifty level (watch()).
    sl, tp, setup, extra = 0.05, round(premium * 50, 2), f"Nifty stop {p['stop']:,.0f}, target {p['target']:,.0f}", {}
    if guard and risk.needs_option(guard[0]):                 # money and reward to risk on the option contract, not on the Nifty
        why = risk.option_broken(guard[0], guard[1], premium, await risk.levels_of(hooks["option_candles"], contract["symbol"], premium, now), lot)
        if why:
            raise RiskRefused(f"{why[0]} ({contract['symbol']})")
    if by_option:                  # real levels on the option's price: the paper watcher closes it, 15:15 at the latest
        lv = autotrader.option_exit_levels(await hooks["option_candles"](contract["symbol"]) or [], int(now.timestamp()) // 300 * 300, premium)
        if not lv:
            raise RuntimeError(f"No day low below {premium:.2f} for {contract['symbol']} (no candles yet, or it is at the low)")
        words = f"target {lv['target']:.2f}" if lv["target"] is not None else "no target (already at the day's high)"
        sl, tp, setup = lv["stop"], lv["target"] or tp, f"Option day low {lv['stop']:.2f}, {words}"
        extra = {"opt_exit": True, "note": setup}
    pid = await hooks["open"](pool, contract["symbol"], lot, premium, sl, tp, setup)
    await _set(pool, today, status="OPEN", contract=contract["symbol"], position_id=pid, qty=lot, entry_premium=premium, **extra)


async def watch(pool, position, premium: float, now: Optional[dt.datetime] = None, index_price: Optional[float] = None) -> None:
    """Called by the paper watcher for each open position of this strategy."""
    now = now or autotrader.now_ist()
    async with pool.acquire() as conn:
        t = await conn.fetchrow("SELECT * FROM cpr_trades WHERE position_id = $1 ORDER BY day DESC LIMIT 1", position["id"])
    if not t:
        return
    und = t["und"]
    if index_price is None:
        index_price = await hooks["ltp"](INDEX if und == UNDERLYING else und)
    why = exit_reason(t["dir"], float(t["stop"]), t["day"], now, index_price, und, float(t["target"]) if t.get("target") is not None else None)
    if not why:
        return
    pnl = await hooks["close"](pool, position["id"], premium, why)
    if pnl is None:
        return
    await _set(pool, t["day"], und, status="CLOSED", note=why, exit_time=dt.datetime.now(dt.timezone.utc), exit_spot=index_price, exit_premium=premium, pnl=pnl - 40)
    await notify.notify(pool, "paper", notify.paper_close(position["symbol"], why, premium, pnl), key=f"paperclose:{position['id']}")


async def reconcile(pool) -> None:
    """A position closed by hand (Paper page) is recorded from the history."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM cpr_trades t WHERE status = 'OPEN' AND NOT EXISTS (SELECT 1 FROM positions p WHERE p.id = t.position_id)")
        for t in rows:
            h = await conn.fetchrow("SELECT exit_price, pnl, exit_time, reason FROM history WHERE source IN ('cpr', 'auto') AND symbol = $1 AND exit_time >= $2 ORDER BY exit_time DESC LIMIT 1",
                                    t["contract"], t["signal_time"])
            await conn.execute("UPDATE cpr_trades SET status='CLOSED', note=$2, exit_time=$3, exit_premium=$4, pnl=$5 WHERE day=$1 AND und=$6", t["day"],
                               (h["reason"] if h else "Closed outside the strategy") + (f" · {t['note']}" if t.get("opt_exit") and t["note"] else ""), h and h["exit_time"], h and h["exit_price"], h and float(h["pnl"]) - 40, t["und"])


async def cpr_loop(pool) -> None:
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time()))      # a few seconds after each 5-minute candle closes
            now = autotrader.now_ist()
            minute = now.hour * 60 + now.minute
            if now.weekday() < 5 and FIRST_MIN + 5 <= minute <= LAST_MIN + 6:
                await check(pool, now)
            await reconcile(pool)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] CPR strategy: {e}")
            await asyncio.sleep(60)


# ───────────── endpoints ─────────────
class CprSettings(BaseModel):
    paper_trade: bool


def _plain(r) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else float(v) if v is not None and k in
                ("spot", "stop", "risk", "entry_premium", "exit_spot", "exit_premium", "pnl", "room_pts", "target") else v) for k, v in dict(r).items()}


@router.get("")
async def status(request: Request):
    pool = request.app.state.pool
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM cpr_trades WHERE und = 'NIFTY' ORDER BY day DESC LIMIT 200")
    levels = vwap = last = None
    try:
        now = autotrader.now_ist()
        candles = completed(await hooks["candles"]() or [], now.timestamp())
        if candles:
            day = now.date() if any(_ist(c).date() == now.date() for c in candles) else _ist(candles[-1]).date()
            r = evaluate(candles, day)
            levels, vwap, last = r["levels"], r["vwap"], r["last"]
    except Exception as e:
        print(f"[WARN] CPR levels: {e}")
    trades = [{**_plain(r), "old_rules": r["day"] < RULES_SINCE} for r in rows]
    closed = [t for t in trades if t["status"] == "CLOSED" and t["pnl"] is not None and not t["old_rules"]]     # the count restarts with the new rules
    old = [t for t in trades if t["status"] == "CLOSED" and t["pnl"] is not None and t["old_rules"]]
    return {"settings": await settings(pool), "exit_levels": (await autotrader.load_settings(pool)).get("exit_levels"), "levels": levels, "vwap": vwap, "price": last and last["c"], "asof": last and _ist(last).isoformat(),
            "trades": trades[:30], "stats": {"closed": len(closed), "wins": sum(1 for t in closed if t["pnl"] > 0),
                                            "pnl": round(sum(t["pnl"] for t in closed), 2), "target": TARGET_TRADES,
                                            "old": len(old), "old_pnl": round(sum(t["pnl"] for t in old), 2)},
            "rules": {"buffer": BUFFER, "min_risk": MIN_RISK, "max_risk": MAX_RISK, "target": TARGET_PTS, "room_min": ROOM_MIN, "since": RULES_SINCE.isoformat()}}


@router.get("/signal")
async def symbol_signal(symbol: str):
    return await hooks["signal"](symbol.strip().upper()[:40])


@router.post("/settings")
async def save_settings(body: CprSettings, request: Request):
    await auth.set_setting(request.app.state.pool, SETTINGS_KEY, json.dumps(body.model_dump()))
    return body.model_dump()
