"""VWAP + support / resistance signals, sent to Telegram (the alerts place no order). The Backtest page runs the same rules (strategy "vwap_sr").

On the 5-minute candles of every symbol in the auto-trader's scan list. Both rules are written for one direction and mirrored for the other.

Levels (support and resistance alike), from the last 5 sessions, today's included:
  - tested prices: TESTS or more of RANGE candles stopped within TOUCH of the same high (or low) and none closed past it;
  - the previous day's high and low, and swing highs / lows (no candle within SWING each side goes beyond).
Levels closer together than MERGE are one level (a tested price keeps its own value).

Rule 1, market opening (CE; PE mirrored below VWAP)
  the day opened above VWAP (the third candle, 09:25, closed above it) -> a candle closes above a resistance -> within WAIT candles price comes back
  to that level and holds -> entry on that candle when it already closes up and above the level, else when a later one closes above its high.
  Stop VWAP - VWAP_STOP. Target the next resistance.

Rule 2, from the day's high (PE; CE mirrored from the day's low)
  HH1 = the day's high so far -> a pullback of at least DEPTH -> a second push takes out HH1 (the liquidity sweep) and fails back below it within
  SWEEP candles -> entry when a candle closes below the pullback low. Stop HH1. Target the last higher low before HH1 that is below the entry.

A symbol gets at most two signals a day: the first CE and the first PE, from whichever rule comes first.

Distances are Nifty points; another symbol uses the same share of its price (price / 25,000).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import Optional

import autotrader
import cpr_backtest as cb
import cpr_sweep as cs
import notify

KIND = "vwap_sr"
SWING = 6              # candles each side of a level's swing high / low
PIVOT = 3              # candles each side of the smaller swings of Rule 2
DAYS = 5               # sessions the levels come from (today included)
MERGE = 15.0           # points: levels closer than this are one
RANGE = 12             # candles looked at for a tested price
TESTS = 3              # candles that must stop there
TOUCH = 8.0            # points: this close to a level counts as touching it
WAIT = 12              # candles allowed for the retest, and again for the entry after it
VWAP_STOP = 20.0       # points beyond VWAP (Rule 1)
ROOM = 20.0            # points: a target nearer than this is passed over
DEPTH = 20.0           # points: the least pullback between HH1 and the sweep
SWEEP = 6              # candles the sweep may close beyond HH1 before it counts as a real breakout
OPEN_BARS = 3          # candles that decide which side of VWAP the day opened on
LAST_ENTRY = 15 * 60   # no signal on a candle starting after 15:00 IST
FRESH_S = 600          # a signal older than this (app was not running) is not sent
hooks: dict = {"candles": None}        # set by main.py: async (symbol) -> 5-minute candles {t (s), o, h, l, c, v}, about 10 days


def _mirror(c: dict) -> dict:
    return {"t": c["t"], "o": -c["o"], "h": -c["l"], "l": -c["h"], "c": -c["c"], "v": c.get("v")}


def _swings(candles: list, key: str, span: int) -> list:
    """[(index, price)] of the swing highs (key "h") or lows (key "l"): none of the `span` candles each side goes further."""
    pick = max if key == "h" else min
    return [(j, candles[j][key]) for j in range(span, len(candles) - span)
            if candles[j][key] == pick(x[key] for x in candles[j - span:j + span + 1])]


def _tested(candles: list, k: float) -> list:
    """[(candles needed, price)] where candles kept stopping: the top (and bottom) of RANGE candles that TESTS of them reached, with no
    close past it. The first value found is kept, so a level does not creep along with a slow climb."""
    out: list = []
    for end in range(TESTS, len(candles) + 1):
        part = candles[max(0, end - RANGE):end]
        for sign, key in ((1, "h"), (-1, "l")):
            edge = sign * max(sign * c[key] for c in part)
            hits = sum(1 for c in part if sign * (edge - c[key]) <= TOUCH * k)
            if hits >= TESTS and all(sign * (edge - c["c"]) > 0 for c in part) and not any(abs(edge - x) <= MERGE * k for _, x in out):
                out.append((end, edge))
    return out


class Levels:
    """The levels of one series of candles (the last sessions, then today), as they were known after any number of them."""

    def __init__(self, candles: list, prev_day: list, k: float):
        self.k = k
        self.tested = _tested(candles, k)
        self.swings = _swings(candles, "h", SWING) + _swings(candles, "l", SWING)
        self.prev = [max(c["h"] for c in prev_day), min(c["l"] for c in prev_day)] if prev_day else []
        self.seen: dict = {}

    def after(self, n: int) -> list:
        if n not in self.seen:
            out = [p for end, p in self.tested if end <= n]
            for p in sorted([p for j, p in self.swings if j + SWING < n] + self.prev, reverse=True):
                if not any(abs(p - x) <= MERGE * self.k for x in out):
                    out.append(p)
            self.seen[n] = sorted(out)
        return self.seen[n]


def levels(before: list, prev_day: list, k: float) -> list:
    """Level prices known from `before` (the last sessions' candles up to now) and the previous day's high / low, merged."""
    return Levels(before, prev_day, k).after(len(before))


def _rule1_up(today: list, vw: list, level_at, k: float) -> list:
    """Opening above VWAP, resistance broken, retested and left upwards."""
    if len(today) <= OPEN_BARS or today[OPEN_BARS - 1]["c"] <= vw[OPEN_BARS - 1]:
        return []
    out, watching, used = [], [], set()
    for i in range(OPEN_BARS, len(today)):
        c, prev = today[i], today[i - 1]
        lv = level_at(i)
        for w in list(watching):
            L = w["level"]
            if c["c"] < L - TOUCH * k or i - w["since"] > WAIT:                   # fell back through it, or took too long
                watching.remove(w)
            elif ((w["retest"] is not None and c["c"] > w["retest"]["h"])
                  or (w["retest"] is None and c["l"] <= L + TOUCH * k and c["c"] > max(L, c["o"]))) and c["c"] > vw[i]:
                watching.remove(w)
                ahead = [x for x in lv if x - c["c"] >= ROOM * k]
                stop = vw[i] - VWAP_STOP * k
                out.append({"rule": 1, "i": i, "t": c["t"], "entry": c["c"], "level": L, "vwap": vw[i], "stop": stop,
                            "target": min(ahead) if ahead else None})
            elif w["retest"] is None and c["l"] <= L + TOUCH * k:
                w["retest"], w["since"] = c, i
        for L in lv:
            if prev["c"] <= L < c["c"] and c["c"] > vw[i] and not any(abs(L - u) <= MERGE * k for u in used):
                used.add(L)
                watching.append({"level": L, "since": i, "retest": None})
    return out


def _rule2_down(today: list, vw: list, level_at, k: float) -> list:
    """The day's high swept by a second push, then the pullback low broken."""
    out, used = [], set()
    for i in range(PIVOT * 2 + 2, len(today)):
        c, prev = today[i], today[i - 1]
        for h1, high in _swings(today[:i], "h", PIVOT):
            if h1 in used or high < max(x["h"] for x in today[:h1 + 1]):          # HH1 was the day's high when it was made
                continue
            later = range(h1 + 1, i)
            h2 = next((j for j in later if today[j]["h"] > high), None)           # the first candle that takes HH1 out again
            if h2 is None or h2 - h1 < PIVOT + 1:
                continue
            low = min(x["l"] for x in today[h1 + 1:h2])
            if high - low < DEPTH * k or sum(1 for x in today[h2:i + 1] if x["c"] > high) > SWEEP:
                continue
            if not (c["c"] < low <= prev["c"]) or c["c"] >= high:
                continue
            used.add(h1)
            under = [p for j, p in _swings(today[:h1], "l", 1) if c["c"] - p >= ROOM * k]
            if under:
                target = under[-1]                                                # the last higher low before HH1
            else:
                ahead = [x for x in level_at(i) if c["c"] - x >= ROOM * k]
                target = max(ahead) if ahead else None
            out.append({"rule": 2, "i": i, "t": c["t"], "entry": c["c"], "level": high, "vwap": vw[i], "stop": high, "target": target,
                        "pullback": low, "sweep": max(x["h"] for x in today[h2:i])})
            break
    return out


def signals(candles: list, und: Optional[str], rules: str = "both") -> list:
    """The day's first CE and first PE signal of the last session in `candles` (closed candles only), oldest first; rules: "both", "1" or "2".
    Each: {rule, dir (+1 CE, -1 PE), t (candle start), entry (its close), level, stop, target (or None), vwap, [pullback, sweep]}."""
    days = cs.sessions(candles)
    dates = sorted(days)
    if len(dates) < 2:
        return []
    today = days[dates[-1]]
    prev_day = days[dates[-2]]
    history = [c for d in dates[-DAYS:-1] for c in days[d]]
    weighted = und not in ("NIFTY", "BANKNIFTY", None) and any(c.get("v") for c in today)
    vw = cb._vwap_line(today, weighted)
    k = 1.0 if und in ("NIFTY", "OPTION") else today[0]["o"] / 25000

    out = []
    for flip in (False, True):                                                    # once as written, once upside down
        turn = _mirror if flip else (lambda c: c)
        bars, hist, prev = [turn(c) for c in today], [turn(c) for c in history], [turn(c) for c in prev_day]
        line = [-v for v in vw] if flip else vw

        known = Levels(hist + bars, prev, k)

        def level_at(i, known=known, base=len(hist)):
            return known.after(base + i)

        for rule, direction in ((_rule1_up, 1), (_rule2_down, -1)):              # as written: Rule 1 buys CE, Rule 2 buys PE
            for s in rule(bars, line, level_at, k):
                if cb._minute(today[s["i"]]) > LAST_ENTRY:
                    continue
                if flip:
                    for key in ("entry", "level", "vwap", "stop", "target", "pullback", "sweep"):
                        if s.get(key) is not None:
                            s[key] = -s[key]
                out.append({**s, "dir": -direction if flip else direction})
    first: dict = {}                                                              # one CE and one PE a day
    for s in sorted(out, key=lambda s: (s["t"], s["rule"])):
        if rules in ("both", str(s["rule"])):
            first.setdefault(s["dir"], s)
    return sorted(first.values(), key=lambda s: (s["t"], s["rule"]))


HEADINGS = {1: "RULE 1: VWAP OPENING + RETEST BREAKOUT", 2: "RULE 2: LIQUIDITY SWEEP REVERSAL"}


def message(symbol: str, s: dict) -> str:
    up = s["dir"] > 0
    at = dt.datetime.fromtimestamp(s["t"] + 300, autotrader.IST).strftime("%H:%M")
    if s["rule"] == 1:
        why = f"Broke and retested {'resistance' if up else 'support'} {s['level']:,.2f}, {'above' if up else 'below'} VWAP {s['vwap']:,.2f}"
        stop = f"Stop {s['stop']:,.2f} ({'below' if up else 'above'} VWAP)"
        goal = f"next {'resistance' if up else 'support'}"
    else:
        name = "LL1" if up else "HH1"
        why = f"{name} {s['level']:,.2f} swept to {s['sweep']:,.2f}, then {'lower high' if up else 'higher low'} {s['pullback']:,.2f} broken"
        stop = f"Stop {s['stop']:,.2f} ({name} {'support' if up else 'resistance'})"
        goal = f"previous {'LH' if up else 'HL'} from {name}"
    target = f"Target {s['target']:,.2f} ({goal})" if s["target"] is not None else "Target: no level ahead"
    risk = abs(s["entry"] - s["stop"])
    size = f"Risk {risk:,.2f}" + (f" · reward {abs(s['target'] - s['entry']):,.2f}" if s["target"] is not None else "")
    return "\n".join([HEADINGS[s["rule"]], f"BUY {'CE' if up else 'PE'} · {symbol}", f"Price {s['entry']:,.2f} at {at} (5-minute close)",
                      why, stop, target, size, "A signal only, not a recommendation. Nothing was ordered."])


async def scan(pool, symbols: list, now: Optional[dt.datetime] = None) -> list:
    """Look at each symbol once and send the signals of the candle(s) just closed. Returns [(symbol, signal)] sent."""
    now = now or autotrader.now_ist()
    sent = []
    for symbol in symbols:
        try:
            candles = [c for c in await hooks["candles"](symbol) or [] if c["t"] + 300 <= now.timestamp()]
            if not candles or cs._ist(candles[-1]).date() != now.date():
                continue
            for s in signals(candles, autotrader.underlying_of(symbol)):
                if now.timestamp() - (s["t"] + 300) > FRESH_S:
                    continue
                if await notify.notify(pool, KIND, message(symbol, s), key=f"{KIND}:{symbol}:{s['rule']}:{s['dir']}:{s['t']}"):
                    sent.append((symbol, s))
        except Exception as e:                                                    # one bad symbol must never stop the others
            print(f"[WARN] VWAP + S/R scan {symbol}: {e}")
    return sent


async def loop(pool) -> None:
    """Just after every 5-minute candle in market hours, when the alert is switched on."""
    while True:
        try:
            await asyncio.sleep(autotrader.seconds_to_next_run(time.time()))
            now = autotrader.now_ist()
            minute = now.hour * 60 + now.minute
            if now.weekday() >= 5 or not 9 * 60 + 30 <= minute <= LAST_ENTRY + 10:
                continue
            cfg = await notify.load_settings(pool)
            if not (cfg["enabled"] and cfg.get(KIND) and notify.configured()):
                continue
            await scan(pool, (await autotrader.load_settings(pool))["universe"])
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[WARN] VWAP + S/R: {e}")
            await asyncio.sleep(60)
