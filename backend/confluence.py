"""Intraday confluence scan of the scan list's F&O stocks, on closed 5-minute bars. NOT A VALIDATED SIGNAL: the thresholds are untested starting values.
It ranks CE and PE candidates and sends new ones to Telegram. It places no order, paper or live. Every level is a price of the underlying.

For one stock, in order; the first step that fails rejects it with its reason:
closed bars only; chop filter; one aligned trigger (band break or engulfing, on the right side of VWAP); ATR % and volume bands (config/instruments.json);
levels from ATR; relative volume; confluence score; open-interest check on the option chain. The passing ones are ranked by score, hit rate and name.

Definitions this module chose (the rules did not give them):
  bands             the previous session's high and low, and the swing highs / lows (SWING bars each side) of that session and today, each +/- BAND x ATR
  break             this bar closes beyond a band and the previous close was not beyond it
  relative volume   this bar's volume / the average of the 20 bars before it
  hit rate          the same steps (without open interest, which has no history) replayed on the earlier bars held, about 10 days: the share of signals whose
                    target_1 was reached before the invalidation the same day. A bar that touches both counts as a miss; a signal that reaches neither, a miss.
"""
import asyncio
import datetime as dt
import json
import os
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

import auth
import autotrader
import notify
import signal_followup

router = APIRouter(prefix="/api/confluence")

BAR = 300
WINDOW = 200                     # bars a decision looks at (over two sessions), so the replay and the live scan read the same thing
SWING = 2
BAND = 0.1                       # half width of a support / resistance band, in ATR
ER_MIN, ER_STRONG, RANGE_ATR = 0.25, 0.4, 1.5
ENTRY_ATR, STOP_ATR, TARGET_ATR, MIN_RR = 0.1, 0.5, 1.0, 1.5
SCORE_CAP, TOP, STRIKES = 80, 10, 8
OI_BLOCK, OI_WARN = 4.0, 2.5
PCR_BULL, PCR_BEAR = 0.7, 0.5    # the owner's PCR levels: 0.7 or more bullish, under 0.5 bearish
FIRST_MIN, LAST_MIN = 9 * 60 + 20, 15 * 60 + 15
FRESH = 600                      # a pick is sent only while its bar closed at most this long ago
SENT_KEY = "confluence.sent"
INDICES = ("NIFTY", "BANKNIFTY", "SENSEX")
CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "instruments.json")
DEFAULT_BANDS = {"atr_pct_min": 0.1, "atr_pct_max": 2.0, "min_avg_volume": 10000}
WARNING = "NOT A VALIDATED SIGNAL: the thresholds have not been tested on out-of-sample data."
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

hooks: dict = {}                 # candles(symbol), chain(underlying), has_options(underlying): set by main.py
state: dict = {"running": False, "result": None, "error": None}


def _day(t: int) -> dt.date:
    return dt.datetime.fromtimestamp(t, _IST).date()


def bands_for(symbol: str, config: Optional[dict] = None) -> dict:
    """The stock's ATR % and volume limits: the file's default, then the stock's own values."""
    if config is None:
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                config = json.load(f)
        except (OSError, ValueError) as e:
            print(f"[WARN] confluence: {CONFIG_FILE} not read ({e}); using the built-in bands")
            config = {}
    return {**DEFAULT_BANDS, **(config.get("default") or {}), **((config.get("stocks") or {}).get(symbol) or {})}


def closed(candles: list, now_ts: float) -> list:
    return [c for c in candles if c["t"] + BAR <= now_ts]


def atr(bars: list, n: int = 14) -> float:
    """Wilder's average true range."""
    out, seen = 0.0, 0
    for i in range(1, len(bars)):
        c, p = bars[i], bars[i - 1]["c"]
        tr = max(c["h"] - c["l"], abs(c["h"] - p), abs(c["l"] - p))
        seen += 1
        out += (tr - out) / min(seen, n)
    return out


def efficiency(bars: list, n: int = 20) -> float:
    closes = [c["c"] for c in bars[-(n + 1):]]
    path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
    return abs(closes[-1] - closes[0]) / path if path else 0.0


def vwap(today: list) -> float:
    vol = sum(c.get("v") or 0 for c in today)
    if not vol:
        return today[-1]["c"]
    return sum((c["h"] + c["l"] + c["c"]) / 3 * (c.get("v") or 0) for c in today) / vol


def _swings(bars: list) -> list:
    out = []
    for j in range(SWING, len(bars) - SWING):
        near = bars[j - SWING:j + SWING + 1]
        if bars[j]["h"] >= max(x["h"] for x in near):
            out.append(bars[j]["h"])
        if bars[j]["l"] <= min(x["l"] for x in near):
            out.append(bars[j]["l"])
    return out


def levels(bars: list) -> list:
    """Support / resistance prices known before the last bar: yesterday's ends, and the swings of yesterday and today."""
    day = _day(bars[-1]["t"])
    before = [c for c in bars[:-1] if _day(c["t"]) != day]
    today = [c for c in bars[:-1] if _day(c["t"]) == day]
    out = _swings(today)
    if before:
        last = [c for c in before if _day(c["t"]) == _day(before[-1]["t"])]
        out += [max(c["h"] for c in last), min(c["l"] for c in last), *_swings(last)]
    return sorted(set(out))


def engulfing(prev: dict, c: dict) -> int:
    """+1 bullish, -1 bearish, 0 neither. Both candles of the same session."""
    if _day(prev["t"]) != _day(c["t"]):
        return 0
    if prev["c"] < prev["o"] and c["c"] > c["o"] and c["o"] <= prev["c"] and c["c"] >= prev["o"]:
        return 1
    if prev["c"] > prev["o"] and c["c"] < c["o"] and c["o"] >= prev["c"] and c["c"] <= prev["o"]:
        return -1
    return 0


def evaluate(bars: list, limits: dict) -> dict:
    """Steps 2 to 7 for the last of these closed bars. {"reject": reason} or the candidate."""
    bars = bars[-WINDOW:]
    if len(bars) < 40:
        return {"reject": "not enough closed candles"}
    c, prev = bars[-1], bars[-2]
    close, a = c["c"], atr(bars)
    if a <= 0 or close <= 0:
        return {"reject": "no price movement"}
    er = efficiency(bars)
    if er < ER_MIN:
        return {"reject": f"choppy: efficiency ratio {er:.2f} is under {ER_MIN}"}
    span = max(x["h"] for x in bars[-20:]) - min(x["l"] for x in bars[-20:])
    if span < RANGE_ATR * a:
        return {"reject": f"choppy: 20-bar range is {span / a:.1f} ATR, under {RANGE_ATR}"}

    half = BAND * a
    known = levels(bars)
    up = [p for p in known if close > p + half and prev["c"] <= p + half]
    down = [p for p in known if close < p - half and prev["c"] >= p - half]
    eng = engulfing(prev, c)
    bull, bear = bool(up) or eng > 0, bool(down) or eng < 0
    v = vwap([x for x in bars if _day(x["t"]) == _day(c["t"])])
    if bull and not bear and close > v:
        d, broke = 1, up
    elif bear and not bull and close < v:
        d, broke = -1, down
    else:
        return {"reject": "no aligned trigger"}

    atr_pct = a / close * 100
    if not limits["atr_pct_min"] <= atr_pct <= limits["atr_pct_max"]:
        return {"reject": f"ATR is {atr_pct:.2f}% of price, outside {limits['atr_pct_min']}-{limits['atr_pct_max']}%"}
    before = [x.get("v") or 0 for x in bars[-21:-1]]
    last20 = [x.get("v") or 0 for x in bars[-20:]]
    avg = sum(last20) / len(last20)
    if avg < limits["min_avg_volume"]:
        return {"reject": f"thin: average volume {avg:,.0f} is under {limits['min_avg_volume']:,}"}

    entry_low, entry_high = close - ENTRY_ATR * a, close + ENTRY_ATR * a
    stop = entry_low - STOP_ATR * a if d > 0 else entry_high + STOP_ATR * a
    target = entry_high + TARGET_ATR * a if d > 0 else entry_low - TARGET_ATR * a
    rr = abs(target - close) / abs(close - stop)
    if rr < MIN_RR:
        return {"reject": f"reward to risk {rr:.2f} is under {MIN_RR}"}

    rvol = (c.get("v") or 0) / (sum(before) / len(before)) if sum(before) else 0.0
    if rvol < 1.0:
        return {"reject": f"relative volume {rvol:.2f} is under 1"}

    # an opposing band between the close and target_1: its near edge is inside the target and price has not passed its far edge
    blocking = [p for p in known if p not in broke and d * (p + d * half - close) > 0 and d * (target - (p - d * half)) >= 0]
    parts = []
    if broke:
        parts.append((f"{'resistance' if d > 0 else 'support'} {(max(broke) if d > 0 else min(broke)):,.2f} broken", 20))
    if eng == d:
        parts.append(("engulfing candle", 10))
    if d * (close - v) >= 0.5 * a:
        parts.append((f"well {'above' if d > 0 else 'below'} VWAP", 10))
    parts.append((f"volume {rvol:.1f}x", 15 if rvol >= 1.5 else 5))
    if er >= ER_STRONG:
        parts.append((f"trending (ER {er:.2f})", 10))
    if blocking:
        parts.append((f"level {(min(blocking) if d > 0 else max(blocking)):,.2f} inside the target", -15))
    else:
        parts.append(("room to target", 15))
    return {"dir": d, "side": "CE" if d > 0 else "PE", "close": round(close, 2), "atr": round(a, 2), "vwap": round(v, 2),
            "entry_low": round(entry_low, 2), "entry_high": round(entry_high, 2), "target_1": round(target, 2), "invalidation": round(stop, 2),
            "rr": round(rr, 2), "rvol": round(rvol, 2), "er": round(er, 2), "parts": parts, "score": sum(n for _, n in parts), "bar_t": c["t"]}


def hit_rate(candles: list, limits: dict, d: int) -> dict:
    """How often this side's earlier signals on these candles reached target_1 before the invalidation, the same day. The last candle is today's signal."""
    hits = total = 0
    free = 0                                          # the bar from which the next signal may count
    for i in range(40, len(candles) - 1):
        if i < free:
            continue
        r = evaluate(candles[max(0, i + 1 - WINDOW):i + 1], limits)
        if r.get("dir") != d:
            continue
        day, outcome = _day(candles[i]["t"]), None
        for j in range(i + 1, len(candles)):
            x = candles[j]
            if _day(x["t"]) != day:
                outcome = False
                break
            stopped = x["l"] <= r["invalidation"] if d > 0 else x["h"] >= r["invalidation"]
            reached = x["h"] >= r["target_1"] if d > 0 else x["l"] <= r["target_1"]
            if stopped or reached:
                outcome = reached and not stopped
                break
        if outcome is None:                           # still open today
            break
        total += 1
        hits += bool(outcome)
        free = j + 1 if _day(candles[j]["t"]) == day else j
    return {"hits": hits, "signals": total, "rate": round(hits / total, 2) if total else None}


def _median(values: list) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def open_interest(r: dict, chain: Optional[dict]) -> dict:
    """Step 8 on a candidate: {"block": reason} or {"points", "notes", "atm", "otm", "pcr", "expiry"}."""
    d, side = r["dir"], "ce" if r["dir"] > 0 else "pe"
    rows = sorted((chain or {}).get("rows") or [], key=lambda x: x["strike"])
    oi = [(x["strike"], (x.get(side) or {}).get("oi") or 0) for x in rows]
    if not any(v for _, v in oi):
        return {"points": 0, "notes": ["option chain unavailable: open interest not checked"], "atm": None, "otm": None, "pcr": None, "expiry": None}
    strikes = [x["strike"] for x in rows]
    atm = min(strikes, key=lambda s: abs(s - r["close"]))
    further = [s for s in strikes if d * (s - atm) > 0]
    otm = (min(further) if d > 0 else max(further)) if further else None
    lo, hi = sorted((r["entry_low"] if d > 0 else r["entry_high"], r["target_1"]))
    median = _median([v for _, v in oi])
    points, notes = 0, []
    walls = [(v / median, s) for s, v in oi if lo <= s <= hi] if median else []
    if walls:
        ratio, strike = max(walls)
        if ratio >= OI_BLOCK:
            return {"block": f"{'call' if d > 0 else 'put'} open interest at {strike:g} is {ratio:.1f}x the chain median, before target_1"}
        if ratio >= OI_WARN:
            points -= 15
            notes.append(f"OI wall at {strike:g} ({ratio:.1f}x median)")
    if (d > 0 and r["target_1"] > strikes[-1]) or (d < 0 and r["target_1"] < strikes[0]):
        notes.append("target is beyond the chain window: open interest there is not checked")
    calls = sum((x.get("ce") or {}).get("oi") or 0 for x in rows)
    puts = sum((x.get("pe") or {}).get("oi") or 0 for x in rows)
    pcr = round(puts / calls, 2) if calls else None
    if pcr is not None and (pcr >= PCR_BULL if d > 0 else pcr < PCR_BEAR):
        points += 5
        notes.append(f"PCR {pcr} agrees")
    return {"points": points, "notes": notes, "atm": atm, "otm": otm, "pcr": pcr, "expiry": chain.get("expiry")}


def rank(rows: list, top: int = TOP) -> list:
    """Score (capped), then hit rate (none is last), then symbol."""
    ordered = sorted(rows, key=lambda r: (-r["score"], -(r["hit"]["rate"] if r["hit"]["rate"] is not None else -1), r["symbol"]))[:top]
    return [{**r, "rank": i + 1} for i, r in enumerate(ordered)]


def stock_symbols(universe: list) -> list:
    """The scan list without the indices."""
    out = []
    for s in universe:
        und = autotrader.underlying_of(s)
        if und and und not in INDICES and und not in out:
            out.append(und)
    return out


async def scan(symbols: list, now_ts: float, today_only: bool = True) -> dict:
    """Every step for every symbol. today_only: a stock without a closed bar of today is rejected (the automatic scan)."""
    passed, rejected, latest = [], {}, 0
    for symbol in symbols:
        try:
            if not hooks["has_options"](symbol):
                rejected[symbol] = "no options: not an F&O stock"
                continue
            candles = closed(await hooks["candles"](symbol) or [], now_ts)
            if not candles or (today_only and _day(candles[-1]["t"]) != _day(now_ts)):
                rejected[symbol] = "no closed candle today"
                continue
            latest = max(latest, candles[-1]["t"])
            limits = bands_for(symbol)
            r = await asyncio.to_thread(evaluate, candles, limits)
            if "reject" in r:
                rejected[symbol] = r["reject"]
                continue
            try:
                chain = await hooks["chain"](symbol)
            except Exception as e:
                print(f"[WARN] confluence: option chain of {symbol}: {getattr(e, 'detail', e)}")
                chain = None
            check = open_interest(r, chain)
            if "block" in check:
                rejected[symbol] = check["block"]
                continue
            hit = await asyncio.to_thread(hit_rate, candles, limits, r["dir"])
            why = ", ".join(t for t, _ in r["parts"]) + ("; " + "; ".join(check["notes"]) if check["notes"] else "")
            passed.append({**r, "symbol": symbol, "score": min(SCORE_CAP, r["score"] + check["points"]), "hit": hit, "atm": check["atm"],
                           "otm": check["otm"], "pcr": check["pcr"], "expiry": check["expiry"], "why": why})
        except Exception as e:                                        # one bad stock never stops the others
            print(f"[WARN] confluence {symbol}: {e}")
            rejected[symbol] = f"could not be checked: {type(e).__name__}"
    return {"at": int(now_ts), "bar_t": latest or None, "checked": len(symbols), "passed": len(passed), "warning": WARNING,
            "ce": rank([r for r in passed if r["dir"] > 0]), "pe": rank([r for r in passed if r["dir"] < 0]), "rejected": rejected}


def message(picks: list) -> str:
    lines = ["Intraday scan, new picks. Levels are UNDERLYING prices."]
    for r in picks:
        strikes = f"{r['atm']:g} / {r['otm']:g}" if r["atm"] is not None and r["otm"] is not None else "chain unavailable"
        hit = f"{r['hit']['hits']}/{r['hit']['signals']} hit" if r["hit"]["signals"] else "no history"
        lines.append(f"\n#{r['rank']} {r['symbol']} {r['side']}  score {r['score']}  ({hit})\n"
                     f"Entry {r['entry_low']:,.2f}-{r['entry_high']:,.2f} | Target {r['target_1']:,.2f} | Invalid {r['invalidation']:,.2f}\n"
                     f"Strikes {strikes}\n{r['why']}")
    lines.append("\n" + WARNING)
    return "\n".join(lines)


async def send_new(pool, result: dict, now: dt.datetime) -> list:
    """Telegram for the ranked picks not sent yet today (once per stock and side). Returns those sent."""
    if not await notify.wanted(pool, "confluence"):
        return []
    today = now.date().isoformat()
    try:
        sent = json.loads(await auth.get_setting(pool, SENT_KEY, "") or "{}")
    except ValueError:
        sent = {}
    keys = set(sent.get("keys") or []) if sent.get("day") == today else set()
    new = [r for r in result["ce"] + result["pe"] if f"{r['symbol']}:{r['side']}" not in keys and 0 <= now.timestamp() - (r["bar_t"] + BAR) <= FRESH]
    out = []
    for i in range(0, len(new), 5):                                   # Telegram messages have a length limit
        batch = new[i:i + 5]
        if await notify.notify(pool, "confluence", message(batch)):
            out += batch
            for r in batch:                       # followed to the target or the invalid level (signal_followup says which was reached)
                await signal_followup.register(pool, f"confluence:{today}:{r['symbol']}:{r['side']}", "intraday scan", r["symbol"], r["dir"], r["close"],
                                               r["invalidation"], r["target_1"], r["bar_t"] + BAR)
    if out:
        keys |= {f"{r['symbol']}:{r['side']}" for r in out}
        await auth.set_setting(pool, SENT_KEY, json.dumps({"day": today, "keys": sorted(keys)}))
    return out


async def run(pool, today_only: bool = True) -> Optional[dict]:
    if state["running"]:
        return None
    state["running"] = True
    try:
        universe = (await autotrader.load_settings(pool))["universe"]
        now_ts = time.time()
        result = await scan(stock_symbols(universe), now_ts, today_only)
        state.update(result=result, error=None)
        await send_new(pool, result, autotrader.now_ist())
        return result
    except Exception as e:
        state["error"] = str(e)
        print(f"[WARN] confluence scan: {e}")
        return None
    finally:
        state["running"] = False


async def loop(pool) -> None:
    """Shortly after every 5-minute candle of the market day."""
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time(), every=BAR, settle=20))
            now = autotrader.now_ist()
            if now.weekday() < 5 and FIRST_MIN <= autotrader.minutes(now) <= LAST_MIN:
                await run(pool)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] confluence loop: {e}")
            await asyncio.sleep(60)


@router.get("")
async def latest():
    return {**state, "warning": WARNING}


_tasks: set = set()


@router.post("/run")
async def run_now(request: Request):
    """Scan on demand. Outside market hours it reads the last closed candle held, and sends nothing (that candle is old)."""
    if state["running"]:
        raise HTTPException(status_code=409, detail="A scan is already running.")
    task = asyncio.create_task(run(request.app.state.pool, today_only=autotrader.market_open(autotrader.now_ist())))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"started": True}
