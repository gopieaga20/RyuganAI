"""Fibonacci extension: buy the turn after a retracement to 0.5 / 0.618 of the day's swing. One session's candles. A CE below; a PE is the mirror image.

Leg: from the day's low to the highest high since it. level(r) = low + r * (high - low), as TradingView's trend-based fib extension drawn from the swing.
(A PE leg runs from the day's high to the lowest low since it.) Only legs of at least `min_leg` count. A new high redraws the leg; a new day low starts it again.
Retracement: price comes back to 0.618. Armed: a candle then closes back above 0.618 (a close back under it disarms).
Entry: a later green candle closes above the previous candle's high; bought at the next candle's open. One entry a leg.
Stop: `buffer` beyond 0.5. Target 1 = 1.0 (half is booked there and the stop moves to the entry); target 2 = 2.0 for the rest; else 15:15 (cpr_backtest.simulate).
One side (on by default): only the side of the day's bigger swing so far, the one the Fib is drawn on. After a large rise, its pullback is not sold as a PE.
"""
import datetime as dt

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _minute(c) -> int:
    t = dt.datetime.fromtimestamp(c["t"], _IST)
    return t.hour * 60 + t.minute


def _biggest(candles: list, d: int) -> float:
    """The largest rise (d = 1: a low to a later high) or fall (d = -1) within these candles."""
    ahead, back = ("h", "l") if d > 0 else ("l", "h")
    start, best = None, 0.0
    for c in candles:
        if start is None or d * (c[back] - start) < 0:
            start = c[back]
        best = max(best, d * (c[ahead] - start))
    return best


def signals(today: list, min_leg: float = 80.0, buffer: float = 10.0, first_min: int = 570, last_min: int = 870, one_side: bool = True) -> list:
    """The entries of one session, oldest first: {t (the confirming candle), dir, close, rule_stop, t1, rule_target (2.0), leg {start, end, from (time)},
    fib_rule (1: the leg ends at the day's extreme; 2: it does not, a turn from the other extreme)}. Entry times are the next candle's, first_min to last_min."""
    out = []
    for d in (1, -1):
        ahead, back = ("h", "l") if d > 0 else ("l", "h")              # the side the leg runs to / starts from
        start = end = since = used = None
        touched = armed = False
        for i, c in enumerate(today):
            if armed and i + 1 < len(today):
                if d * (c["c"] - c["o"]) > 0 and d * (c["c"] - today[i - 1][ahead]) > 0:
                    size = end - start
                    stop = start + 0.5 * size - d * buffer
                    if d * (today[i + 1]["o"] - stop) > 0 and (start, end) != used and first_min <= _minute(today[i + 1]) <= last_min:
                        seen = today[:i + 1]
                        wanted = not one_side or _biggest(seen, d) >= _biggest(seen, -d)
                        extreme = max(x["h"] for x in today[:i]) if d > 0 else min(x["l"] for x in today[:i])
                        out += [] if not wanted else [{"t": c["t"], "dir": d, "close": c["c"], "rule_stop": stop, "t1": end, "rule_target": start + 2 * size,
                                    "leg": {"start": start, "end": end, "from": since}, "fib_rule": 1 if d * (end - extreme) >= 0 else 2}]
                        used, armed, touched = (start, end), False, False
            if start is None or d * (c[back] - start) < 0:
                start, end, since, touched, armed = c[back], c[back], c["t"], False, False
                continue
            if d * (c[ahead] - end) > 0:
                end, touched, armed = c[ahead], False, False
                continue
            if d * (end - start) < min_leg:
                continue
            entry_level = start + 0.618 * (end - start)
            if d * (c[back] - entry_level) <= 0:
                touched = True
            if touched:
                armed = d * (c["c"] - entry_level) > 0
    return sorted(out, key=lambda s: s["t"])


def level_set(levels, today: list, d: int) -> list:
    """The levels a trade of direction d meets: a CE the resistance above (yesterday's high, R1, the first 15 minutes' high), a PE the support below
    (yesterday's low, S1, the first 15 minutes' low); both also the CPR's top, bottom and pivot. `levels` is cpr_sweep's dict for the day (None: only the opening range counts)."""
    opening = [c for c in today if _minute(c) < 570]
    out = [levels["pdh"], levels["r1"]] if levels and d > 0 else [levels["pdl"], levels["s1"]] if levels else []
    if levels:
        out += [levels["top"], levels["bottom"], levels["pivot"]]
    if opening:
        out.append(max(c["h"] for c in opening) if d > 0 else min(c["l"] for c in opening))
    return out


def wait_breakout(today: list, entry_c: dict, entry: float, d: int, lv: list, near: float, last_min: int = 870):
    """A level within `near` points ahead of the entry (0 to near): wait for a candle to close beyond it and buy at the next candle's open (again checked against the
    levels). Returns (the entry candle, its open), the first candle itself when nothing is near, or None when price never breaks through before last_min / the close."""
    i = next(j for j, c in enumerate(today) if c["t"] == entry_c["t"])
    while True:
        block = [x for x in lv if 0 <= d * (x - entry) <= near]
        if not block:
            return today[i], entry
        far = max(block, key=lambda x: d * x)
        j = next((j for j in range(i, len(today)) if d * (today[j]["c"] - far) > 0), None)
        if j is None or j + 1 >= len(today) or _minute(today[j + 1]) > last_min:
            return None
        i, entry = j + 1, today[j + 1]["o"]


def zones(sig: dict, until: int) -> list:
    """What the charts draw for one taken trade: the 0.5-0.618 band and the 0, 1.0 and 2.0 lines, from where the leg began to the trade's exit."""
    leg, d = sig["leg"], sig["dir"]
    at = lambda r: round(leg["start"] + r * (leg["end"] - leg["start"]), 2)
    box = lambda a, b, label, dashed: {"kind": "fib", "dir": d, "from": leg["from"], "to": until, "top": max(a, b), "bottom": min(a, b), "label": label, "dashed": dashed}
    return [box(at(0.5), at(0.618), "Fib 0.5-0.618", False), box(at(0), at(0), "0", True), box(at(1), at(1), "1.0", True), box(at(2), at(2), "2.0", True)]
