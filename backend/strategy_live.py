"""A saved Backtest-page strategy run live as PAPER option trades on the Nifty (never a broker order).

The owner picks one saved setting (Backtest page, "Saved settings") as the strategy of the auto paper-trading; it is copied here, so editing the saved setting
later changes nothing until it is picked again. While one is picked, the auto-trader no longer acts on the CPR sweep call (main._auto_signal says WAIT) and this
module trades instead, whenever the auto paper-trading switch is on. Every 30 seconds in market hours the backtest engine itself (cpr_backtest.simulate) replays today's 5-minute candles, the forming one
included, so a live trade is the trade the chart and the backtest show. A trade the engine has opened that is not in strat_trades yet is entered as an
at-the-money option (1 lot x lots) at the live price; a trade the engine has closed is closed the same way. Rules:
  - the signal candle must have closed (a forming candle never makes a signal); an exit by a candle's close (VWAP flip, rejection) waits for that candle to close;
  - an entry found more than ~1.5 candles after its candle started (the app was not running) is recorded as MISSED, not entered late;
  - 5-minute candles only, no sector check (both need data the live loop does not fetch); still open at 15:15 -> square-off.
The CPR sweep paper test (cpr_sweep.py) keeps running on its own switch; the two can hold a position at the same time.

Approve (Backtest page): the saved setting is picked as above, the auto paper-trading switch is turned on, and its signals are also sent to Telegram
for every symbol of the scan list (alerts(); the standing VWAP + S/R alerts pause meanwhile). Virtual money and messages only.
"""
from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

import auth
import autotrader
import chandelier
import cpr_backtest as cb
import cpr_sweep as cs
import doc_strategies
import own_strategies
import notify
import research
import risk
import signal_followup
import vwap_sr

router = APIRouter(prefix="/api/strategy")
SOURCE, UNDERLYING = "strat", "NIFTY"
KEY = "strategy_live"
SYMBOLS_KEY = "strategy_live.symbols"        # app_settings: per symbol {strategies, paper, alert, lots, max_trades}
NIFTY_SYMBOL = "NIFTY 50"
NO_STOP = 0.05                         # the premium stop of a position whose exit follows the Nifty: out of reach, the paper watcher leaves it alone
TICK_SECONDS = 30
STALE_ENTRY = 90                       # seconds after the entry candle's end during which a trade is still entered
FIRST_MIN, LAST_MIN = 9 * 60 + 15, 15 * 60 + 20
LIVE_TF = (1, 3, 5, 15, 60)            # candle minutes a saved setting can run on (15 and 60 are built from the 5-minute ones)
ALERT_FRESH = 180                      # seconds after its entry candle ended during which a signal is still sent
hooks: dict = {"open": None, "candles": None}   # set by main.py: open: async (pool, symbol, qty, premium, sl, tp, setup) -> position id; candles: async (symbol, minutes) -> candles; the rest comes from cpr_sweep.hooks
MAX_OPEN = 2                           # strategy positions open at once, across all running strategies (changeable: POST /api/strategy/limits)
MAX_STRATEGIES = 24                    # the twelve of the strategy sheet and a dozen of the owner's own
_active: dict = {"loaded": False, "list": [], "max_open": MAX_OPEN, "symbols": {}}   # list: the running strategies, each {name, cfg (saved page state), settings (engine), tf, lots, lot_qty, approved}


# ───────────── storage ─────────────
async def ensure_schema(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS strat_trades (
            day DATE NOT NULL, entry_t BIGINT NOT NULL, preset TEXT, dir INT NOT NULL, signal_t BIGINT, spot NUMERIC(12,2), stop NUMERIC(12,2), target NUMERIC(12,2),
            contract TEXT, position_id INT, qty INT, entry_premium NUMERIC(12,2), status TEXT NOT NULL, note TEXT,
            exit_time TIMESTAMPTZ, exit_spot NUMERIC(12,2), exit_premium NUMERIC(12,2), pnl NUMERIC(12,2), PRIMARY KEY (day, entry_t))""")
    await conn.execute("ALTER TABLE strat_trades ADD COLUMN IF NOT EXISTS opt_exit BOOLEAN NOT NULL DEFAULT FALSE")    # exits on the option's day low / high
    await conn.execute("ALTER TABLE strat_trades ADD COLUMN IF NOT EXISTS symbol TEXT NOT NULL DEFAULT 'NIFTY'")
    # several strategies on several symbols run at once: the key includes both
    cols = await conn.fetchval("SELECT count(*) FROM information_schema.key_column_usage WHERE table_name = 'strat_trades' AND constraint_name = 'strat_trades_pkey'")
    if cols and cols < 4:
        await conn.execute("UPDATE strat_trades SET preset = '' WHERE preset IS NULL")
        await conn.execute("ALTER TABLE strat_trades ALTER COLUMN preset SET DEFAULT ''")
        await conn.execute("ALTER TABLE strat_trades ALTER COLUMN preset SET NOT NULL")
        await conn.execute("ALTER TABLE strat_trades DROP CONSTRAINT strat_trades_pkey")
        await conn.execute("ALTER TABLE strat_trades ADD PRIMARY KEY (day, entry_t, preset, symbol)")


# ───────────── which strategies each symbol uses ─────────────
def und_of(symbol: str) -> str:
    return autotrader.underlying_of(symbol) or symbol.strip().upper()


def symbol_list(universe) -> list:
    """The Nifty first, then the scan list."""
    return [NIFTY_SYMBOL] + [x for x in universe if und_of(x) != UNDERLYING]


def pickable(e: dict, und: str) -> bool:
    return not (und in INDEX_NAMES and e["settings"].strategy in vwap_sr.STOCK_STRATEGIES)


def symbol_cfg(symbol: str, running: list, saved: dict) -> dict:
    """What one symbol does. Chosen on the page, or else: the Nifty paper trades and alerts every running strategy; a stock alerts the approved ones, no trades.
    lots None: the strategy's own lots on the Nifty, 1 on a stock. max_trades None: no extra limit per day."""
    und = und_of(symbol)
    usable = [e for e in running if pickable(e, und)]
    it = saved.get(und)
    if isinstance(it, dict) and "strategies" in it:
        names = [e["name"] for e in usable if e["name"] in (it.get("strategies") or [])]
        return {"strategies": names, "paper": bool(it.get("paper")), "alert": bool(it.get("alert")), "lots": it.get("lots"), "max_trades": it.get("max_trades"), "fund_check": "gate" if it.get("fund_check") == "gate" else "show", "custom": True}
    nifty = und == UNDERLYING
    return {"strategies": [e["name"] for e in usable if nifty or e["approved"]], "paper": nifty, "alert": True, "lots": None, "max_trades": None, "fund_check": "show", "custom": False}


STOCKS_ALLOWED = False                 # strategies give signals, alerts and paper trades on Nifty 50, Bank Nifty and Sensex only


def allowed(und: str) -> bool:
    """May strategies run on this symbol? Only the indices."""
    return STOCKS_ALLOWED or und in INDEX_NAMES


def active_cfg(symbol: str, running: list, saved: dict) -> dict:
    """symbol_cfg as it applies: a stock runs no strategy. What was saved for it is left as it is."""
    sc = symbol_cfg(symbol, running, saved)
    return sc if allowed(und_of(symbol)) else {**sc, "strategies": [], "paper": False}


async def _symbols(pool) -> dict:
    try:
        saved = json.loads(await auth.get_setting(pool, SYMBOLS_KEY, "") or "{}")
    except ValueError:
        return {}
    return saved if isinstance(saved, dict) else {}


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
    _active.update(loaded=True, list=running, max_open=max_open, symbols=await _symbols(pool))
    first = running[0] if running else None
    return {"enabled": bool(running), "name": first and first["name"], "cfg": first and first["cfg"], "approved": any(r["approved"] for r in running),
            "strategies": running, "max_open": max_open, "symbols": _active["symbols"]}


async def _store(pool, running: list, max_open: int) -> None:
    await auth.set_setting(pool, KEY, json.dumps({"strategies": [{"name": r["name"], "cfg": r["cfg"], "approved": r["approved"]} for r in running], "max_open": max_open}))


def to_settings(saved: dict) -> cb.Settings:
    """A saved page state (the Backtest page's formState) -> the engine's Settings, checked like a backtest request."""
    keys = set(cb.BacktestReq.model_fields)
    today = autotrader.now_ist().date()
    req = cb.BacktestReq(symbols=["NIFTY 50"], start=today, end=today, **{k: v for k, v in saved.items() if k in keys and k not in ("symbols", "start", "end")})
    if req.tf not in LIVE_TF:
        raise ValueError("Only 1, 3, 5, 15 or 60-minute candles can run live (this setting uses %d-minute candles)." % req.tf)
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


async def chart_runs(pool, und: str) -> list:
    """[(name, Settings, candle minutes)] of the strategies one symbol's charts show: every approved one (their alerts) and any other chosen for it."""
    s = await load(pool)
    symbol = NIFTY_SYMBOL if und == UNDERLYING else und
    chosen = symbol_cfg(symbol, s["strategies"], s["symbols"])["strategies"]
    return [(e["name"], e["settings"], e["tf"]) for e in s["strategies"] if (e["approved"] or e["name"] in chosen) and pickable(e, und)]


def _plain(r) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else float(v) if v is not None and k in
                ("spot", "stop", "target", "entry_premium", "exit_spot", "exit_premium", "pnl") else v) for k, v in dict(r).items()}


# ───────────── the engine's view of today ─────────────
NO_LIMIT = 1000


def todays_trades(candles: list, lot: int, cfg: cb.Settings, now: dt.datetime, bar: int = 300, und: str = UNDERLYING) -> list:
    """Today's trades from the engine, each with `final` (its exit is certain: a stop / target touched, or 15:15) and `open` (it has not exited yet).
    A trade whose signal candle is still forming is left out.
    The strategy's own "trades a day" is a backtest setting: live, every signal counts, and the day is limited by "Max trades a day" (risk rules) only."""
    if not candles:
        return []
    cfg = dataclasses.replace(cfg, max_trades=NO_LIMIT)
    forming = candles[-1]["t"] if candles[-1]["t"] + bar > now.timestamp() else None
    today = now.date()
    out = []
    for t in cb.simulate(candles, und, lot, 0.0, today, today, cfg)["trades"]:
        if t["signal_t"] == forming:
            continue
        end = t["why"] == "end of data"
        flip = t["why"] in ("VWAP flip", "Rejected", "EMA cross", "VWMA close", *doc_strategies.CLOSE_EXITS, chandelier.FLIP) and t["exit_t"] == forming                  # decided by a close that has not happened yet
        out.append({**t, "open": end or flip, "final": not (end or flip)})
    return out


async def _candles_of(symbol: str, tf: int) -> list:
    """Live candles of `tf` minutes: 1, 3 and 5 are fetched, longer ones are built from the 5-minute ones."""
    if tf in (1, 3, 5):
        return await hooks["candles"](symbol, tf) or []
    return cb.resample(await hooks["candles"](symbol, 5) or [], tf, 5)


async def _fetch(now: dt.datetime) -> list:
    return await cs.hooks["candles"]() or []


async def tick(pool, now: Optional[dt.datetime] = None) -> list:
    """One look at today for every symbol and its strategies: enter the trades the engine has opened, close the ones it has closed. Returns what happened.
    A symbol's trades are entered only with its Paper switch on, up to "Max trades a day" for all of them (risk rules); at most max_open strategy positions are open at once over all
    symbols. An open position is still managed after its switch or strategy is turned off."""
    now = now or autotrader.now_ist()
    s = await load(pool)
    minute = now.hour * 60 + now.minute
    if now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN:
        return []
    auto = await autotrader.load_settings(pool)
    look: dict = {}                                                               # why nothing was entered, where nothing was: kept for the status page
    if not auto["enabled"]:                                                       # the auto paper-trading switch
        await _look(pool, now, False, look)
        return []
    by_option = auto.get("exit_levels") == "option_day"
    today, did, fetched = now.date(), [], {}
    rules = await risk.load(pool)
    capital, events, funds = await risk.capital_of(pool, rules), await risk.events_today(now.date()), await risk.fundamentals(pool)
    async with pool.acquire() as conn:
        allrows = [dict(r) for r in await conn.fetch("SELECT * FROM strat_trades WHERE day = $1", today)]
    try:
        async with pool.acquire() as conn:                                         # the CPR sweep's trades count in the day's risk rules too
            sweep = [dict(r) for r in await conn.fetch("SELECT * FROM cpr_trades WHERE day = $1", today)]
    except Exception:
        sweep = []
    symbols = symbol_list(auto.get("universe") or [])
    symbols += [u for u in sorted({r.get("symbol") or UNDERLYING for r in allrows if r["status"] == "OPEN"}) if u not in {und_of(x) for x in symbols}]
    for symbol in symbols:
        und = und_of(symbol)
        sc = active_cfg(symbol, s["strategies"], s["symbols"])     # open positions are still managed below
        for e in s["strategies"]:
            if not pickable(e, und):
                continue
            rows = {int(r["entry_t"]): r for r in allrows if r["preset"] == e["name"] and (r.get("symbol") or UNDERLYING) == und}
            entering = sc["paper"] and e["name"] in sc["strategies"]
            if not entering and not any(r["status"] == "OPEN" for r in rows.values()):
                continue
            try:
                cfg, tf = e["settings"], e["tf"]
                bar = tf * 60
                lot = cs.hooks["lot"](und)
                if not lot:                                                        # no options on this symbol: signals only
                    if entering:
                        look[f"{und} · {e['name']}"] = "no option lot size for this symbol (contract list not loaded?)"
                    continue
                if (und, tf) not in fetched:
                    fetched[(und, tf)] = await _fetch(now) if und == UNDERLYING and tf == 5 else await _candles_of(symbol, tf)
                candles = fetched[(und, tf)]
                if cb.needs_volume(cfg):
                    candles = await cb.index_volume(candles, und, 9, f"{tf}m")
                if not candles or cs._ist(candles[-1]).date() != now.date():
                    if entering:
                        look[f"{und} · {e['name']}"] = "no candles of today" if not candles else f"last candle is from {cs._ist(candles[-1]).strftime('%d %b %H:%M')}, not today"
                    continue
                candles = await cb.settle(candles, symbol, cfg, tf)
                own = und == UNDERLYING and not sc["lots"]                         # the strategy's own size
                job = {**e, "und": und, "lots": sc["lots"] or (e["lots"] if und == UNDERLYING else 1), "lot_qty": e["lot_qty"] if own else 0}
                found = await asyncio.to_thread(todays_trades, candles, lot, cfg, now, bar, und)
                if entering:
                    look[f"{und} · {e['name']}"] = f"{len(found)} signal(s) today, {len(rows)} recorded (last candle {cs._ist(candles[-1]).strftime('%H:%M')})"
                for t in found:
                    row = rows.get(t["entry_t"])
                    if row is None:
                        if not entering:
                            continue
                        if now.timestamp() - (t["entry_t"] + bar) > STALE_ENTRY:
                            await _record(pool, today, t, job, "MISSED", "The app was not running when this trade began")
                            did.append("missed")
                            continue
                        if cfg.strategy not in vwap_sr.STRATEGIES and any(r["status"] == "OPEN" and r.get("opt_exit") for r in rows.values()):      # one option position at a time (vwap_sr: one CE and one PE)
                            await _record(pool, today, t, job, "SKIPPED", "The previous option position was still open")
                            did.append("skipped")
                            continue
                        open_now = sum(1 for r in allrows if r["status"] == "OPEN")
                        if open_now >= s["max_open"]:
                            await _record(pool, today, t, job, "SKIPPED", f"{open_now} strategy positions were already open (the limit is {s['max_open']})")
                            did.append("skipped")
                            continue
                        why = risk.fund_refusal(sc["fund_check"], t["dir"], und, funds) or next(iter(risk.day_broken(rules, capital, risk.day_state(allrows + sweep), und, events)), None)
                        if why:
                            await _record(pool, today, t, job, "SKIPPED", f"Risk rule: {why}")
                            did.append("skipped")
                            continue
                        option: dict = {}
                        opt_levels = by_option and cfg.strategy not in (*doc_strategies.NAMES, *own_strategies.NAMES)        # the strategy sheet and the owner's four keep its own stops and targets
                        result = await _enter(pool, today, t, job, now, opt_levels, (rules, capital), option)
                        if result == "opened":
                            await research.record(pool, name=e["name"], und=und, cfg=cfg, t=t, events=events, funds=funds, traded=True, option=option or None)
                            allrows.append({"status": "OPEN", "preset": e["name"], "symbol": und, "entry_t": t["entry_t"], "opt_exit": opt_levels})
                        did.append(result)
                    elif row["status"] == "OPEN" and t["final"] and not row.get("opt_exit"):
                        result = await _exit(pool, row, t, now, t["why"])
                        did.append(result)
                        if result == "closed":
                            row["status"] = "CLOSED"
            except Exception as err:                                               # one bad symbol must never stop the others
                print(f"[WARN] Saved strategy {e['name']} {symbol}: {err}")
    await _look(pool, now, True, look)
    for row in allrows:                                                            # square-off, whatever the engine says
        if row["status"] == "OPEN" and minute >= cs.EXIT_MIN and row.get("position_id") is not None:
            did.append(await _exit(pool, row, None, now, "Square-off 15:15"))
    return [d for d in did if d]


def not_placed_text(s: dict, t: dict, status: str, note: str) -> str:
    at = dt.datetime.fromtimestamp(t["entry_t"], autotrader.IST).strftime("%H:%M")
    return "\n".join([f"PAPER TRADE NOT PLACED: {s['name']}", f"BUY {'CE' if t['dir'] > 0 else 'PE'} · {s.get('und') or UNDERLYING} · signal at {at}",
                      f"{'Skipped' if status == 'SKIPPED' else 'Failed'}: {note}", "The signal alert stands; nothing was ordered, not even on paper."])


async def _look(pool, now: dt.datetime, enabled: bool, look: dict) -> None:
    try:
        await auth.set_setting(pool, TICK_LAST, json.dumps({"at": now.strftime("%d %b %H:%M:%S"), "auto_on": enabled, "symbols": look}))
    except Exception:
        pass                                                                      # only a diagnostic


async def _record(pool, today, t, s, status, note, **extra) -> None:
    fields = {"day": today, "entry_t": t["entry_t"], "preset": s["name"], "dir": t["dir"], "signal_t": t["signal_t"], "spot": t["entry"], "stop": t["stop"],
              "target": t["target"], "status": status, "note": note, "symbol": s.get("und") or UNDERLYING, **extra}
    keys = list(fields)
    async with pool.acquire() as conn:
        await conn.execute(f"INSERT INTO strat_trades ({', '.join(keys)}) VALUES ({', '.join(f'${i + 1}' for i in range(len(keys)))}) ON CONFLICT (day, entry_t, preset, symbol) DO NOTHING",
                           *(fields[k] for k in keys))
    if status in ("SKIPPED", "FAILED"):                                           # the signal alert went out: say why no paper trade followed (MISSED is left out: a restart would send one per signal of the day)
        await notify.notify(pool, "paper", not_placed_text(s, t, status, note), key=f"notplaced:{today.isoformat()}:{s['name']}:{s.get('und') or UNDERLYING}:{t['entry_t']}")


async def _set(pool, day, entry_t, preset, symbol, **fields) -> None:
    keys = list(fields)
    sql = ", ".join(f"{k} = ${i + 5}" for i, k in enumerate(keys))
    async with pool.acquire() as conn:
        await conn.execute(f"UPDATE strat_trades SET {sql} WHERE day = $1 AND entry_t = $2 AND preset = $3 AND symbol = $4", day, entry_t, preset, symbol, *(fields[k] for k in keys))


async def _enter(pool, today, t, s, now, by_option: bool = False, guard: Optional[tuple] = None, option: Optional[dict] = None) -> Optional[str]:
    """Buy the at-the-money option. `guard` (rules, capital): the price risk rules, on the option contract; `option` is filled with what was bought."""
    side = "CE" if t["dir"] > 0 else "PE"
    und = s.get("und") or UNDERLYING
    label = "Nifty" if und == UNDERLYING else und
    try:
        contract = autotrader.pick_contract(cs.hooks["contracts"](und), t["entry"], today, side, 1)
        lot = cs.hooks["lot"](und)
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
        size, lots = s.get("lot_qty") or lot, s["lots"]
        guarded = bool(guard) and risk.needs_option(guard[0])
        lv = await risk.levels_of(cs.hooks["option_candles"], contract["symbol"], premium, now) if by_option or guarded else None
        if guarded:
            why = risk.option_broken(guard[0], guard[1], premium, lv, size)
            if why:
                await _record(pool, today, t, s, "SKIPPED", f"Risk rule: {why[0]} ({contract['symbol']})"[:200])
                return "skipped"
            lots = risk.lots_for(guard[0], guard[1], premium, lv, size, lots)[0]
        qty = size * lots
        if option is not None:
            option.update(contract=contract["symbol"], premium=premium, stop=lv and lv["stop"], target=lv and lv["target"], lots=lots, qty=qty)
        tgt = f", target {t['target']:,.0f}" if t["target"] is not None else ""
        sl, tp, setup = NO_STOP, round(premium * 50, 2), f"{s['name']}: {label} stop {t['stop']:,.0f}{tgt}"
        terms = f"stop {t['stop']:,.2f}" + (f", target {t['target']:,.2f}" if t["target"] is not None else "")
        if by_option:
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
    await notify.notify(pool, "calls", f"{s['name']}: BUY {und} {side} (paper, {qty} qty) near {label} {t['entry']:,.2f}, {terms}, else exit 15:15.", key=f"strat:{s['name']}:{und}:{today.isoformat()}:{t['entry_t']}")
    return "opened"


async def _exit(pool, row, t, now, why) -> Optional[str]:
    price = await cs.hooks["ltp"](row["contract"]) if row.get("contract") else None
    if not price or price <= 0:
        return None                                                              # try again on the next tick
    pnl = await cs.hooks["close"](pool, row["position_id"], price, why)
    spot = t["exit"] if t else None
    if pnl is None:                                                              # closed by hand meanwhile: reconcile() fills the numbers
        return None
    await _set(pool, row["day"], row["entry_t"], row["preset"], row.get("symbol") or UNDERLYING, status="CLOSED", note=why, exit_time=dt.datetime.now(dt.timezone.utc), exit_spot=spot, exit_premium=price, pnl=pnl - 40)
    if row.get("dir") is not None:
        await research.traded_result(pool, row["preset"], row.get("symbol") or UNDERLYING, row["entry_t"], row["dir"], why, spot, pnl - 40)
    await notify.notify(pool, "paper", notify.paper_close(row["contract"], why, price, pnl), key=f"paperclose:{row['position_id']}")
    return "closed"


async def reconcile(pool) -> None:
    """A position closed by hand (Paper page) is recorded from the history."""
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM strat_trades t WHERE status = 'OPEN' AND NOT EXISTS (SELECT 1 FROM positions p WHERE p.id = t.position_id)")
        for t in rows:
            h = await conn.fetchrow("SELECT exit_price, pnl, exit_time, reason FROM history WHERE source = $3 AND symbol = $1 AND exit_time >= $2 ORDER BY exit_time DESC LIMIT 1",
                                    t["contract"], dt.datetime.fromtimestamp(t["entry_t"], dt.timezone.utc), SOURCE)
            await conn.execute("UPDATE strat_trades SET status='CLOSED', note=$3, exit_time=$4, exit_premium=$5, pnl=$6 WHERE day=$1 AND entry_t=$2 AND preset=$7 AND symbol=$8", t["day"], t["entry_t"],
                               h["reason"] if h else "Closed outside the strategy", h and h["exit_time"], h and h["exit_price"], h and float(h["pnl"]) - 40, t["preset"], t["symbol"])
            if h:
                await research.traded_result(pool, t["preset"], t["symbol"], t["entry_t"], t["dir"], h["reason"], None, float(h["pnl"]) - 40)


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
def alert_text(name: str, symbol: str, t: dict, tf: int, agree: tuple = (), option: Optional[dict] = None, flags: tuple = ()) -> str:
    side = "CE" if t["dir"] > 0 else "PE"
    at = dt.datetime.fromtimestamp(t["entry_t"], autotrader.IST).strftime("%H:%M")
    lines = [f"STRATEGY SIGNAL: {name}"]
    if t.get("rule") in vwap_sr.HEADINGS:
        lines.append(vwap_sr.HEADINGS[t["rule"]])
    lines += [f"BUY {side} · {symbol}", f"Entry near {t['entry']:,.2f} at {at} ({tf}-minute candles)", f"Stop-loss {t['stop']:,.2f}" + (" (a candle opening and closing beyond it)" if t.get("full_stop") else " (a candle close beyond it)" if t.get("close_stop") else ""),
              f"Exit target {t['target']:,.2f}, else 15:15" if t["target"] is not None else
              f"Exit at {t['exit_on']}, else 15:15" if t.get("exit_on") else "Exit 15:15 (no target)"]
    if t.get("book"):
        lines.append(t["book"])
    elif t.get("t1") is not None:
        lines.append(f"First target {t['t1']:,.2f}: book half there and move the stop to the entry")
    if agree:
        lines.append(f"Also signalled the same way today by: {', '.join(agree)}")
    if option:
        lines.append(f"Option: {research.option_text(option)}")
    if flags:
        lines.append(f"⚠ Breaks your risk rules: {'; '.join(flags)}")
    lines.append(research.DISCLOSURE)
    return "\n".join(lines)


async def _quote(und: str, t: dict, now: dt.datetime, rules: dict, capital: float, lot: int, max_lots: int) -> Optional[dict]:
    """The option a signal points at, with its own day low / high and the lots the risk rules allow; None when it cannot be priced."""
    try:
        contract = autotrader.pick_contract(cs.hooks["contracts"](und), t["entry"], now.date(), "CE" if t["dir"] > 0 else "PE", 1)
        premium = await cs.hooks["ltp"](contract["symbol"]) if contract else None
        if not premium or premium <= 0:
            return None
        lv = await risk.levels_of(cs.hooks["option_candles"], contract["symbol"], premium, now)
        lots = risk.lots_for(rules, capital, premium, lv, lot, max_lots)[0]
        return {"contract": contract["symbol"], "premium": premium, "stop": lv and lv["stop"], "target": lv and lv["target"], "lots": lots, "qty": lot * lots}
    except Exception as e:
        print(f"[WARN] option of the {und} signal: {e}")
        return None


INDEX_NAMES = ("NIFTY", "BANKNIFTY", "SENSEX")
ALERT_LAST = "approved.last"                                                   # app_settings: what the last alert look found
TICK_LAST = "strategy.tick.last"                                               # app_settings: what the last paper-trade look found, per symbol and strategy (shown by GET /api/strategy)


async def alerts(pool, now: Optional[dt.datetime] = None) -> list:
    """Send the new entries of each symbol's chosen strategies (symbols with Alert on: the Nifty and the scan list), each alert with its strategy's name (and which
    other of them signalled the same way today on that symbol). Symbol by symbol, so one slow broker answer never holds up the others. What the last look found
    is kept (ALERT_LAST), so a missing alert can be explained. Returns [(strategy, symbol, trade)] sent."""
    now = now or autotrader.now_ist()
    s = await load(pool)
    minute = now.hour * 60 + now.minute
    running = s["strategies"]
    if not running or now.weekday() >= 5 or not FIRST_MIN <= minute <= LAST_MIN or not await notify.wanted(pool, "approved"):
        return []
    auto = await autotrader.load_settings(pool)
    universe = symbol_list(auto["universe"])
    rules = await risk.load(pool)
    capital, events, funds = await risk.capital_of(pool, rules), await risk.events_today(now.date()), await risk.fundamentals(pool)
    state = risk.day_state(await risk.today_rows(pool, now.date()))
    cfgs = {e["name"]: e["settings"] for e in running}
    own_lots = {e["name"]: e["lots"] for e in running}
    sent, no_data, failed = [], [], []
    for symbol in universe:
        und = und_of(symbol)
        sc = active_cfg(symbol, running, s["symbols"])
        found: dict = {}                                                          # strategy -> today's trades on this symbol
        for e in running:
            if not sc["alert"] or e["name"] not in sc["strategies"]:
                continue
            try:
                candles = await _candles_of(symbol, e["tf"])
                if not candles:
                    no_data.append(symbol)
                    continue
                if cs._ist(candles[-1]).date() != now.date():
                    continue
                if cb.needs_volume(e["settings"]):
                    candles = await cb.index_volume(candles, und, 9, f"{e['tf']}m")
                candles = await cb.settle(candles, symbol, e["settings"], e["tf"])
                found[e["name"]] = await asyncio.to_thread(todays_trades, candles, 1, e["settings"], now, e["tf"] * 60, und)
            except Exception as err:                                              # one bad symbol must never stop the others
                failed.append(symbol)
                print(f"[WARN] Approved strategy alert {e['name']} {symbol}: {err}")
        tfs = {e["name"]: e["tf"] for e in running}
        for name, trades in found.items():
            for t in trades:
                if not 0 <= now.timestamp() - t["entry_t"] <= tfs[name] * 60 + ALERT_FRESH:
                    continue
                agree = tuple(sorted(n for n, ts in found.items() if n != name and any(x["dir"] == t["dir"] for x in ts)))
                key = f"approved:{name}:{symbol}:{t['entry_t']}:{t['dir']}"
                try:
                    lot = cs.hooks["lot"](und) if cs.hooks.get("lot") else None
                    option = await _quote(und, t, now, rules, capital, lot, sc["lots"] or (own_lots[name] if und == UNDERLYING else 1)) if lot else None
                    flags = risk.day_broken(rules, capital, state, und, events)
                    if option:
                        flags += risk.option_broken(rules, capital, option["premium"], None if option["stop"] is None else option, lot)
                    refused = risk.fund_refusal(sc["fund_check"], t["dir"], und, funds)
                    flags += [refused] if refused else []
                    text = alert_text(name, symbol, t, tfs[name], agree, option, flags)
                    if await notify.notify(pool, "approved", text, key=key):
                        await research.record(pool, name=name, und=und, cfg=cfgs[name], t=t, events=events, flags=flags, funds=funds, alerted=True, watch_key=key, option=option)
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
    """The scanner's answer for one symbol while strategies are picked: a call (confidence 100) only when a strategy chosen for it has an entry open.
    Otherwise WAIT with the reason."""
    now = now or autotrader.now_ist()
    und = und_of(symbol)
    chosen = active_cfg(symbol, _active["list"], _active["symbols"])["strategies"]
    base = {"sym": symbol, "ok": True, "rule": "strategy", "call": "WAIT", "confidence": 0, "score": None, "maxScore": None, "candle_ts": None}
    found = []                                                                    # (entry_t, name, trade)
    for e in _active["list"]:
        if e["name"] not in chosen:
            continue
        candles = await _candles_of(symbol, e["tf"])
        if not candles or cs._ist(candles[-1]).date() != now.date():
            continue
        for t in await asyncio.to_thread(todays_trades, candles, 1, e["settings"], now, e["tf"] * 60, und):
            if t["open"]:
                found.append((t["entry_t"], e["name"], t))
    if not found:
        return {**base, "note": "None of this symbol's strategies has an open entry"}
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


class SymbolBody(BaseModel):
    symbol: str
    strategies: list[str] = []
    paper: bool = False
    alert: bool = False
    lots: Optional[int] = None
    max_trades: Optional[int] = None
    fund_check: str = "show"                  # "gate": a stock's CE only when its fundamentals pass


@router.post("/symbol")
async def set_symbol(body: SymbolBody, request: Request):
    """One symbol's strategies (saved Backtest settings), Paper and Alert switches, lots and max trades a day."""
    pool = request.app.state.pool
    if body.lots is not None and not 1 <= body.lots <= 50:
        raise HTTPException(status_code=422, detail="Lots: a whole number from 1 to 50.")
    if body.max_trades is not None and not 1 <= body.max_trades <= 20:
        raise HTTPException(status_code=422, detail="Max trades a day: a whole number from 1 to 20.")
    s = await load(pool)
    und = und_of(body.symbol)
    if not und or len(und) > 40:
        raise HTTPException(status_code=422, detail="Unknown symbol.")
    running, saved = list(s["strategies"]), dict(s["symbols"])
    new = [n for n in body.strategies if n not in {e["name"] for e in running}]
    if new:                                                                       # a saved setting not running yet: copy it in
        user = await auth.user_for_request(pool, request)
        if not user:
            raise HTTPException(status_code=401, detail="Sign in first.")
        presets = {p.get("name"): p for p in await cb._presets(pool, user)}
        nifty = symbol_cfg(NIFTY_SYMBOL, running, saved)
        if not nifty["custom"]:                                                   # keep the Nifty as it is: a new setting must not join it by default
            saved[UNDERLYING] = {k: nifty[k] for k in ("strategies", "paper", "alert", "lots", "max_trades", "fund_check")}
        for name in new:
            if name not in presets:
                raise HTTPException(status_code=404, detail=f"No saved setting named {name}.")
            cfg = presets[name]["settings"]
            try:
                running.append({"name": name, "cfg": cfg, "approved": False, "settings": to_settings(cfg)})
            except Exception as e:
                raise HTTPException(status_code=422, detail=f"{name}: {str(e)[:200]}")
    names = [e["name"] for e in running if e["name"] in body.strategies and pickable(e, und)]
    saved[und] = {"strategies": names, "paper": body.paper, "alert": body.alert, "lots": body.lots, "max_trades": body.max_trades, "fund_check": "gate" if body.fund_check == "gate" else "show"}
    # a setting no symbol uses any more (and not approved, none of its positions open) stops running
    universe = (await autotrader.load_settings(pool)).get("universe") or []
    used = {n for x in symbol_list(universe) for n in symbol_cfg(x, running, saved)["strategies"]}
    used |= {n for it in saved.values() if isinstance(it, dict) for n in it.get("strategies") or []}
    async with pool.acquire() as conn:
        used |= {r["preset"] for r in await conn.fetch("SELECT * FROM strat_trades WHERE status = 'OPEN'") if r["status"] == "OPEN"}
    running = [e for e in running if e["approved"] or e["name"] in used]
    if len(running) > MAX_STRATEGIES:
        raise HTTPException(status_code=422, detail=f"At most {MAX_STRATEGIES} different strategies can be in use at once.")
    await auth.set_setting(pool, SYMBOLS_KEY, json.dumps(saved))
    await _store(pool, running, s["max_open"])
    await load(pool)
    return {"symbol": und, **saved[und]}


class ApplyBody(BaseModel):
    symbol: str
    name: str = ""                            # the strategy; with it empty only the Alert switch changes
    settings: Optional[dict] = None           # what a built-in strategy starts from, when nothing is saved under this name yet
    apply: Optional[bool] = None
    alert: Optional[bool] = None


@router.get("/symbol")
async def symbol_state(symbol: str, request: Request):
    """For the Chart page: which strategies are applied to this symbol, and whether it alerts."""
    pool = request.app.state.pool
    s = await load(pool)
    sc = symbol_cfg(symbol, s["strategies"], s["symbols"])
    und = und_of(symbol)
    auto = await autotrader.load_settings(pool)
    listed = und == UNDERLYING or und in {und_of(x) for x in auto.get("universe") or []}      # alerts are looked for on the scan list only
    off = not allowed(und)
    return {"symbol": und, "applied": sc["strategies"] if sc["paper"] and not off else [], "stock_off": off, "alert": sc["alert"] and listed, "auto_on": bool(auto["enabled"]),
            "options": bool(cs.hooks.get("lot") and cs.hooks["lot"](und))}


@router.post("/apply")
async def apply_strategy(body: ApplyBody, request: Request):
    """The Chart page's switches. Applying a strategy to a symbol saves it (if it is not saved yet), runs it, turns the symbol's Paper switch on, puts the
    symbol on the scan list and turns automatic paper trading on. Taking the last one off turns the symbol's Paper switch off."""
    pool = request.app.state.pool
    user = await auth.user_for_request(pool, request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in first.")
    und = und_of(body.symbol)
    name = body.name.strip()
    if name and body.apply and not allowed(und):
        raise HTTPException(status_code=400, detail="Strategies run on Nifty 50, Bank Nifty and Sensex only.")
    if name and body.apply:
        presets = await cb._presets(pool, user)
        found = next((p for p in presets if p.get("name") == name), None)
        if not found:
            if body.settings is None:
                raise HTTPException(status_code=404, detail=f"No saved setting named {name}.")
            try:
                to_settings(body.settings)
                presets = cb.upsert_preset(presets, name, body.settings, autotrader.now_ist().strftime("%Y-%m-%d %H:%M"))
            except Exception as e:
                raise HTTPException(status_code=422, detail=f"{name}: {str(e)[:200]}")
            await auth.set_setting(pool, cb._preset_key(user), json.dumps(presets))
        else:
            await refresh(pool, name, found["settings"])
    s = await load(pool)
    sc = symbol_cfg(body.symbol, s["strategies"], s["symbols"])
    names = list(sc["strategies"]) if sc["paper"] else []              # what was only alerting is not "applied": it does not start trading now
    paper = sc["paper"]
    if name and body.apply is not None:
        names = [n for n in names if n != name] + ([name] if body.apply else [])
        paper = bool(names)
    alert = sc["alert"] if body.alert is None else body.alert
    keep = names if paper or names else sc["strategies"]                # with nothing applied, what alerts stays as it was
    if name and body.apply is False:
        keep = [n for n in sc["strategies"] if n != name] if not names else names
    await set_symbol(SymbolBody(symbol=body.symbol, strategies=keep, paper=paper, alert=alert, lots=sc["lots"], max_trades=sc["max_trades"],
                                fund_check=sc["fund_check"]), request)
    if body.apply or body.alert:
        auto = await autotrader.load_settings(pool)
        universe = list(auto.get("universe") or [])
        changes = {"enabled": True} if body.apply and not auto["enabled"] else {}
        if und != UNDERLYING and und not in {und_of(x) for x in universe}:
            changes["universe"] = universe + [body.symbol.strip().upper()]
        if changes:
            await autotrader.save_settings(pool, changes)
    return await symbol_state(body.symbol, request)


async def refresh(pool, name: str, cfg: dict) -> bool:
    """A saved setting was changed: the running copy of that name follows it (it stays approved or not). False when the new settings cannot run live."""
    s = await load(pool)
    if name not in {e["name"] for e in s["strategies"]}:
        return True
    try:
        to_settings(cfg)
    except Exception:
        return False
    await _store(pool, [{**e, "cfg": cfg} if e["name"] == name else e for e in s["strategies"]], s["max_open"])
    await load(pool)
    return True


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
    auto = await autotrader.load_settings(pool)
    funds, events = await risk.fundamentals(pool), await risk.events_today(autotrader.now_ist().date())
    symbols = [{"symbol": x, "fundamentals": funds.get(und_of(x)), "event": events.get(und_of(x)), "options": bool(cs.hooks.get("lot") and cs.hooks["lot"](und_of(x))), "index": und_of(x) in INDEX_NAMES,
                **active_cfg(x, s["strategies"], s["symbols"])} for x in symbol_list(auto.get("universe") or [])]
    try:
        tick_last = json.loads(await auth.get_setting(pool, TICK_LAST, "") or "{}")
    except ValueError:
        tick_last = {}
    return {"tick_last": tick_last, "symbols": symbols, "enabled": s["enabled"], "name": s["name"], "approved": s["approved"], "strategies": strategies, "max_open": s["max_open"], "alerts_last": alerts_last,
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
