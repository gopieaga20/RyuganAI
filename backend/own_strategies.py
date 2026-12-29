"""The owner's intraday strategies (keys r_*). CE rules below; a PE is the mirror image. Targets: R1 then R2 (S1 then S2) of the previous session's
floor pivots; a day that opens past R1 (S1), or an entry past it, aims at R2 (S2) only. A fixed-points stop or target replaces the rule's own.

r_orbx   first 5 minutes   entry on a retracement candle's far end at the first 5-minute candle's high / low (without `retest`: a close beyond by a buffer) (also: a close back inside it, across VWAP, in at that close); stop 1.5 ATR
                            (at least 0.3%); targets 1R and 2R. A failed break frees that side again.
r_cpr    CPR + VWAP        a candle opens AND closes above both the CPR top and VWAP, then (retest) price comes back to that line and closes above it again.
                            On a gap day: the same candle, but only after price has come back to the pivot.
                            Every r_cpr entry signal candle opens and closes above the CPR top and VWAP.
r_pivot  VWAP + pivot      a close crosses above VWAP and is above the pivot. On a gap day instead: a retest of VWAP or the pivot that closes above both.
r_smc    SMC               liquidity sweep, break of structure, a fair value gap in that move, then a return into the gap at the 0.62-0.79 retracement.
r_orb    first 15 minutes  the 9:15-9:30 candle's high (green: CE) or low (red: PE) is closed beyond on high volume, a pullback candle forms, entry on its
                           high / low. A close back inside first: the other side, on the failing candle's low / high.
r_cprorb CPR + VWAP + 15m a close above the 9:15-9:30 high, the CPR top and VWAP, then price comes back to the broken level (the higher of that high and
                            the CPR top) and closes above it and VWAP; entry when that candle's high is crossed.
                            Also (reverse): after the first 15 minutes, a green candle that turns up from S1 or S2 (PE: a red one from R1 or R2), entry on its
                            high, stop beyond its low.
r_levels CPR + S/R          lines: S3, S2, S1, the CPR bottom and top, R1, R2, R3. Price holds wholly above a line, comes down to it and a green candle closes
                            above it again (a retest after a breakout, or a bounce off support); entry when that candle's high is crossed. The stop is a close
                            back below that line; the targets are the next two lines above.
                            A reversal from S1 / S2 (PE: R1 / R2) is looser: the green candle or the one before it reached the line, wherever price was
                            earlier, and the candle closes above it (the first such candle).
                            Every r_levels entry needs the day's swing structure first (formed): no CE while price is still making new lows.
Stop: a candle CLOSES back across VWAP (r_pivot, r_orb, r_cprorb: beyond the far end of the breakout candle); r_cpr: a candle OPENS AND CLOSES back across it; r_smc: the sweep candle's low, on a touch.
r_cpr only: a signal candle that closes farther than `max_away` from the CPR (its nearer edge) or from VWAP is skipped. Target "lock": the rule's targets, but
once the fixed points are reached, a candle against the trade that closes beyond the one before
(before Target 1) ends it at its close; after Target 1 the stop moves to the fixed points.
Price action: the entry candle must be a confirming one (`pa_entry`); an engulfing candle the other way closes the trade (`pa_exit`).
Entry: r_cpr at the signal candle's close; the others at the next candle's open. A gap day opens beyond both yesterday's close and the CPR."""
import datetime as dt

import doc_strategies as ds

NAMES = {"r_cpr": "S1. CPR + VWAP breakout", "r_pivot": "S2. VWAP + Pivot Points", "r_smc": "S3. SMC sweep + BOS + FVG + OTE", "r_orb": "S4. First 15 min high/low + VWAP",
         "r_cprorb": "S5. CPR + VWAP + first 15 min",
         "r_levels": "S6. CPR + Support / Resistance",
         "r_orbx": "S7. First 5-min candle breakout",
         "r_ce": "S8. Chandelier Exit trend flip"}                                 # its rules are in chandelier.py
ORB_END = 9 * 60 + 30
OPEN_MINUTE, FIVE = 9 * 60 + 15, 5                                      # r_orbx: the range is the first 5 minutes
FAILED_WITHIN, HELD_OUTSIDE = 5, 2                                      # r_orbx: a failed break, in candles
ATR_LEN, ATR_STOP, MIN_STOP = 14, 1.5, 0.003                            # r_orbx: the stop, 1.5 ATR and at least 0.3% of price
BREAK_WAIT = 3
RETEST_WAIT = 12                       # candles after the breakout in which the retracement must come
OTE_FROM, OTE_TO = 0.62, 0.79


def pivot_levels(prev: list) -> dict:
    """{P, TC, BC, R1, S1, R2, S2, R3, S3} of the previous session."""
    h, l, c = max(x["h"] for x in prev), min(x["l"] for x in prev), prev[-1]["c"]
    p = (h + l + c) / 3
    a = (h + l) / 2
    return {"P": p, "TC": max(a, 2 * p - a), "BC": min(a, 2 * p - a), "R1": 2 * p - l, "S1": 2 * p - h, "R2": p + h - l, "S2": p - (h - l),
            "R3": 2 * p + h - 2 * l, "S3": 2 * p - (2 * h - l)}


LINE_NAMES = ("S3", "S2", "S1", "BC", "TC", "R1", "R2", "R3")
CPR_LINE, PIVOT_LINE, UP_LINE, DOWN_LINE, RANGE_LINE = "#a78bfa", "#fbbf24", "#4ade80", "#f87171", "#22d3ee"
ORB_LINE = "#d946ef"
# the pivot lines each strategy's rules look at; R1 / R2 / S1 / S2 are also the targets of S1-S5
DRAWN = {"r_cpr": ("TC", "BC", "P"), "r_pivot": ("P",), "r_smc": (), "r_orb": (), "r_cprorb": ("TC", "BC", "S1", "S2", "R1", "R2"), "r_levels": LINE_NAMES, "r_orbx": ()}
TARGETS = ("r_cpr", "r_pivot", "r_smc", "r_orb", "r_cprorb")


def drawing(key: str, today: list, before: list, pivot_targets: bool = True) -> dict:
    """What the backtest chart draws for one day of a strategy: only the lines its rules use. {own, vwap (draw VWAP), steps, lines}."""
    out = {"own": True, "vwap": key != "r_levels", "steps": [], "lines": []}
    if not today:
        return out

    def add(title: str, price: float, color: str, dashed: bool = False) -> None:
        out["lines"].append({"title": title, "color": color, "dashed": dashed, "points": [{"t": c["t"], "v": round(price, 2)} for c in today]})

    if before:
        day = lambda c: dt.datetime.fromtimestamp(c["t"], ds._IST).date()
        lv = pivot_levels([c for c in before if day(c) == day(before[-1])])
        names = DRAWN[key] + (("R1", "R2", "S1", "S2") if pivot_targets and key in TARGETS else ())
        for name in dict.fromkeys(names):
            title = {"TC": "CPR top", "BC": "CPR bottom", "P": "Pivot"}.get(name, name)
            color = CPR_LINE if name in ("TC", "BC") else PIVOT_LINE if name == "P" else UP_LINE if name[0] == "R" else DOWN_LINE
            add(title, lv[name], color, name == "P")
    first = [c for c in today if ds._minute(c) < ORB_END]
    if key in ("r_orb", "r_cprorb") and first:
        add("15m high", max(c["h"] for c in first), RANGE_LINE)
        add("15m low", min(c["l"] for c in first), RANGE_LINE)
    opening = [c for c in today if ds._minute(c) < OPEN_MINUTE + FIVE]
    if key == "r_orbx" and opening:                                      # the first 5-minute candle's high, low and middle
        high, low = max(c["h"] for c in opening), min(c["l"] for c in opening)
        add("ORB high", high, ORB_LINE)
        add("ORB mid", (high + low) / 2, ORB_LINE, True)
        add("ORB low", low, ORB_LINE)
    return out


def confirms(c: dict, prev: dict, d: int) -> bool:
    """A price-action candle for direction d: the right colour and a solid body, an engulfing body, or a long rejection wick against the other side."""
    rng, body = c["h"] - c["l"], d * (c["c"] - c["o"])
    if rng <= 0 or body <= 0:
        return False
    wick = min(c["o"], c["c"]) - c["l"] if d > 0 else c["h"] - max(c["o"], c["c"])
    return body >= 0.5 * rng or wick >= 0.5 * rng or engulfs(c, prev, d)


def engulfs(c: dict, prev: dict, d: int) -> bool:
    """c's body covers prev's body, prev being the other colour."""
    return d * (c["c"] - c["o"]) > 0 and d * (prev["c"] - prev["o"]) < 0 and d * (c["o"] - prev["c"]) <= 0 and d * (c["c"] - prev["o"]) >= 0


def _gap(today, prev, lv) -> bool:
    opened, pdc = today[0]["o"], prev[-1]["c"]
    return opened > max(pdc, lv["TC"]) or opened < min(pdc, lv["BC"])


def undecided(c: dict) -> bool:
    """A doji, a hammer or an inverted hammer, of either colour: a body of a tenth of the range or less, or one long wick
    (at least 1.5 times the body) with the body sitting at the other end."""
    rng, body = c["h"] - c["l"], abs(c["c"] - c["o"])
    if rng <= 0 or body <= 0.1 * rng:
        return True
    top, bottom = c["h"] - max(c["o"], c["c"]), min(c["o"], c["c"]) - c["l"]
    return any(wick >= 1.5 * body and other <= 0.15 * rng for wick, other in ((bottom, top), (top, bottom)))


def beyond(c: dict, line: float, d: int) -> bool:
    """The whole body is past the line: the candle opened and closed beyond it."""
    return d * (c["o"] - line) > 0 and d * (c["c"] - line) > 0


def _breakouts(key, today, prev, lv, vwap, pa_entry) -> list:
    """r_cpr, r_pivot: [(index, direction)]."""
    out = []
    gap = _gap(today, prev, lv)
    armed = {1: True, -1: True}                              # r_cpr: one signal each time the body moves past the lines
    touched = bool(today) and today[0]["l"] <= lv["P"] <= today[0]["h"]       # r_cpr on a gap day: has price retested the pivot yet
    for i in range(1, len(today)):
        c, b = today[i], today[i - 1]
        touched = touched or c["l"] <= lv["P"] <= c["h"]
        for d in (1, -1):
            if key == "r_cpr":
                line = max(lv["TC"], vwap[i]) if d > 0 else min(lv["BC"], vwap[i])
                if not beyond(c, line, d):
                    armed[d], hit = True, False
                elif gap and not touched:
                    hit = False
                else:
                    hit = armed[d] and (not pa_entry or confirms(c, b, d))
                    armed[d] = armed[d] and not hit
            else:                                                  # r_pivot: the close crosses VWAP
                hit = d * (c["c"] - vwap[i]) > 0 >= d * (b["c"] - vwap[i - 1])
            if hit:
                out.append((i, d))
    return out


def _retest(today, i: int, d: int, lv: dict, vwap: list, pa_entry: bool):
    """The first candle after the breakout at i that comes back to the broken line (the CPR edge or VWAP, whichever is farther) and still opens and closes beyond it.
    A candle that opens and closes back across VWAP, or no such candle within RETEST_WAIT, ends the wait."""
    edge, far = lv["TC" if d > 0 else "BC"], max if d > 0 else min
    for j in range(i + 1, min(i + 1 + RETEST_WAIT, len(today))):
        c, line = today[j], far(edge, vwap[j])
        if beyond(c, vwap[j], -d):
            return None
        if d * ((c["l"] if d > 0 else c["h"]) - line) <= 0 and beyond(c, line, d) and (not pa_entry or confirms(c, today[j - 1], d)):
            return j
    return None


def solid(c: dict, line: float, d: int) -> bool:
    """A green candle wholly above the line (CE), a red one wholly below it (PE)."""
    return d * (c["c"] - c["o"]) > 0 and beyond(c, line, d)


def _line_retest(today, i: int, d: int, line: list, pa_entry: bool, body: bool = False):
    """r_pivot (line: VWAP): the first candle after the cross at i that comes back to the line and still
    closes beyond it. A close back across it ends the wait."""
    for j in range(i + 1, min(i + 1 + RETEST_WAIT, len(today))):
        c = today[j]
        if d * (c["c"] - line[j]) <= 0:
            return None
        if d * ((c["l"] if d > 0 else c["h"]) - line[j]) <= 0 and (not pa_entry or confirms(c, today[j - 1], d)) and (not body or solid(c, line[j], d)):
            return j
    return None


def _orb(today: list, before: list, vwap: list, vol_mult: float, colour: bool = True) -> list:
    """[{i: signal candle, d, n: entry candle, price, cross: the candle whose far end is the stop}]. The first 15 minutes' colour picks the side."""
    first = [c for c in today if ds._minute(c) < ORB_END]
    if not first or first[-1]["c"] == first[0]["o"]:
        return []
    d = 1 if first[-1]["c"] > first[0]["o"] else -1
    level = max(c["h"] for c in first) if d > 0 else min(c["l"] for c in first)
    end = lambda c, side: c["h" if side > 0 else "l"]                    # the candle's far end that way
    past = lambda c, mark, side: c["o"] if side * (c["o"] - mark) > 0 else mark      # fill of a stop order at mark
    shown = before[-20:]
    vols = [c.get("fv", c.get("v")) or 0 for c in shown + today]         # an index has its future's volume as "fv"

    def busy(i: int) -> bool:
        last = vols[max(0, len(shown) + i - 20):len(shown) + i]
        return vol_mult <= 0 or (sum(last) > 0 and vols[len(shown) + i] >= vol_mult * sum(last) / len(last))

    wrong = lambda c, side: colour and side * (c["c"] - c["o"]) < 0      # a red signal candle for CE, a green one for PE
    out = []
    for i in range(len(first), len(today)):
        if not (d * (today[i]["c"] - level) > 0 >= d * (today[i - 1]["c"] - level) and busy(i)):
            continue
        pull = None                                                      # the pullback candle waiting to be crossed
        for j in range(i + 1, min(i + 1 + RETEST_WAIT, len(today))):
            c = today[j]
            if pull is not None and d * (end(c, d) - end(today[pull], d)) > 0:
                out.append({"i": pull, "d": d, "n": j, "price": past(c, end(today[pull], d), d), "cross": i})
                break
            if d * (c["c"] - level) <= 0:                                # the breakout failed: the other side
                if d * (c["c"] - vwap[j]) < 0 and not wrong(c, -d):
                    mark = end(c, -d)
                    for k in range(j + 1, min(j + 1 + BREAK_WAIT, len(today))):
                        if -d * (end(today[k], -d) - mark) > 0:
                            out.append({"i": j, "d": -d, "n": k, "price": past(today[k], mark, -d), "cross": j})
                            break
                        if d * (today[k]["c"] - level) > 0:
                            break
                break
            if d * (end(c, d) - end(today[j - 1], d)) < 0:               # a lower high (higher low): the swing is forming
                pull = j if d * (c["c"] - vwap[j]) > 0 and not wrong(c, d) else None
    return out


def _atr(bars: list, k: int) -> float:
    """r_orbx: the mean true range of the ATR_LEN candles up to bars[k]."""
    window = range(max(1, k - ATR_LEN + 1), k + 1)
    return sum(max(bars[j]["h"], bars[j - 1]["c"]) - min(bars[j]["l"], bars[j - 1]["c"]) for j in window) / len(window)


def _five_orb(today: list, before: list, buffer_pct: float, vwap: list = None) -> list:
    """r_orbx: [(index, direction, stop distance)]. The range is the first 5-minute candle's high and low; a later close beyond it by the buffer (the
    larger of buffer_pct of price and a tenth of the ATR) signals. Each side signals once, again only after a failed break: a close back inside within
    FAILED_WITHIN candles, before HELD_OUTSIDE closes in a row outside.
    With `vwap`, a second entry: after a close below the range, the first candle to close back inside it and above VWAP is a CE (PE: after a close
    above, back inside and below VWAP). A close out through the other side first ends the wait."""
    if len(today) < 2 or today[1]["t"] - today[0]["t"] > 60 * FIVE:          # longer candles have no 5-minute range
        return []
    inside = [c for c in today if ds._minute(c) < OPEN_MINUTE + FIVE]
    if not inside:
        return []
    high, low = max(c["h"] for c in inside), min(c["l"] for c in inside)
    bars = before[-ATR_LEN:] + today
    first = len(bars) - len(today)
    out, gone = [], {1: False, -1: False}                                # gone[d]: closed beyond the other side, waiting to come back
    live = {1: None, -1: None}                                  # live[d]: the break that used up that side of its range
    for i in range(1, len(today)):
        c, b = today[i], today[i - 1]
        if ds._minute(c) < OPEN_MINUTE + FIVE:
            continue
        atr = _atr(bars, first + i)
        gap = max(c["c"] * buffer_pct / 100, atr * 0.1)
        risk = max(atr * ATR_STOP, c["c"] * MIN_STOP)
        for d in (1, -1):
            if vwap is not None:
                if d * (c["c"] - (low if d > 0 else high)) < 0:
                    gone[d] = True
                elif d * (c["c"] - (high if d > 0 else low)) > 0:
                    gone[d] = False
                elif gone[d] and d * (c["c"] - vwap[i]) > 0:
                    gone[d] = False
                    out.append((i, d, risk))
            x = live[d]
            if x:
                if d * (c["c"] - x["level"]) > 0:
                    x["outside"] += 1
                else:
                    if i - x["i"] <= FAILED_WITHIN and x["outside"] < HELD_OUTSIDE and low < c["c"] < high:
                        live[d] = None
                    else:
                        x["outside"] = 0
                continue
            level = high if d > 0 else low
            mark = level + d * gap
            if d * (c["c"] - mark) > 0 >= d * (b["c"] - mark):
                live[d] = {"level": level, "i": i, "outside": 0}
                out.append((i, d, risk))
    return sorted(out)


def _orb_pullback(today: list, before: list, vwap: list) -> list:
    """r_orbx's breakout entry after a retracement: [(setup index, direction, stop distance, entry index, price)]. CE: a red candle whose high is above the
    first 5-minute candle's high and that closes above VWAP, then its high crossed within BREAK_WAIT candles (a newer such candle takes over; a close under
    VWAP cancels). PE is the mirror image. A side enters again only after a close back inside the range within FAILED_WITHIN candles."""
    if len(today) < 3 or today[1]["t"] - today[0]["t"] > 60 * FIVE:
        return []
    inside = [c for c in today if ds._minute(c) < OPEN_MINUTE + FIVE]
    if not inside:
        return []
    edge = {1: max(c["h"] for c in inside), -1: min(c["l"] for c in inside)}
    bars = before[-ATR_LEN:] + today
    first = len(bars) - len(today)
    out, setup, done = [], {1: None, -1: None}, {1: None, -1: None}
    for i, c in enumerate(today):
        if ds._minute(c) < OPEN_MINUTE + FIVE:
            continue
        for d in (1, -1):
            far = "h" if d > 0 else "l"
            j = setup[d]
            if j is not None:
                level = today[j][far]
                if i - j > BREAK_WAIT:
                    setup[d] = None
                elif d * (c[far] - level) > 0:
                    out.append((j, d, max(_atr(bars, first + j) * ATR_STOP, today[j]["c"] * MIN_STOP), i, c["o"] if d * (c["o"] - level) > 0 else level))
                    setup[d], done[d] = None, i
                    continue
                elif d * (c["c"] - vwap[i]) <= 0:
                    setup[d] = None
            if done[d] is not None:
                if i - done[d] <= FAILED_WITHIN and d * (c["c"] - edge[d]) < 0:
                    done[d] = None
                continue
            if d * (c["c"] - c["o"]) < 0 and d * (c[far] - edge[d]) > 0 and d * (c["c"] - vwap[i]) > 0:
                setup[d] = i
    return out


def _cpr_orb(today: list, lv: dict, vwap: list, pa_entry: bool) -> list:
    """r_cprorb, in _orb's shape. A close goes beyond the first 15 minutes, the CPR and VWAP; price comes back to the broken level and holds; entry when that
    candle's far end is crossed. A close back inside the level ends the wait."""
    first = [c for c in today if ds._minute(c) < ORB_END]
    if not first:
        return []
    out = []
    for d in (1, -1):
        level = max(max(c["h"] for c in first), lv["TC"]) if d > 0 else min(min(c["l"] for c in first), lv["BC"])
        end = lambda c: c["h" if d > 0 else "l"]
        clear = lambda i: d * (today[i]["c"] - level) > 0 and d * (today[i]["c"] - vwap[i]) > 0
        for i in range(len(first), len(today)):
            if not clear(i) or clear(i - 1):
                continue
            pull = None                                                  # the retracement candle waiting to be crossed
            for j in range(i + 1, min(i + 1 + RETEST_WAIT, len(today))):
                c = today[j]
                if pull is not None and d * (end(c) - end(today[pull])) > 0:
                    mark = end(today[pull])
                    out.append({"i": pull, "d": d, "n": j, "price": c["o"] if d * (c["o"] - mark) > 0 else mark, "cross": i})
                    break
                if d * (c["c"] - level) <= 0:
                    break
                touched = d * ((c["l"] if d > 0 else c["h"]) - level) <= 0 and clear(j) and (not pa_entry or confirms(c, today[j - 1], d))
                if touched:
                    pull = j
                elif pull is not None and j - pull >= BREAK_WAIT:          # not crossed in time
                    pull = None
    return out


LINES = LINE_NAMES


def formed(today: list, i: int, d: int) -> bool:
    """CE: by candle i today has made a swing low and then a swing high, and every low since that high has held above that swing low (PE: the mirror).
    A swing is a turn with two candles on each side."""
    near, far = ("l", "h") if d > 0 else ("h", "l")
    seen = today[:i + 1]
    turns = ds.swings(seen, far)
    if not turns:
        return False
    top = turns[-1][0]
    before_it = [p for j, p in ds.swings(seen, near) if j < top]
    return bool(before_it) and all(d * (c[near] - before_it[-1]) > 0 for c in seen[top:])


def _levels(today: list, lv: dict, pa_entry: bool) -> list:
    """r_levels, in _orb's shape, with the line that was held ("level") and the next two lines beyond the entry ("r1", "r2"; None past the last one)."""
    found = {}
    for name in LINES:
        line = lv[name]
        for d in (1, -1):
            near, far = ("l", "h") if d > 0 else ("h", "l")
            for i in range(1, len(today)):
                c, b = today[i], today[i - 1]
                reached = lambda x: d * (x[near] - line) <= 0
                turned = lambda x: d * (x["c"] - line) > 0 and d * (x["c"] - x["o"]) > 0
                if name in (("S1", "S2") if d > 0 else ("R1", "R2")):          # a reversal off support (PE: resistance)
                    held = turned(c) and (reached(c) or reached(b)) and not (turned(b) and reached(b))
                else:                                                          # price was wholly beyond the line and came back to it
                    held = turned(c) and reached(c) and not reached(b)
                if not held or not formed(today, i, d):
                    continue
                if pa_entry and not confirms(c, b, d):
                    continue
                for j in range(i + 1, min(i + 1 + BREAK_WAIT, len(today))):
                    k = today[j]
                    if d * (k[far] - c[far]) > 0:
                        price = k["o"] if d * (k["o"] - c[far]) > 0 else c[far]
                        cpr = ("TC", "BC") if name in ("TC", "BC") else ()           # the CPR's other line is not a target of its own
                        ahead = sorted((lv[x] for x in LINES if x not in cpr and d * (lv[x] - price) > 0), key=lambda x: d * x)
                        r1, r2 = (ahead + [None, None])[:2]
                        found[(i, d)] = {"i": i, "d": d, "n": j, "price": price, "cross": i, "level": line, "r1": r1, "r2": r2}
                        break
                    if d * (k["c"] - line) <= 0:
                        break
    return [found[x] for x in sorted(found)]


def _reversal(today: list, lv: dict, pa_entry: bool) -> list:
    """r_cprorb's second entry, in _orb's shape: after the first 15 minutes, a candle comes to S1 / S2 from above and closes back above it, green (PE: R1 / R2,
    red); entry when its far end is crossed. The stop is beyond that candle ("cross")."""
    start = sum(1 for c in today if ds._minute(c) < ORB_END)
    found = {}
    for d in (1, -1):
        near, far = ("l", "h") if d > 0 else ("h", "l")
        for line in (lv["S1"], lv["S2"]) if d > 0 else (lv["R1"], lv["R2"]):
            for i in range(max(start, 1), len(today)):
                c, b = today[i], today[i - 1]
                if not (d * (b["c"] - line) > 0 >= d * (c[near] - line) and d * (c["c"] - line) > 0 and d * (c["c"] - c["o"]) > 0):
                    continue
                if pa_entry and not confirms(c, b, d):
                    continue
                for j in range(i + 1, min(i + 1 + BREAK_WAIT, len(today))):
                    k = today[j]
                    if d * (k[far] - c[far]) > 0:
                        found[(i, d)] = {"i": i, "d": d, "n": j, "price": k["o"] if d * (k["o"] - c[far]) > 0 else c[far], "cross": i}
                        break
                    if d * (k["c"] - line) <= 0:
                        break
    return [found[x] for x in sorted(found)]


def _smc_drawing(sweep: dict, d: int, bars: list, entry: int) -> list:
    """What the charts draw for one setup that gave an entry: the sweep (a dot), the broken structure level, the fair value gap and the OTE zone."""
    size = d * (sweep["peak"] - sweep["x"])
    box = lambda label, a, b, start, end, dashed: {"kind": "fvg", "label": label, "dir": d, "from": bars[start]["t"], "to": bars[end]["t"], "top": max(a, b), "bottom": min(a, b), "dashed": dashed}
    near, far, formed = sweep["fvg"]
    return [{"kind": "sweep", "dir": d, "t": bars[sweep["i"]]["t"]},
            box("BOS", sweep["level"], sweep["level"], sweep["i"], sweep["bos"], False),
            box("FVG", near, far, formed, entry, True),
            box("OTE", sweep["peak"] - d * OTE_FROM * size, sweep["peak"] - d * OTE_TO * size, sweep["bos"], entry, False)]


def _smc(today, before, drawings: dict = None) -> list:
    """[(index, direction, sweep extreme)]. `drawings` (a dict to fill): {(index, direction): what the chart draws for that signal}."""
    bars = before[-75:] + today
    first = len(bars) - len(today)
    prev_day = before[-75:]
    out = []
    for d in (1, -1):
        low, high = ("l", "h") if d > 0 else ("h", "l")
        swept_side, broken_side = ds.swings(bars, low), ds.swings(bars, high)
        yesterday = (min if d > 0 else max)(c[low] for c in prev_day) if prev_day else None
        sweep = None                                             # {x: the sweep's extreme, i, level: the swing to break, bos, gap, peak}
        for i in range(first, len(bars)):
            c = bars[i]
            if sweep and d * (c[low] - sweep["x"]) < 0:
                sweep = None                                     # taken out again: that sweep is spent
            if sweep and sweep["bos"] is not None:
                if sweep["gap"] is not None:
                    size = d * (sweep["peak"] - sweep["x"])
                    depth = d * (sweep["peak"] - c[low])
                    if (i > sweep["bos"] and d * (c[low] - sweep["gap"]) <= 0 and depth >= OTE_FROM * size
                            and d * (c["c"] - (sweep["peak"] - d * OTE_TO * size)) >= 0 and d * (c["c"] - c["o"]) > 0):
                        out.append((i - first, d, sweep["x"]))
                        if drawings is not None:
                            drawings[(i - first, d)] = _smc_drawing(sweep, d, bars, i)
                        sweep = None
                        continue
                if d * (c[high] - sweep["peak"]) > 0:
                    sweep["peak"] = c[high]
                if sweep["gap"] is None and i >= 2 and i - 2 >= sweep["i"] and d * (c[low] - bars[i - 2][high]) > 0:
                    sweep["gap"] = c[low]                        # the near edge of the fair value gap
                    sweep["fvg"] = (c[low], bars[i - 2][high], i - 2)
                continue
            if sweep:
                if d * (c["c"] - sweep["level"]) > 0:            # break of structure
                    gaps = [(bars[j][low], bars[j - 2][high], j - 2) for j in range(sweep["i"] + 2, i + 1) if d * (bars[j][low] - bars[j - 2][high]) > 0]
                    sweep.update(bos=i, peak=c[high], gap=gaps[-1][0] if gaps else None, fvg=gaps[-1] if gaps else None)
                    continue
            known = [p for j, p in swept_side if j + 2 < i]
            marks = known[-1:] + ([yesterday] if yesterday is not None else [])
            taken = [m for m in marks if d * (c[low] - m) < 0 < d * (c["c"] - m)]
            tops = [p for j, p in broken_side if j + 2 < i]
            if taken and tops and d * (tops[-1] - c["c"]) > 0:
                sweep = {"x": c[low], "i": i, "level": tops[-1], "bos": None, "gap": None, "peak": None}
    return sorted(out)


def signals(key: str, today: list, before: list, weighted: bool, pa_entry: bool = True, retest: bool = True, max_away: float = 0.0, skip_shapes: bool = True, vol: float = 1.5, colour: bool = True, body: bool = True, reverse: bool = True, buffer_pct: float = 0.2, inside: bool = True) -> tuple:
    """([{t, i, d, stop (None: VWAP), t1, target}], VWAP per candle), oldest first."""
    if not today or not before:
        return [], []
    day = lambda c: dt.datetime.fromtimestamp(c["t"], ds._IST).date()
    prev = [c for c in before if day(c) == day(before[-1])]
    lv = pivot_levels(prev)
    vwap = [x[0] for x in ds.lines(today, weighted, 1.0)]
    opening = key in ("r_orb", "r_cprorb")                                 # built on the first 15 minutes
    own_entry = opening or key == "r_levels"                               # these say themselves which candle is crossed, and at what price
    if opening and len(today) > 1 and today[1]["t"] - today[0]["t"] > 900:          # candles longer than 15 minutes have no first 15 minutes
        return [], vwap
    drawings: dict = {}
    pulled: dict = {}                                                    # r_orbx: entries on a retracement candle, which is against the trade by design
    closed: set = set()                                                  # r_orbx: the back-inside entries
    wide = {}                                                            # r_orbx: {(i, d): (stop distance, entry candle, price; None: the next open)}
    if key == "r_orbx":
        breaks = _five_orb(today, before, buffer_pct)
        if retest:                                                       # in on the retracement candle's far end, not on the breakout close
            pulled = {(j, d): (risk, n, price) for j, d, risk, n, price in _orb_pullback(today, before, vwap)}
            wide = dict(pulled)
        else:
            wide = {(i, d): (risk, None, None) for i, d, risk in breaks}
        for i, d, risk in _five_orb(today, before, buffer_pct, vwap) if inside else []:
            if (i, d, risk) not in breaks and (i, d) not in wide:        # back inside the range: in at that candle's close
                wide[(i, d)] = (risk, None, today[i]["c"])
                closed.add((i, d))
    made = _orb(today, before, vwap, vol, colour) if key == "r_orb" else _cpr_orb(today, lv, vwap, pa_entry) if key == "r_cprorb" else _levels(today, lv, pa_entry) if key == "r_levels" else []
    if key == "r_cprorb" and reverse:                                    # a breakout on the same candle wins
        made = _reversal(today, lv, pa_entry) + made
    orb = {(x["i"], x["d"]): x for x in made}
    found = [(i, d, None) for i, d in sorted(wide)] if key == "r_orbx" else [(i, d, None) for i, d in sorted(orb)] if own_entry else _smc(today, before, drawings) if key == "r_smc" else [(i, d, None) for i, d in _breakouts(key, today, prev, lv, vwap, pa_entry)]
    if key == "r_cpr" and retest and not _gap(today, prev, lv):          # a gap day's entry is a retest already
        waited = {(_retest(today, i, d, lv, vwap, pa_entry), d) for i, d, _ in found}
        found = [(j, d, None) for j, d in sorted(x for x in waited if x[0] is not None)]
    crossed = {(i, d): i for i, d, _ in found}                           # r_pivot: the candle that crossed VWAP, for each signal
    if key == "r_pivot" and retest:
        crossed = {(j, d): i for i, d, _ in found if (j := _line_retest(today, i, d, vwap, pa_entry, body)) is not None}
        found = [(j, d, None) for j, d in sorted(crossed)]
    if key == "r_cpr" and max_away > 0:                                  # no chasing: the close must still be near both lines
        found = [(i, d, stop) for i, d, stop in found
                 if max(d * (today[i]["c"] - lv["TC" if d > 0 else "BC"]), d * (today[i]["c"] - vwap[i])) <= max_away]
    if key == "r_cpr" and skip_shapes:                                   # no entry off a doji, hammer or inverted hammer
        found = [(i, d, stop) for i, d, stop in found if not undecided(today[i])]
    if key == "r_pivot" and body:                                        # the signal candle: green above VWAP (CE), red below it (PE)
        found = [(i, d, stop) for i, d, stop in found if solid(today[i], vwap[i], d)]
    out = []
    for i, d, stop in found:
        if pa_entry and i and not own_entry and (i, d) not in pulled and not confirms(today[i], today[i - 1], d):
            continue
        r1, r2 = (lv["R1"], lv["R2"]) if d > 0 else (lv["S1"], lv["S2"])
        out.append({"t": today[i]["t"], "i": i, "d": d, "stop": stop, "r1": r1, "r2": r2, "full": key == "r_cpr", "at_close": key == "r_cpr", "opened_past": d * (today[0]["o"] - r1) >= 0})
        if (i, d) in wide:                                               # in at the next open; the stop on a touch; own_day sets 1R / 2R from it
            risk, n, price = wide[(i, d)]
            if (i, d) in closed:
                out[-1]["at_close"] = True
            elif n is not None:
                out[-1].update(n=n, price=price)
            else:
                price = today[i + 1]["o"] if i + 1 < len(today) else today[i]["c"]
            out[-1].update(stop=price - d * risk, r1=price + d * risk, r2=price + 2 * d * risk, opened_past=False)
        if (i, d) in drawings:
            out[-1]["zones"] = drawings[(i, d)]
        if (i, d) in orb:
            out[-1].update(n=orb[(i, d)]["n"], price=orb[(i, d)]["price"], cross=orb[(i, d)]["cross"])
        if key == "r_pivot" or opening:                                  # the stop: a close beyond the far end of the crossover candle
            out[-1]["close_level"] = today[orb[(i, d)]["cross"] if opening else crossed[(i, d)]]["l" if d > 0 else "h"]
        if key == "r_levels":                                            # the stop: a close back across the line; the targets: the lines ahead
            x = orb[(i, d)]
            out[-1].update(n=x["n"], price=x["price"], close_level=x["level"], r1=x["r1"], r2=x["r2"], opened_past=False)
    return out, vwap


def breakout_entry(sig: dict, today: list, vwap: list):
    """The same signal entered only once a later candle crosses the signal candle's high (PE: its low), at that level, or at the open when a candle
    opens past it. None: not crossed within BREAK_WAIT candles, or a candle opened and closed back across VWAP first."""
    d, i = sig["d"], sig["i"]
    level = today[i]["h" if d > 0 else "l"]
    for j in range(i + 1, min(i + 1 + BREAK_WAIT, len(today))):
        c = today[j]
        if d * ((c["h"] if d > 0 else c["l"]) - level) > 0:
            return {**sig, "at_close": False, "n": j, "price": c["o"] if d * (c["o"] - level) > 0 else level}
        if beyond(c, vwap[j], -d):
            return None
    return None


def targets(sig: dict, entry: float, half: bool) -> tuple:
    """(target 1 or None, final target or None)."""
    d, r1, r2 = sig["d"], sig["r1"], sig["r2"]
    ahead = lambda x: x if x is not None and d * (x - entry) > 0 else None
    if sig["opened_past"] or ahead(r1) is None:
        return None, ahead(r2)
    return (r1, ahead(r2)) if half else (None, r1)


def walk(sig: dict, today: list, vwap: list, stop, t1, target, trail: bool, pa_exit: bool, exit_min: int = ds.EXIT_MIN, lock=None) -> dict:
    """The trade from the signal candle's close (at_close) or the next candle's open. stop None: out when a candle closes beyond the signal's close_level, or back across VWAP without one."""
    d, n, at_close = sig["d"], sig.get("n", sig["i"] + 1), bool(sig.get("at_close"))
    entry = today[sig["i"]]["c"] if at_close else sig.get("price", today[n]["o"])
    entry_t = today[sig["i"]]["t"] + (today[1]["t"] - today[0]["t"] if len(today) > 1 else 300) if at_close else today[n]["t"]
    cur, banked, share, half_t, out = stop, 0.0, 1.0, None, None
    armed = False                                                # lock: the fixed points were reached
    for j in range(n, len(today)):
        c = today[j]
        if ds._minute(c) >= exit_min:
            late = ds._minute(c) > exit_min and j > n
            out = (today[j - 1]["c"], today[j - 1], "15:15") if late else (c["o"], c, "15:15")
            break
        best, worst = (c["h"], c["l"]) if d > 0 else (c["l"], c["h"])
        if cur is not None and d * (worst - cur) <= 0:           # a price stop, on a touch, before any target of the same candle
            out = (c["o"] if d * (c["o"] - cur) <= 0 and not (j == n and "price" in sig) else cur, c, "SL" if cur == stop else "Locked points" if cur == lock else "Trail stop")
            break
        if t1 is not None and half_t is None and d * (best - t1) >= 0:
            banked, share, half_t = 0.5 * d * (t1 - entry), 0.5, c["t"]
            if target is None:                                   # no second target: the rest runs with the stop at the entry
                cur = entry if cur is None or d * (entry - cur) > 0 else cur
        if target is not None and d * (best - target) >= 0:
            out = (c["o"] if d * (c["o"] - target) >= 0 else target, c, "Target")
            break
        armed = armed or (lock is not None and d * (best - lock) >= 0)
        if armed and half_t is None:                             # before Target 1 only a reversal candle ends it, not a small bounce
            if d * (c["c"] - c["o"]) < 0 and d * (c["c"] - today[j - 1]["l" if d > 0 else "h"]) < 0:
                out = (c["c"], c, "Reversal after lock")
                break
        elif armed and (cur is None or d * (lock - cur) > 0):
            cur = lock                                           # Target 1 is in: the rest keeps the fixed points, on a touch
        if stop is None and (beyond(c, vwap[j], -d) if sig.get("full") else d * (c["c"] - sig.get("close_level", vwap[j])) < 0):
            out = (c["c"], c, "SL (close)")
            break
        if pa_exit and (at_close or j > n) and engulfs(c, today[j - 1], -d):
            out = (c["c"], c, "Candle exit")
            break
        if half_t == c["t"] and (cur is None or d * (entry - cur) > 0):
            cur = entry                                          # after Target 1 the rest does not give the profit back
        if trail and j - n >= 2:                                 # a new higher low (lower high) confirmed by this candle
            side = "l" if d > 0 else "h"
            mid = today[j - 1][side]
            if d * (mid - today[j - 2][side]) < 0 and d * (mid - c[side]) < 0 and (cur is None or d * (mid - cur) > 0):
                cur = mid
    if out is None:
        out = (today[-1]["c"], today[-1], "end of data")
    price, at, why = out
    return {"entry_t": entry_t, "entry": entry, "exit_t": max(at["t"], entry_t), "exit": price, "why": why, "stop": cur if cur is not None else sig.get("close_level", vwap[sig["i"]]),
            "t1_t": half_t, "points": banked + share * d * (price - entry)}
