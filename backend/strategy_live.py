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
MAX_OPEN = 2                           # strategy positions open at once, across all running strategies (changeable: POST /api/strategy/limits)
MAX_STRATEGIES = 6
_active: dict = {"loaded": False, "list": [], "max_open": MAX_OPEN}   # list: the running strategies, each {name, cfg (saved page state), settings (engine), tf, lots, lot_qty, approved}


# ───────────── storage ─────────────
async def ensure_schema(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS strat_trades (
            day DATE NOT NULL, entry_t BIGINT NOT NULL, preset TEXT, dir INT NOT NULL, signal_t BIGINT, spot NUMERIC(12,2), stop NUMERIC(12,2), target NUMERIC(12,2),
            contract TEXT, position_id INT, qty INT, entry_premium NUMERIC(12,2), status TEXT NOT NULL, note TEXT,
            exit_time TIMESTAMPTZ, exit_spot NUMERIC(12,2), exit_premium NUMERIC(12,2), pnl NUMERIC(12,2), PRIMARY KEY (day, entry_t))""")
    await conn.execute("ALTER TABLE strat_trades ADD COLUMN IF NOT EXISTS opt_exit BOOLEAN NOT NULL DEFAULT FALSE")    # exits on the option's day low / high
    # several strategies run at once, so two of them may enter in the same minute: the key includes the strategy
    cols = await conn.fetchval("SELECT count(*) FROM information_schema.key_column_usage WHERE table_name = 'strat_trades' AND constraint_name = 'strat_trades_pkey'")
    if cols == 2:
        await conn.execute("UPDATE strat_trades SET preset = '' WHERE preset IS NULL")
        await conn.execute("ALTER TABLE strat_trades ALTER COLUMN preset SET DEFAULT ''")
        await conn.execute("ALTER TABLE strat_trades ALTER COLUMN preset SET NOT NULL")
        await conn.execute("ALTER TABLE strat_trades DROP CONSTRAINT strat_trades_pkey")
        await conn.execute("ALTER TABLE strat_trades ADD PRIMARY KEY (day, entry_t, preset)")


async def load(pool) -> dict:
    """The running strategies from the settings (a single one saved by the earlier version counts as a list of one)."""
    raw = await auth.get_setting(pool, KEY, "")
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    items = saved.get("strategies")
    if items is None and saved.get("enabled") and saved.get("name"):
        items = [{"name": saved["name"], "cfg": saved.get("cfg") or {}, "approved": bool(saved.get("approved"))}]
    running = []
    for it in items or []:
        cfg = it.get("cfg") or {}
        try:
            running.append({"name": it.get("name"), "cfg": cfg, "approved": bool(it.get("approved")), "settings": to_settings(cfg), "tf": int(cfg.get("tf") or 5),
                            "lots": max(1, int(cfg.get("lots") or 1)), "lot_qty": max(0, int(cfg.get("lot_qty") or 0))})
        except Exception:
            continue                                                              # a setting that no longer checks out is not run
    try:
        max_open = max(1, min(10, int(saved.get("max_open", MAX_OPEN))))
    except (TypeError, ValueError):
        max_open = MAX_OPEN
    _active.update(loaded=True, list=running, max_open=max_open)
    first = running[0] if running else None
    return {"enabled": bool(running), "name": first and first["name"], "cfg": first and first["cfg"], "approved": any(r["approved"] for r in running),
            "strategies": running, "max_open": max_open}


async def _store(pool, running: list, max_open: int) -> None:
    await auth.set_setting(pool, KEY, json.dumps({"strategies": [{"name": r["name"], "cfg": r["cfg"], "approved": r["approved"]} for r in running], "max_open": max_open}))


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
    return bool(_active["list"])


def approved() -> bool:
    """Is a picked setting an approved one (its signals go to Telegram too)?"""
    return any(r["approved"] for r in _active["list"])


vwap_sr.hooks["approved"] = approved


async def active_cfg(pool) -> Optional[tuple]:
    """(name, Settings) of the first running strategy, for the chart; None when off."""
    if not _active["loaded"]:
        await load(pool)
    return (_active["list"][0]["name"], _active["list"][0]["settings"]) if _active["list"] else None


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
    """One look at today for every running strategy: enter the trades the engine has opened, close the ones it has closed. Returns what happened.
    At most max_open strategy positions are open at once, whichever strategies they belong to; a signal that comes while that many are open is recorded as skipped."""
    now = now or autotrader.now_ist()
    s = await load(pool)
    minute = now.hour * 60 + now.minute
    if not s["strategies"] or now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN:
        return []
    auto = await autotrader.load_settings(pool)
    if not auto["enabled"]:                                                       # the auto paper-trading switch
        return []
    by_option = auto.get("exit_levels") == "option_day"
    lot = cs.hooks["lot"](UNDERLYING)
    today, did, fetched = now.date(), [], {}
    async with pool.acquire() as conn:
        allrows = [dict(r) for r in await conn.fetch("SELECT * FROM strat_trades WHERE day = $1", today)]
    for e in s["strategies"]:
        cfg, tf = e["settings"], e["tf"]
        if cfg.strategy in vwap_sr.STOCK_STRATEGIES:                              # made for stocks: Telegram signals only, never an auto trade on the Nifty
            continue
        bar = tf * 60
        if tf not in fetched:
            fetched[tf] = await _fetch(now) if tf == 5 else (await hooks["candles"]("NIFTY 50", tf) or [])
        candles = fetched[tf]
        if not lot or not candles or cs._ist(candles[-1]).date() != now.date():
            continue
        rows = {int(r["entry_t"]): r for r in allrows if r["preset"] == e["name"]}
        for t in todays_trades(candles, lot, cfg, now, bar):
            row = rows.get(t["entry_t"])
            if row is None:
                if now.timestamp() - (t["entry_t"] + bar) > STALE_ENTRY:
                    await _record(pool, today, t, e, "MISSED", "The app was not running when this trade began")
                    did.append("missed")
                    continue
                if cfg.strategy not in vwap_sr.STRATEGIES and any(r["status"] == "OPEN" and r.get("opt_exit") for r in rows.values()):      # one option position at a time (vwap_sr: one CE and one PE)
                    await _record(pool, today, t, e, "SKIPPED", "The previous option position was still open")
                    did.append("skipped")
                    continue
                open_now = sum(1 for r in allrows if r["status"] == "OPEN")
                if open_now >= s["max_open"]:
                    await _record(pool, today, t, e, "SKIPPED", f"{open_now} strategy positions were already open (the limit is {s['max_open']})")
                    did.append("skipped")
                    continue
                result = await _enter(pool, today, t, e, now, by_option)
                if result == "opened":
                    allrows.append({"status": "OPEN", "preset": e["name"], "entry_t": t["entry_t"], "opt_exit": by_option})
                did.append(result)
            elif row["status"] == "OPEN" and t["final"] and not row.get("opt_exit"):
                result = await _exit(pool, row, t, now, t["why"])
                did.append(result)
                if result == "closed":
                    row["status"] = "CLOSED"
    for row in allrows:                                                            # square-off, whatever the engine says
        if row["status"] == "OPEN" and minute >= cs.EXIT_MIN and row.get("position_id") is not None:
            did.append(await _exit(pool, row, None, now, "Square-off 15:15"))
    return [d for d in did if d]


async def _record(pool, today, t, s, status, note, **extra) -> None:
    fields = {"day": today, "entry_t": t["entry_t"], "preset": s["name"], "dir": t["dir"], "signal_t": t["signal_t"], "spot": t["entry"], "stop": t["stop"],
              "target": t["target"], "status": status, "note": note, **extra}
    keys = list(fields)
    async with pool.acquire() as conn:
        await conn.execute(f"INSERT INTO strat_trades ({', '.join(keys)}) VALUES ({', '.join(f'${i + 1}' for i in range(len(keys)))}) ON CONFLICT (day, entry_t, preset) DO NOTHING",
                           *(fields[k] for k in keys))


async def _set(pool, day, entry_t, preset, **fields) -> None:
    keys = list(fields)
    sql = ", ".join(f"{k} = ${i + 4}" for i, k in enumerate(keys))
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE strat_trades SET {sql} WHERE day = $1 AND entry_t = $2 AND preset = $3", day, entry_t, preset, *(fields[k] for k in keys))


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
    await notify.notify(pool, "calls", f"{s['name']}: BUY NIFTY {side} (paper) near Nifty {t['entry']:,.2f}, {terms}, else exit 15:15.", key=f"strat:{s['name']}:{today.isoformat()}:{t['entry_t']}")
    return "opened"


async def _exit(pool, row, t, now, why) -> Optional[str]:
    price = await cs.hooks["ltp"](row["contract"]) if row.get("contract") else None
    if not price or price <= 0:
        return None                                                              # try again on the next tick
    pnl = await cs.hooks["close"](pool, row["position_id"], price, why)
    spot = t["exit"] if t else None
    if pnl is None:                                                              # closed by hand meanwhile: reconcile() fills the numbers
        return None
    await _set(pool, row["day"], row["entry_t"], row["preset"], status="CLOSED", note=why, exit_time=dt.datetime.now(dt.timezone.utc), exit_spot=spot, exit_premium=price, pnl=pnl - 40)
    await notify.notify(pool, "paper", notify.paper_close(row["contract"], why, price, pnl), key=f"paperclose:{row['position_id']}")
    return "closed"


async def reconcile(pool) -> None:
    """A position closed by hand (Paper page) is recorded from the history."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM strat_trades t WHERE status = 'OPEN' AND NOT EXISTS (SELECT 1 FROM positions p WHERE p.id = t.position_id)")
        for t in rows:
            h = await conn.fetchrow("SELECT exit_price, pnl, exit_time, reason FROM history WHERE source = $3 AND symbol = $1 AND exit_time >= $2 ORDER BY exit_time DESC LIMIT 1",
                                    t["contract"], dt.datetime.fromtimestamp(t["entry_t"], dt.timezone.utc), SOURCE)
            await conn.execute("UPDATE strat_trades SET status='CLOSED', note=$3, exit_time=$4, exit_premium=$5, pnl=$6 WHERE day=$1 AND entry_t=$2 AND preset=$7", t["day"], t["entry_t"],
                               h["reason"] if h else "Closed outside the strategy", h and h["exit_time"], h and h["exit_price"], h and float(h["pnl"]) - 40, t["preset"])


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
def alert_text(name: str, symbol: str, t: dict, tf: int, agree: tuple = ()) -> str:
    side = "CE" if t["dir"] > 0 else "PE"
    at = dt.datetime.fromtimestamp(t["entry_t"], autotrader.IST).strftime("%H:%M")
    lines = [f"APPROVED STRATEGY: {name}"]
    if t.get("rule") in vwap_sr.HEADINGS:
        lines.append(vwap_sr.HEADINGS[t["rule"]])
    lines += [f"BUY {side} · {symbol}", f"Entry near {t['entry']:,.2f} at {at} ({tf}-minute candles)", f"Stop {t['stop']:,.2f}",
              f"Target {t['target']:,.2f}" if t["target"] is not None else "Target: none (exit 15:15)"]
    if agree:
        lines.append(f"Also signalled the same way today by: {', '.join(agree)}")
    lines.append("A signal only, not a recommendation. No real order was placed.")
    return "\n".join(lines)


INDEX_NAMES = ("NIFTY", "BANKNIFTY", "SENSEX")
ALERT_LAST = "approved.last"                                                   # app_settings: what the last alert look found


async def alerts(pool, now: Optional[dt.datetime] = None) -> list:
    """Send every approved strategy's new entries for every symbol of the scan list (stocks and indices alike), each alert with its strategy's name (and which other
    running strategies signalled the same way today on that symbol). Symbol by symbol, so one slow broker answer never holds up the others. A strategy made for
    stocks leaves the indices out. What the last look found is kept (ALERT_LAST), so a missing alert can be explained. Returns [(strategy, symbol, trade)] sent."""
    now = now or autotrader.now_ist()
    s = await load(pool)
    minute = now.hour * 60 + now.minute
    running = [e for e in s["strategies"] if e["approved"]]
    if not running or now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN or not await notify.wanted(pool, "approved"):
        return []
    universe = (await autotrader.load_settings(pool))["universe"]
    sent, no_data, failed = [], [], []
    for symbol in universe:
        und = autotrader.underlying_of(symbol) or symbol.strip().upper()
        found: dict = {}                                                          # strategy -> today's trades on this symbol
        for e in running:
            if und in INDEX_NAMES and e["settings"].strategy in vwap_sr.STOCK_STRATEGIES:
                continue
            try:
                candles = await hooks["candles"](symbol, e["tf"]) or []
                if not candles:
                    no_data.append(symbol)
                    continue
                if cs._ist(candles[-1]).date() != now.date():
                    continue
                found[e["name"]] = await asyncio.to_thread(todays_trades, candles, 1, e["settings"], now, e["tf"] * 60, und)
            except Exception as err:                                              # one bad symbol must never stop the others
                failed.append(symbol)
                print(f"[WARN] Approved strategy alert {e['name']} {symbol}: {err}")
        tfs = {e["name"]: e["tf"] for e in running}
        for name, trades in found.items():
            for t in trades:
                if not 0 <= now.timestamp() - t["entry_t"] <= ALERT_FRESH:
                    continue
                agree = tuple(sorted(n for n, ts in found.items() if n != name and any(x["dir"] == t["dir"] for x in ts)))
                key = f"approved:{name}:{symbol}:{t['entry_t']}:{t['dir']}"
                try:
                    if await notify.notify(pool, "approved", alert_text(name, symbol, t, tfs[name], agree), key=key):
                        sent.append((name, symbol, t))
                        await signal_followup.register(pool, key, f"approved: {name}", symbol, t["dir"], t["entry"], t["stop"], t["target"], t["entry_t"])
                except Exception as err:
                    print(f"[WARN] Approved strategy alert {name} {symbol}: {err}")
    try:
        await auth.set_setting(pool, ALERT_LAST, json.dumps({"day": now.date().isoformat(), "at": now.strftime("%H:%M"), "strategies": len(running), "symbols": len(universe),
                                                              "no_candles": sorted(set(no_data))[:20], "failed": sorted(set(failed))[:20], "sent": len(sent)}))
    except Exception:
        pass                                                                      # only a diagnostic
    return sent


async def scan_call(symbol: str, now: Optional[dt.datetime] = None) -> dict:
    """The scanner's answer for one symbol while strategies are picked: a call (confidence 100) only when a picked strategy has an entry open on it, in the
    same rules as the alerts (approved strategies only; a stock strategy leaves the indices out). Otherwise WAIT with the reason."""
    now = now or autotrader.now_ist()
    und = autotrader.underlying_of(symbol) or symbol.strip().upper()
    base = {"sym": symbol, "ok": True, "rule": "strategy", "call": "WAIT", "confidence": 0, "score": None, "maxScore": None, "candle_ts": None}
    found = []                                                                    # (entry_t, name, trade)
    for e in _active["list"]:
        if not e["approved"] or (und in INDEX_NAMES and e["settings"].strategy in vwap_sr.STOCK_STRATEGIES):
            continue
        candles = await hooks["candles"](symbol, e["tf"]) or []
        if not candles or cs._ist(candles[-1]).date() != now.date():
            continue
        for t in await asyncio.to_thread(todays_trades, candles, 1, e["settings"], now, e["tf"] * 60, und):
            if t["open"]:
                found.append((t["entry_t"], e["name"], t))
    if not found:
        return {**base, "note": "No picked strategy has an open entry on this symbol"}
    last = max(f[0] for f in found)
    side = next(f[2]["dir"] for f in found if f[0] == last)
    names = sorted({f[1] for f in found if f[2]["dir"] == side})
    t = next(f[2] for f in found if f[0] == last)
    return {**base, "call": "BUY CE" if side > 0 else "BUY PE", "confidence": 100, "candle_ts": last, "price": t["entry"],
            "note": "Confirmed by " + ", ".join(names)}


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


class LimitsBody(BaseModel):
    max_open: int


@router.get("")
async def status(request: Request):
    pool = request.app.state.pool
    s = await load(pool)
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM strat_trades ORDER BY day DESC, entry_t DESC LIMIT 60")
    trades = [_plain(r) for r in rows]
    closed = [t for t in trades if t["status"] == "CLOSED" and t["pnl"] is not None]
    try:
        alerts_last = json.loads(await auth.get_setting(pool, ALERT_LAST, "") or "{}")
    except ValueError:
        alerts_last = {}
    strategies = [{"name": e["name"], "approved": e["approved"], "tf": e["tf"], "summary": cb_text(e["cfg"]), "auto": e["settings"].strategy not in vwap_sr.STOCK_STRATEGIES} for e in s["strategies"]]
    return {"enabled": s["enabled"], "name": s["name"], "approved": s["approved"], "strategies": strategies, "max_open": s["max_open"], "alerts_last": alerts_last,
            "lots": s["strategies"][0]["lots"] if s["strategies"] else 1, "auto_on": bool((await autotrader.load_settings(pool))["enabled"]), "trades": trades[:30],
            "stats": {"closed": len(closed), "wins": sum(1 for t in closed if t["pnl"] > 0), "pnl": round(sum(t["pnl"] for t in closed), 2)},
            "summary": cb_text(s["strategies"][0]["cfg"]) if s["strategies"] else None}


def cb_text(cfg: dict) -> str:
    bits = [str(cfg.get("strategy", "cpr")).replace("_", " ")]
    for k in ("stop_mode", "target_mode", "trail_mode"):
        if cfg.get(k):
            bits.append(f"{k.split('_')[0]} {cfg[k]}")
    return " · ".join(bits)


@router.post("/limits")
async def limits(body: LimitsBody, request: Request):
    """How many strategy positions may be open at once (all running strategies together)."""
    pool = request.app.state.pool
    if not 1 <= body.max_open <= 10:
        raise HTTPException(status_code=422, detail="Open at once: a whole number from 1 to 10.")
    s = await load(pool)
    await _store(pool, s["strategies"], body.max_open)
    await load(pool)
    return {"max_open": body.max_open}


@router.post("/enable")
async def enable(body: EnableBody, request: Request):
    """Add a saved setting to the running strategies (or replace the one of the same name); enabled false with a name removes that one, without a name all of them."""
    pool = request.app.state.pool
    old = await load(pool)
    keep = old["strategies"]
    if not body.enabled:
        keep = [e for e in keep if body.preset and e["name"] != body.preset]
        await _store(pool, keep, old["max_open"])
        await load(pool)
        return {"enabled": bool(keep), "strategies": [e["name"] for e in keep]}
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
    others = [e for e in keep if e["name"] != body.preset]
    if len(others) >= MAX_STRATEGIES:
        raise HTTPException(status_code=422, detail=f"At most {MAX_STRATEGIES} strategies can run at once: remove one first.")
    await _store(pool, others + [{"name": body.preset, "cfg": found["settings"], "approved": body.approve}], old["max_open"])
    await load(pool)
    names = [e["name"] for e in _active["list"]]
    if not body.approve:
        return {"enabled": True, "name": body.preset, "strategies": names}
    auto = await autotrader.save_settings(pool, {"enabled": True})
    telegram = "on" if await notify.wanted(pool, "approved") else "not set up" if not notify.configured() else "off"
    return {"enabled": True, "name": body.preset, "approved": True, "strategies": names, "auto_on": bool(auto["enabled"]), "telegram": telegram, "symbols": len(auto["universe"])}
