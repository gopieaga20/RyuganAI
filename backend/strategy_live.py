"""A saved Backtest-page strategy run live as PAPER option trades on the Nifty (never a broker order).

The owner picks one saved setting (Backtest page, "Saved settings") as the strategy of the auto paper-trading; it is copied here, so editing the saved setting
later changes nothing until it is picked again. While one is picked, the auto-trader no longer acts on the CPR sweep call (main._auto_signal says WAIT) and this
module trades instead, whenever the auto paper-trading switch is on. Every 30 seconds in market hours the backtest engine itself (cpr_backtest.simulate) replays today's 5-minute candles, the forming one
included, so a live trade is the trade the chart and the backtest show. A trade the engine has opened that is not in strat_trades yet is entered as an
at-the-money option (1 lot x lots) at the live price; a trade the engine has closed is closed the same way. Rules:
  - the signal candle must have closed (a forming candle never makes a signal); an exit by a candle's close (VWAP flip) waits for that candle to close;
  - an entry found more than ~1.5 candles after its candle started (the app was not running) is recorded as MISSED, not entered late;
  - 5-minute candles only, no sector check (both need data the live loop does not fetch); still open at 15:15 -> square-off.
The CPR sweep paper test (cpr_sweep.py) keeps running on its own switch; the two can hold a position at the same time.

Approve (Backtest page): the saved setting is picked as above, the auto paper-trading switch is turned on, and its signals are also sent to Telegram
for every symbol of the scan list (alerts(); the standing VWAP + S/R alerts pause meanwhile). Virtual money and messages only.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

import auth
import autotrader
import cpr_backtest as cb
import cpr_sweep as cs
import notify
import signal_followup
import vwap_sr

router = APIRouter(prefix="/api/strategy")
SOURCE, UNDERLYING = "strat", "NIFTY"
KEY = "strategy_live"
NO_STOP = 0.05                         # the premium stop of a position whose exit follows the Nifty: out of reach, the paper watcher leaves it alone
TICK_SECONDS = 30
STALE_ENTRY = 90                       # seconds after the entry candle's end during which a trade is still entered
FIRST_MIN, LAST_MIN = 9 * 60 + 15, 15 * 60 + 20
LIVE_TF = (1, 3, 5)                    # candle minutes a saved setting can run on
ALERT_FRESH = 180                      # seconds after its entry candle began during which an approved signal is still sent
hooks: dict = {"open": None, "candles": None}   # set by main.py: open: async (pool, symbol, qty, premium, sl, tp, setup) -> position id; candles: async (symbol, minutes) -> candles; the rest comes from cpr_sweep.hooks
_active: dict = {"loaded": False, "name": None, "cfg": None, "tf": 5, "approved": False}


# ───────────── storage ─────────────
async def ensure_schema(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS strat_trades (
            day DATE NOT NULL, entry_t BIGINT NOT NULL, preset TEXT, dir INT NOT NULL, signal_t BIGINT, spot NUMERIC(12,2), stop NUMERIC(12,2), target NUMERIC(12,2),
            contract TEXT, position_id INT, qty INT, entry_premium NUMERIC(12,2), status TEXT NOT NULL, note TEXT,
            exit_time TIMESTAMPTZ, exit_spot NUMERIC(12,2), exit_premium NUMERIC(12,2), pnl NUMERIC(12,2), PRIMARY KEY (day, entry_t))""")
    await conn.execute("ALTER TABLE strat_trades ADD COLUMN IF NOT EXISTS opt_exit BOOLEAN NOT NULL DEFAULT FALSE")    # exits on the option's day low / high


async def load(pool) -> dict:
    raw = await auth.get_setting(pool, KEY, "")
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    cfg = saved.get("cfg") or {}
    out = {"enabled": bool(saved.get("enabled")), "name": saved.get("name"), "cfg": cfg, "lots": max(1, int(cfg.get("lots") or 1)), "lot_qty": max(0, int(cfg.get("lot_qty") or 0)),
           "approved": bool(saved.get("enabled") and saved.get("approved"))}
    try:
        _active.update(loaded=True, name=out["name"] if out["enabled"] else None, cfg=to_settings(out["cfg"]) if out["enabled"] and out["cfg"] else None,
                       tf=int(cfg.get("tf") or 5), approved=out["approved"])
    except Exception:
        _active.update(loaded=True, name=None, cfg=None, tf=5, approved=False)
    return out


def to_settings(saved: dict) -> cb.Settings:
    """A saved page state (the Backtest page's formState) -> the engine's Settings, checked like a backtest request."""
    keys = set(cb.BacktestReq.model_fields)
    today = autotrader.now_ist().date()
    req = cb.BacktestReq(symbols=["NIFTY 50"], start=today, end=today, **{k: v for k, v in saved.items() if k in keys and k not in ("symbols", "start", "end")})
    if req.tf not in LIVE_TF:
        raise ValueError("Only 1, 3 or 5-minute candles can run live (this setting uses %d-minute candles)." % req.tf)
    if req.sectors != "off":
        raise ValueError("The sector check cannot run live yet: set it to off in the saved setting.")
    return req.settings()


def selected() -> bool:
    """Has a saved setting been picked for the auto-trader (so it must not trade the CPR sweep call)?"""
    return _active["cfg"] is not None


def approved() -> bool:
    """Is the picked setting an approved one (its signals go to Telegram too)?"""
    return _active["cfg"] is not None and _active["approved"]


vwap_sr.hooks["approved"] = approved


async def active_cfg(pool) -> Optional[tuple]:
    """(name, Settings) of the running strategy, for the chart; None when off."""
    if not _active["loaded"]:
        await load(pool)
    return (_active["name"], _active["cfg"]) if _active["cfg"] is not None else None


def _plain(r) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else float(v) if v is not None and k in
                ("spot", "stop", "target", "entry_premium", "exit_spot", "exit_premium", "pnl") else v) for k, v in dict(r).items()}


# ───────────── the engine's view of today ─────────────
def todays_trades(candles: list, lot: int, cfg: cb.Settings, now: dt.datetime, bar: int = 300, und: str = UNDERLYING) -> list:
    """Today's trades from the engine, each with `final` (its exit is certain: a stop / target touched, or 15:15) and `open` (it has not exited yet).
    A trade whose signal candle is still forming is left out."""
    if not candles:
        return []
    forming = candles[-1]["t"] if candles[-1]["t"] + bar > now.timestamp() else None
    today = now.date()
    out = []
    for t in cb.simulate(candles, und, lot, 0.0, today, today, cfg)["trades"]:
        if t["signal_t"] == forming:
            continue
        end = t["why"] == "end of data"
        flip = t["why"] == "VWAP flip" and t["exit_t"] == forming                  # decided by a close that has not happened yet
        out.append({**t, "open": end or flip, "final": not (end or flip)})
    return out


async def _fetch(now: dt.datetime) -> list:
    return await cs.hooks["candles"]() or []


async def tick(pool, now: Optional[dt.datetime] = None) -> list:
    """One look at today: enter the trades the engine has opened, close the ones it has closed. Returns what happened."""
    now = now or autotrader.now_ist()
    s = await load(pool)
    minute = now.hour * 60 + now.minute
    if not s["enabled"] or not s["cfg"] or now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN:
        return []
    auto = await autotrader.load_settings(pool)
    if not auto["enabled"]:                                                       # the auto paper-trading switch
        return []
    by_option = auto.get("exit_levels") == "option_day"
    cfg = _active["cfg"]
    lot = cs.hooks["lot"](UNDERLYING)
    tf = _active["tf"]
    bar = tf * 60
    candles = await _fetch(now) if tf == 5 else (await hooks["candles"]("NIFTY 50", tf) or [])
    if not cfg or not lot or not candles or cs._ist(candles[-1]).date() != now.date():
        return []
    today, did = now.date(), []
    async with pool.acquire() as conn:
        rows = {int(r["entry_t"]): dict(r) for r in await conn.fetch("SELECT * FROM strat_trades WHERE day = $1", today)}
    for t in todays_trades(candles, lot, cfg, now, bar):
        row = rows.get(t["entry_t"])
        if row is None:
            if now.timestamp() - (t["entry_t"] + bar) > STALE_ENTRY:
                await _record(pool, today, t, s, "MISSED", "The app was not running when this trade began")
                did.append("missed")
                continue
            if cfg.strategy not in vwap_sr.STRATEGIES and any(r["status"] == "OPEN" and r.get("opt_exit") for r in rows.values()):      # one option position at a time (vwap_sr: one CE and one PE)
                await _record(pool, today, t, s, "SKIPPED", "The previous option position was still open")
                did.append("skipped")
                continue
            did.append(await _enter(pool, today, t, s, now, by_option))
        elif row["status"] == "OPEN" and t["final"] and not row.get("opt_exit"):
            did.append(await _exit(pool, row, t, now, t["why"]))
    for row in rows.values():                                                      # square-off, whatever the engine says
        if row["status"] == "OPEN" and minute >= cs.EXIT_MIN:
            did.append(await _exit(pool, row, None, now, "Square-off 15:15"))
    return [d for d in did if d]


async def _record(pool, today, t, s, status, note, **extra) -> None:
    fields = {"day": today, "entry_t": t["entry_t"], "preset": s["name"], "dir": t["dir"], "signal_t": t["signal_t"], "spot": t["entry"], "stop": t["stop"],
              "target": t["target"], "status": status, "note": note, **extra}
    keys = list(fields)
    async with pool.acquire() as conn:
        await conn.execute(f"INSERT INTO strat_trades ({', '.join(keys)}) VALUES ({', '.join(f'${i + 1}' for i in range(len(keys)))}) ON CONFLICT (day, entry_t) DO NOTHING",
                           *(fields[k] for k in keys))


async def _set(pool, day, entry_t, **fields) -> None:
    keys = list(fields)
    sql = ", ".join(f"{k} = ${i + 3}" for i, k in enumerate(keys))
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE strat_trades SET {sql} WHERE day = $1 AND entry_t = $2", day, entry_t, *(fields[k] for k in keys))


async def _enter(pool, today, t, s, now, by_option: bool = False) -> Optional[str]:
    side = "CE" if t["dir"] > 0 else "PE"
    try:
        contract = autotrader.pick_contract(cs.hooks["contracts"](UNDERLYING), t["entry"], today, side, 1)
        lot = cs.hooks["lot"](UNDERLYING)
        if not contract or not lot:
            raise RuntimeError("No option contract or lot size (contract list still loading?)")
        premium = None
        for _ in range(3):
            premium = await cs.hooks["ltp"](contract["symbol"])
            if premium and premium > 0:
                break
            await asyncio.sleep(2)
        if not premium or premium <= 0:
            raise RuntimeError(f"No live price for {contract['symbol']}")
        qty = s["lot_qty"] * s["lots"] if s.get("lot_qty") else lot * s["lots"]
        tgt = f", target {t['target']:,.0f}" if t["target"] is not None else ""
        sl, tp, setup = NO_STOP, round(premium * 50, 2), f"{s['name']}: Nifty stop {t['stop']:,.0f}{tgt}"
        terms = f"stop {t['stop']:,.2f}" + (f", target {t['target']:,.2f}" if t["target"] is not None else "")
        if by_option:
            candles = await cs.hooks["option_candles"](contract["symbol"]) or []
            lv = autotrader.option_exit_levels(candles, int(now.timestamp()) // 300 * 300, premium)
            if not lv:
                raise RuntimeError(f"No day low below {premium:.2f} for {contract['symbol']} (no candles yet, or it is at the low)")
            sl, tp = lv["stop"], lv["target"] or tp
            words = f"target {lv['target']:.2f}" if lv["target"] is not None else "no target (already at the day's high)"
            setup, terms = f"{s['name']}: option day low {sl:.2f}, {words}", f"option stop {sl:.2f}, {words}"
        pid = await hooks["open"](pool, contract["symbol"], qty, premium, sl, tp, setup)
    except Exception as e:
        await _record(pool, today, t, s, "FAILED", str(getattr(e, "detail", e))[:200])
        return "failed"
    await _record(pool, today, t, s, "OPEN", "", contract=contract["symbol"], position_id=pid, qty=qty, entry_premium=premium, **({"opt_exit": True} if by_option else {}))
    await notify.notify(pool, "calls", f"{s['name']}: BUY NIFTY {side} (paper) near Nifty {t['entry']:,.2f}, {terms}, else exit 15:15.", key=f"strat:{today.isoformat()}:{t['entry_t']}")
    return "opened"


async def _exit(pool, row, t, now, why) -> Optional[str]:
    price = await cs.hooks["ltp"](row["contract"]) if row.get("contract") else None
    if not price or price <= 0:
        return None                                                              # try again on the next tick
    pnl = await cs.hooks["close"](pool, row["position_id"], price, why)
    spot = t["exit"] if t else None
    if pnl is None:                                                              # closed by hand meanwhile: reconcile() fills the numbers
        return None
    await _set(pool, row["day"], row["entry_t"], status="CLOSED", note=why, exit_time=dt.datetime.now(dt.timezone.utc), exit_spot=spot, exit_premium=price, pnl=pnl - 40)
    await notify.notify(pool, "paper", notify.paper_close(row["contract"], why, price, pnl), key=f"paperclose:{row['position_id']}")
    return "closed"


async def reconcile(pool) -> None:
    """A position closed by hand (Paper page) is recorded from the history."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM strat_trades t WHERE status = 'OPEN' AND NOT EXISTS (SELECT 1 FROM positions p WHERE p.id = t.position_id)")
        for t in rows:
            h = await conn.fetchrow("SELECT exit_price, pnl, exit_time, reason FROM history WHERE source = $3 AND symbol = $1 AND exit_time >= $2 ORDER BY exit_time DESC LIMIT 1",
                                    t["contract"], dt.datetime.fromtimestamp(t["entry_t"], dt.timezone.utc), SOURCE)
            await conn.execute("UPDATE strat_trades SET status='CLOSED', note=$3, exit_time=$4, exit_premium=$5, pnl=$6 WHERE day=$1 AND entry_t=$2", t["day"], t["entry_t"],
                               h["reason"] if h else "Closed outside the strategy", h and h["exit_time"], h and h["exit_price"], h and float(h["pnl"]) - 40)


async def strat_loop(pool) -> None:
    while True:
        try:
            await asyncio.sleep(TICK_SECONDS)
            await tick(pool)
            await reconcile(pool)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] Saved strategy: {e}")
            await asyncio.sleep(60)


# ───────────── Telegram signals of an approved setting ─────────────
def alert_text(name: str, symbol: str, t: dict, tf: int) -> str:
    side = "CE" if t["dir"] > 0 else "PE"
    at = dt.datetime.fromtimestamp(t["entry_t"], autotrader.IST).strftime("%H:%M")
    lines = [f"APPROVED STRATEGY: {name}"]
    if t.get("rule") in vwap_sr.HEADINGS:
        lines.append(vwap_sr.HEADINGS[t["rule"]])
    lines += [f"BUY {side} · {symbol}", f"Entry near {t['entry']:,.2f} at {at} ({tf}-minute candles)", f"Stop {t['stop']:,.2f}",
              f"Target {t['target']:,.2f}" if t["target"] is not None else "Target: none (exit 15:15)",
              "A signal only, not a recommendation. No real order was placed."]
    return "\n".join(lines)


async def alerts(pool, now: Optional[dt.datetime] = None) -> list:
    """Send the approved setting's new entries for every symbol of the scan list. Returns [(symbol, trade)] sent."""
    now = now or autotrader.now_ist()
    await load(pool)
    minute = now.hour * 60 + now.minute
    if not approved() or now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN or not await notify.wanted(pool, "approved"):
        return []
    cfg, tf, name = _active["cfg"], _active["tf"], _active["name"]
    sent = []
    for symbol in (await autotrader.load_settings(pool))["universe"]:
        try:
            candles = await hooks["candles"](symbol, tf) or []
            if not candles or cs._ist(candles[-1]).date() != now.date():
                continue
            und = autotrader.underlying_of(symbol) or symbol.strip().upper()
            for t in await asyncio.to_thread(todays_trades, candles, 1, cfg, now, tf * 60, und):
                if not 0 <= now.timestamp() - t["entry_t"] <= ALERT_FRESH:
                    continue
                if await notify.notify(pool, "approved", alert_text(name, symbol, t, tf), key=f"approved:{symbol}:{t['entry_t']}:{t['dir']}"):
                    sent.append((symbol, t))
                    await signal_followup.register(pool, f"approved:{symbol}:{t['entry_t']}:{t['dir']}", "approved strategy", symbol, t["dir"], t["entry"], t["stop"], t["target"], t["entry_t"])
        except Exception as e:                                                    # one bad symbol must never stop the others
            print(f"[WARN] Approved strategy alert {symbol}: {e}")
    return sent


async def alert_loop(pool) -> None:
    """Just after every 1-minute candle."""
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time(), every=60, settle=5))
            await alerts(pool)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] Approved strategy alerts: {e}")
            await asyncio.sleep(60)


# ───────────── endpoints ─────────────
class EnableBody(BaseModel):
    enabled: bool
    preset: Optional[str] = None
    approve: bool = False               # the Backtest page's Approve: auto paper-trading on, signals to Telegram


@router.get("")
async def status(request: Request):
    pool = request.app.state.pool
    s = await load(pool)
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM strat_trades ORDER BY day DESC, entry_t DESC LIMIT 60")
    trades = [_plain(r) for r in rows]
    closed = [t for t in trades if t["status"] == "CLOSED" and t["pnl"] is not None]
    return {"enabled": s["enabled"], "name": s["name"], "approved": s["approved"], "lots": s["lots"], "auto_on": bool((await autotrader.load_settings(pool))["enabled"]), "trades": trades[:30],
            "stats": {"closed": len(closed), "wins": sum(1 for t in closed if t["pnl"] > 0), "pnl": round(sum(t["pnl"] for t in closed), 2)},
            "summary": cb_text(s["cfg"]) if s["enabled"] else None}


def cb_text(cfg: dict) -> str:
    bits = [str(cfg.get("strategy", "cpr")).replace("_", " ")]
    for k in ("stop_mode", "target_mode", "trail_mode"):
        if cfg.get(k):
            bits.append(f"{k.split('_')[0]} {cfg[k]}")
    return " · ".join(bits)


@router.post("/enable")
async def enable(body: EnableBody, request: Request):
    pool = request.app.state.pool
    if not body.enabled:
        old = await load(pool)
        await auth.set_setting(pool, KEY, json.dumps({**old, "enabled": False, "approved": False}))
        await load(pool)
        return {"enabled": False}
    user = await auth.user_for_request(pool, request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in first.")
    if not body.preset:
        raise HTTPException(status_code=422, detail="Pick a saved setting.")
    found = next((p for p in await cb._presets(pool, user) if p.get("name") == body.preset), None)
    if not found:
        raise HTTPException(status_code=404, detail="No saved setting with that name.")
    try:
        to_settings(found["settings"])
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(getattr(e, "errors", lambda: None)() or e)[:300])
    await auth.set_setting(pool, KEY, json.dumps({"enabled": True, "name": body.preset, "cfg": found["settings"], "approved": body.approve}))
    await load(pool)
    if not body.approve:
        return {"enabled": True, "name": body.preset}
    auto = await autotrader.save_settings(pool, {"enabled": True})
    telegram = "on" if await notify.wanted(pool, "approved") else "not set up" if not notify.configured() else "off"
    return {"enabled": True, "name": body.preset, "approved": True, "auto_on": bool(auto["enabled"]), "telegram": telegram, "symbols": len(auto["universe"])}
