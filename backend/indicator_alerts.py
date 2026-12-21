"""Telegram alerts for the indicator crossings the chart marks (frontend/js/indicator-marks.js): the EMA 9 / 21 crossing, the close crossing the VWAP and the close
crossing the CPR top / bottom, on 5-minute candles of every symbol with Alerts on (the Nifty and the scan list). One message per symbol and candle.
These are the indicators' own crossings, not trade signals: nothing here places an order. Off until the "indicators" alert is ticked."""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import Optional

import autotrader
import cpr_sweep as cs
import notify
import research
import strategy_live as sl

KIND = "indicators"
WARMUP = 21                       # the slow EMA needs about this many candles before a crossing means anything
FRESH = 180                       # seconds after the candle closed during which its crossing is still sent
TF = 5


def _ema(closes: list, n: int) -> list:
    out: list = []
    for c in closes:
        out.append(out[-1] + 2 / (n + 1) * (c - out[-1]) if out else c)
    return out


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def crossings(candles: list) -> list:
    """Every crossing in the candles ({t, kind: EMA / VWAP / CPR, dir: 1 up, -1 down, close, level}), oldest first, worked out as the chart does:
    the EMAs run over the whole series, the VWAP restarts each day (volume weighted, each candle counts 1 when there is no volume),
    the CPR is the previous session's."""
    out: list = []
    if len(candles) < 2:
        return out
    fast, slow = _ema([c["c"] for c in candles], 9), _ema([c["c"] for c in candles], 21)
    by = cs.sessions(candles)
    days = sorted(by)
    cpr = {d: cs.cpr_levels(by[days[i - 1]]) for i, d in enumerate(days) if i}
    day, tpv, vol, vwap = None, 0.0, 0.0, []
    for c in candles:
        d = cs._ist(c).date()
        if d != day:
            day, tpv, vol = d, 0.0, 0.0
        w = c.get("v") or 1
        tpv += (c["h"] + c["l"] + c["c"]) / 3 * w
        vol += w
        vwap.append(tpv / vol)
    for i in range(1, len(candles)):
        c, p = candles[i], candles[i - 1]
        if i >= WARMUP:
            was, now = _sign(fast[i - 1] - slow[i - 1]), _sign(fast[i] - slow[i])
            if now and was and now != was:
                out.append({"t": c["t"], "kind": "EMA", "dir": now, "close": c["c"], "level": slow[i]})
        d = cs._ist(c).date()
        if d != cs._ist(p).date():
            continue                                                  # a new session: nothing to cross yet
        if p["c"] <= vwap[i - 1] and c["c"] > vwap[i]:
            out.append({"t": c["t"], "kind": "VWAP", "dir": 1, "close": c["c"], "level": vwap[i]})
        elif p["c"] >= vwap[i - 1] and c["c"] < vwap[i]:
            out.append({"t": c["t"], "kind": "VWAP", "dir": -1, "close": c["c"], "level": vwap[i]})
        L = cpr.get(d)
        if L:
            if p["c"] <= L["top"] < c["c"]:
                out.append({"t": c["t"], "kind": "CPR", "dir": 1, "close": c["c"], "level": L["top"]})
            elif p["c"] >= L["bottom"] > c["c"]:
                out.append({"t": c["t"], "kind": "CPR", "dir": -1, "close": c["c"], "level": L["bottom"]})
    return out


def message(symbol: str, found: list) -> str:
    """One Telegram message for the crossings of one candle."""
    at = dt.datetime.fromtimestamp(found[0]["t"], autotrader.IST).strftime("%H:%M")
    lines = [f"INDICATOR CROSSING · {symbol} ({TF}-minute candle {at})"]
    for f in found:
        up = f["dir"] > 0
        if f["kind"] == "EMA":
            lines.append(f"EMA 9 crossed {'above' if up else 'below'} EMA 21 (close {f['close']:,.2f})")
        elif f["kind"] == "VWAP":
            lines.append(f"Close {f['close']:,.2f} crossed {'above' if up else 'below'} the VWAP {f['level']:,.2f}")
        else:
            lines.append(f"Close {f['close']:,.2f} broke {'above the CPR top' if up else 'below the CPR bottom'} {f['level']:,.2f}")
    lines += ["An indicator crossing, not a trade signal.", research.DISCLOSURE]
    return "\n".join(lines)


async def alerts(pool, now: Optional[dt.datetime] = None) -> list:
    """Send the crossings of the candle that just closed, for each symbol with Alerts on. Returns [(symbol, found)] sent."""
    now = now or autotrader.now_ist()
    minute = now.hour * 60 + now.minute
    if now.weekday() >= 5 or not sl.FIRST_MIN <= minute <= sl.LAST_MIN or not await notify.wanted(pool, KIND):
        return []
    s = await sl.load(pool)
    sent = []
    for symbol in sl.symbol_list((await autotrader.load_settings(pool))["universe"]):
        try:
            if not sl.allowed(sl.und_of(symbol)) or not sl.symbol_cfg(symbol, s["strategies"], s["symbols"])["alert"]:        # the indices only
                continue
            candles = cs.completed(await sl.hooks["candles"](symbol, TF) or [], now.timestamp())
            if not candles or cs._ist(candles[-1]).date() != now.date():
                continue
            fresh = [f for f in crossings(candles) if 0 <= now.timestamp() - (f["t"] + TF * 60) <= FRESH]
            if not fresh:
                continue
            key = f"indicators:{symbol}:{fresh[0]['t']}:{','.join(sorted(f['kind'] + str(f['dir']) for f in fresh))}"
            if await notify.notify(pool, KIND, message(symbol, fresh), key=key):
                sent.append((symbol, fresh))
        except Exception as err:                                      # one bad symbol must never stop the others
            print(f"[WARN] Indicator alert {symbol}: {err}")
    return sent


async def loop(pool) -> None:
    """Just after every 1-minute candle (a 5-minute candle's crossing is sent once: the message key is the candle)."""
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time(), every=60, settle=10))
            await alerts(pool)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] Indicator alerts: {e}")
            await asyncio.sleep(60)
