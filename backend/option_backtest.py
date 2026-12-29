"""The Backtest page's "Option chain" tab: trades priced with REAL option candles (Angel One), in two modes.

  "premium": the strategy runs on the stock / index candles exactly as the Stocks tab does; each trade is then bought and sold at the premium of the
             at-the-money (or chosen) CE / PE of the nearest still-listed expiry that has a price at the entry.
  "chart":   the strategy's rules run on one option contract's own candles; buy only (a signal for a falling premium is ignored). Distances are premium
             points (or % of the premium).

Exit levels "option_day" (both modes): the stop is the option's lowest price of the day before the entry and the target its highest; already at or above that high
means no target (stop or 15:15). In "premium" mode the strategy's signals still pick the entries, the exit comes from the option's candles, and a signal while the
previous option trade is open is not taken (as the live auto-trader).

Angel serves candles only for contracts that are still listed (about a month of 5-minute data), so an expired week cannot be priced: such trades are
counted as unpriced, never estimated. Fills: a trade at the underlying candle's open / close takes the option candle's open / close; one inside the candle (a stop,
a target, a breakout level) is the option's open moved by half the underlying's move, kept within the option candle's range. Costs: Rs 40 and the spread %."""
from __future__ import annotations

import asyncio
import datetime as dt
import re
from dataclasses import replace
from typing import Optional

import autotrader
import cpr_backtest as cb
import cpr_sweep as cs

HISTORY_DAYS = 60                          # Angel's intraday history for a contract
SYMBOL_RE = re.compile(r"^([A-Z0-9][A-Z0-9&-]*?)(\d{2}[A-Z]{3}\d{2})(\d+)(CE|PE)$")
CHART_UND = "OPTION"                       # cb.scale(): a point is a premium point


def _date(expiry: str) -> dt.date:
    return dt.datetime.strptime(expiry, "%d%b%Y").date()


def candidates(contracts: list, spot: float, day: dt.date, kind: str, offset: int = 0, most: int = 3) -> list:
    """The contracts that could stand for a trade: type `kind`, `offset` strikes out of the money (negative: in the money) from the strike nearest `spot`,
    one for each of the nearest `most` listed expiries on or after `day`, nearest first."""
    by: dict = {}
    for c in contracts:
        if c["type"] == kind and _date(c["expiry"]) >= day:
            by.setdefault(c["expiry"], []).append(c)
    out = []
    for expiry in sorted(by, key=_date)[:most]:
        strikes = sorted(by[expiry], key=lambda c: c["strike"])
        atm = min(range(len(strikes)), key=lambda i: abs(strikes[i]["strike"] - spot))
        i = atm + (offset if kind == "CE" else -offset)
        if 0 <= i < len(strikes):
            out.append(strikes[i])
    return out


def fill(option: dict, under: dict, price: float, d: int) -> float:
    """The premium when the underlying traded at `price` inside candle `under` (option: the contract's candle of the same time; d: +1 CE, -1 PE)."""
    if abs(price - under["o"]) < 0.01:
        return option["o"]
    if abs(price - under["c"]) < 0.01:
        return option["c"]
    return min(option["h"], max(option["l"], option["o"] + cb.DELTA * d * (price - under["o"])))


def real_pnl(entry: float, exit_: float, qty: int, spread_pct: float) -> float:
    return qty * (exit_ - entry) - 40.0 - qty * entry * spread_pct / 100


def price_trade(t: dict, under: dict, option: dict) -> Optional[tuple]:
    """(entry premium, exit premium) of an underlying trade from one contract's candles ({t: candle}), or None when it has no price at the entry."""
    first = option.get(t["entry_t"])
    if first is None or t["entry_t"] not in under or t["exit_t"] not in under:
        return None
    entry = fill(first, under[t["entry_t"]], t["entry"], t["dir"])
    if t["exit_t"] in option:
        out = fill(option[t["exit_t"]], under[t["exit_t"]], t["exit"], t["dir"])
        half = None if "parts" in t else t.get("t1_t")                                                       # fib: half was sold at the first target
        if half in option and half in under:
            out = (out + fill(option[half], under[half], t["t1"], t["dir"])) / 2
        parts = [p for p in t.get("parts") or () if p["t"] in option and p["t"] in under]        # S8: each part sold at its own target
        if parts:
            out = out * (1 - sum(p["share"] for p in parts)) + sum(p["share"] * fill(option[p["t"]], under[p["t"]], p["price"], t["dir"]) for p in parts)
        return entry, out
    earlier = [k for k in option if t["entry_t"] <= k <= t["exit_t"]]           # no trade in the contract at that moment: its last price before it
    return (entry, option[max(earlier)]["c"]) if earlier else None


def exit_on_option(option: dict, entry_t: int, entry: float) -> Optional[dict]:
    """Walk one contract's candles ({t: candle}) from the entry to its day low / day high levels or 15:15. None when there are no levels (see
    autotrader.option_exit_levels). A candle touching both counts as the stop."""
    candles = [option[k] for k in sorted(option)]
    lv = autotrader.option_exit_levels(candles, entry_t, entry)
    if lv is None:
        return None
    stop, target = lv["stop"], lv["target"]
    day = autotrader.now_ist(entry_t).date()
    last = None
    for c in (c for c in candles if c["t"] >= entry_t and autotrader.now_ist(c["t"]).date() == day):
        before, last = last, c
        minute = autotrader.minutes(autotrader.now_ist(c["t"]))
        if minute >= cs.EXIT_MIN:                                               # no 15:15 candle: the last price before it, not the 15:25 closing print
            if minute > cs.EXIT_MIN and before is not None:
                return {**lv, "exit": before["c"], "exit_t": before["t"], "why": "15:15"}
            return {**lv, "exit": c["o"], "exit_t": c["t"], "why": "15:15"}
        if c["l"] <= stop:
            return {**lv, "exit": min(c["o"], stop), "exit_t": c["t"], "why": "SL"}
        if target is not None and c["h"] >= target:
            return {**lv, "exit": max(c["o"], target), "exit_t": c["t"], "why": "Target"}
    return {**lv, "exit": last["c"], "exit_t": last["t"], "why": "end of data"} if last else None


async def _bars(symbol: str, days: int, tf: int) -> list:
    """A contract's candles: 5-minute, or 1-minute (the VWAP + support / resistance strategy)."""
    return await (cb.hooks["history"](symbol, days, "1m") if tf == 1 else cb.hooks["history"](symbol, days)) or []


async def _history(symbol: str, cache: dict, tf: int = 5, days: int = HISTORY_DAYS) -> dict:
    if symbol not in cache:
        got = await _bars(symbol, days, tf)
        cache[symbol] = {c["t"]: c for c in got}
        await asyncio.sleep(1.0)                                                # Angel throttles hard
    return cache[symbol]


def _result(req, trades: list, missing: list, sizes: dict, extra: dict) -> dict:
    trades.sort(key=lambda t: t["entry_t"])
    per = {s: cb.summarise([t for t in trades if t["sym"] == s]) for s in dict.fromkeys(t["sym"] for t in trades)}
    side = lambda t: "BUY " + (t.get("side") or ("CE" if t["dir"] > 0 else "PE"))
    return {"summary": cb.summarise(trades), "by_symbol": [{"key": s, **v} for s, v in per.items()],
            "by_month": cb.group(trades, lambda t: t["day"][:7]), "by_side": cb.group(trades, side), "by_exit": cb.group(trades, lambda t: t["why"]), "by_rule": cb.by_rule(trades),
            "trades": trades, "missing": missing,
            "params": {"symbols": req.symbols, "sector_list": req.sector_list, "start": req.start.isoformat(), "end": req.end.isoformat(), "spread_pct": req.spread_pct,
                       "lots": req.lots, "lot_qty": req.lot_qty, "tf": req.tf, "lot_sizes": sizes, **vars(req.settings()),
                       "option_mode": req.option_mode, "strike_offset": req.strike_offset, "contracts": req.contracts, "exit_levels": req.exit_levels},
            "options": extra}


async def run_premium(req, job: dict, charts: dict, gate=None) -> dict:
    import vwap_sr                                                           # it imports cpr_backtest
    today = autotrader.now_ist().date()
    days = min(HISTORY_DAYS + 15, (today - req.start).days + 7)
    start = max(req.start, today - dt.timedelta(days=HISTORY_DAYS))
    out, missing, sizes, cache = [], [], {}, {}
    unpriced = no_levels = overlap = 0
    by_day = req.exit_levels == "option_day"
    for n, sym in enumerate(req.symbols):
        und = autotrader.underlying_of(sym) or sym.strip().upper().replace(" ", "")
        job["progress"] = f"Loading {req.tf}-minute candles: {sym} ({n + 1} of {len(req.symbols)})"
        bars = await (cb._candles(sym, days, "1m") if req.tf == 1 else cb._candles(sym, days))
        if req.strategy == "vwma" and bars:
            bars = await cb.index_volume(bars, und, days, "1m" if req.tf == 1 else "5m")
        contracts = cb.hooks["contracts"](und) if cb.hooks.get("contracts") else []
        if not bars or not contracts:
            missing.append(sym)
            continue
        lot = req.lot_qty or (cb.hooks["lot"](und) if cb.hooks["lot"] else None) or 1
        qty = lot * req.lots
        bars = await cb.settle(bars, sym, req, req.tf)
        r = await asyncio.to_thread(cb.simulate, bars, und, qty, req.spread_pct, start, req.end, req.settings(), gate)
        charts[sym] = {"bars": bars, "levels": {d["day"]: d["levels"] for d in r["days"]}, "weighted": und != cs.UNDERLYING, "tf": req.tf, "strategy": req.strategy, "und": und, "cfg": req.settings()}
        sizes[sym] = lot
        under = {c["t"]: c for c in bars}
        open_until = 0
        for k, t in enumerate(r["trades"]):
            job["progress"] = f"Loading option prices: {sym}, trade {k + 1} of {len(r['trades'])}"
            kind = "CE" if t["dir"] > 0 else "PE"
            for contract in candidates(contracts, t["entry"], dt.date.fromisoformat(t["day"]), kind, req.strike_offset):
                got = price_trade(t, under, await _history(contract["symbol"], cache, req.tf, min(HISTORY_DAYS, days)))
                if got:
                    entry, exit_ = got
                    if by_day:                                          # the option's own levels decide the exit
                        if t["entry_t"] <= open_until and req.strategy not in vwap_sr.STRATEGIES:      # vwap_sr: one CE and one PE, side by side
                            overlap += 1
                            break
                        x = exit_on_option(await _history(contract["symbol"], cache, req.tf), t["entry_t"], entry)
                        if x is None:
                            no_levels += 1
                            break
                        exit_, open_until = x["exit"], x["exit_t"]
                        spot = under[x["exit_t"]]["c"] if x["exit_t"] in under else t["exit"]
                        points = t["dir"] * (spot - t["entry"])
                        t = {**t, "exit_t": x["exit_t"], "exit": spot, "why": x["why"], "points": round(points, 2), "pct": round(points / t["entry"] * 100, 3),
                             "stop": None, "target": None, "exit_stop": None, "opt_stop": x["stop"], "opt_target": x["target"]}
                    out.append({**t, "sym": sym, "lot": lot, "lots": req.lots, "qty": qty, "contract": contract["symbol"], "entry_prem": round(entry, 2),
                                "exit_prem": round(exit_, 2), "model_pnl": t["pnl"], "pnl": round(real_pnl(entry, exit_, qty, req.spread_pct), 2)})
                    break
            else:
                unpriced += 1
    return _result(req, out, missing, sizes, {"unpriced": unpriced, "no_levels": no_levels, "overlap": overlap, "model_pnl": round(sum(t["model_pnl"] for t in out), 2),
                                              "from": min((t["day"] for t in out), default=None)})


async def run_chart(req, job: dict, charts: dict) -> dict:
    out, missing, sizes = [], [], {}
    first_day = None
    cfg = req.settings()
    if req.exit_levels == "option_day":
        cfg = replace(cfg, stop_mode="day", target_mode="day", trail_mode="none")
    for n, symbol in enumerate(req.contracts):
        job["progress"] = f"Loading {req.tf}-minute candles: {symbol} ({n + 1} of {len(req.contracts)})"
        bars = await _bars(symbol, HISTORY_DAYS, req.tf)
        if not bars:
            missing.append(symbol)
            continue
        name, kind = SYMBOL_RE.match(symbol).group(1), symbol[-2:]
        lot = req.lot_qty or (cb.hooks["lot"](name) if cb.hooks["lot"] else None) or 1
        qty = lot * req.lots
        r = await asyncio.to_thread(cb.simulate, bars, CHART_UND, qty, req.spread_pct, req.start, req.end, cfg, lambda sig: sig["dir"] > 0)
        charts[symbol] = {"bars": bars, "levels": {d["day"]: d["levels"] for d in r["days"]}, "weighted": True, "tf": req.tf, "strategy": req.strategy,
                          "zones": [z for z in r.get("zones", []) if z["dir"] > 0]}
        sizes[symbol] = lot
        days = [d["day"] for d in r["days"]]
        first_day = min([x for x in (first_day, days[0] if days else None) if x], default=None)
        for t in r["trades"]:
            out.append({**t, "sym": symbol, "side": kind, "lot": lot, "lots": req.lots, "qty": qty, "contract": symbol, "entry_prem": t["entry"],
                        "exit_prem": t["exit"], "pnl": round(real_pnl(t["entry"], t["exit"], qty, req.spread_pct), 2)})
        await asyncio.sleep(1.0)
    return _result(req, out, missing, sizes, {"unpriced": 0, "from": first_day})
