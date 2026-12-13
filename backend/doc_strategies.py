"""The twelve 5-minute strategies of the owner's "Intraday options strategy sheet" (strategy keys doc_*). CE rules below; a PE is the mirror image.

Every stop is structural and is hit only when a candle CLOSES beyond it. Entry is the next candle's open after the confirming candle. One position at a time per
strategy, at most `max_trades` a day. A target is hit on touch; where there are two, half is booked at the first.

1 / 2   gap_ce / gap_pe      opens beyond yesterday's low (high); closes back inside; retests it and holds; crosses yesterday's close on strong volume; the next
                             candle also closes beyond the close. T1 yesterday's open (if past the close), T2 yesterday's high (low). Stop: the retest's low.
3 / 4   fibpb_ce / fibpb_pe  the day's swing (>= leg points); pullback to the 0.618 retracement, a long-wick rejection, a close back above 0.618. A close beyond
                             0.786 cancels. T1 the swing high, T2 the 1.618 extension. Stop: the pullback's low.
5 / 6   failfib_pe / failfib_ce  the same swing (5: up, 6: down); 0.618 touched, no close back beyond it, then a close beyond 0.786: trade the other way. T1 the
                             swing start, T2 1.618 from the swing end. Stop: the failed bounce's high (low).
7 / 8   e9v_ce / e9v_pe      9 EMA crosses the session VWAP; a pullback touches the EMA but not the VWAP; a close above that candle's high. Exit: a rejection
                             (long-wick) candle, then a close below its low.
9 / 10  band_ce / band_pe    close above the upper VWAP band; a pullback that does not touch VWAP; a close above the pullback candle's high. Exit: 70% of a
                             candle's body back inside the band (after price has closed outside it), or a close below VWAP.
11 / 12 brej_pe / brej_ce    a close back inside the upper (lower) band; skipped when the other band is nearer than the stop. Target: the other band (optionally
                             half at VWAP). Stop: the crossing candle's high (low).
Band = session VWAP +/- sd standard deviations of the typical price (volume weighted for a stock, equal weights for an index).
"""
import datetime as dt

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
EXIT_MIN = 15 * 60 + 15
TOUCH = 5.0            # points: a retest "reaches" yesterday's low / high when this close
VOLUME_X = 1.5         # "strong volume": this many times the average of the 20 candles before
BAND_FROM = 6          # candles of a session before the bands mean anything

NAMES = {
    "doc_gap_ce": "1. PDHLC gap-down reversal (CE)", "doc_gap_pe": "2. PDHLC gap-up reversal (PE)",
    "doc_fibpb_ce": "3. Trend Fib pullback (CE)", "doc_fibpb_pe": "4. Trend Fib pullback (PE)",
    "doc_failfib_pe": "5. Failed Fib bounce (PE)", "doc_failfib_ce": "6. Failed Fib bounce (CE)",
    "doc_e9v_ce": "7. EMA 9 + VWAP retest (CE)", "doc_e9v_pe": "8. EMA 9 + VWAP retest (PE)",
    "doc_band_ce": "9. VWAP band breakout (CE)", "doc_band_pe": "10. VWAP band breakdown (PE)",
    "doc_brej_pe": "11. VWAP upper band rejection (PE)", "doc_brej_ce": "12. VWAP lower band rejection (CE)",
}
DIRS = {k: 1 if k in ("doc_gap_ce", "doc_fibpb_ce", "doc_failfib_ce", "doc_e9v_ce", "doc_band_ce", "doc_brej_ce") else -1 for k in NAMES}
EXIT_ON = {"doc_e9v_ce": "a rejection candle followed by a close past it", "doc_e9v_pe": "a rejection candle followed by a close past it",
           "doc_band_ce": "a close back inside the band or past VWAP", "doc_band_pe": "a close back inside the band or past VWAP",
           "doc_brej_pe": "a touch of the lower VWAP band", "doc_brej_ce": "a touch of the upper VWAP band"}
CLOSE_EXITS = ("SL (close)", "Trail stop (close)", "Candle exit", "Band exit", "VWAP close")      # decided by a candle's close


def _minute(c) -> int:
    t = dt.datetime.fromtimestamp(c["t"], _IST)
    return t.hour * 60 + t.minute


def lines(today: list, weighted: bool, sd: float) -> list:
    """[(vwap, upper, lower)] per candle of one session."""
    out, w_sum, p_sum, q_sum = [], 0.0, 0.0, 0.0
    for c in today:
        w = (c.get("v") or 1) if weighted else 1
        tp = (c["h"] + c["l"] + c["c"]) / 3
        w_sum, p_sum, q_sum = w_sum + w, p_sum + tp * w, q_sum + tp * tp * w
        vw = p_sum / w_sum
        dev = max(q_sum / w_sum - vw * vw, 0.0) ** 0.5
        out.append((vw, vw + sd * dev, vw - sd * dev))
    return out


def ema9(before: list, today: list) -> list:
    """The 9 EMA of closes at today's candles, warmed up on the earlier sessions."""
    value, out = None, []
    for i, c in enumerate(before[-100:] + today):
        value = c["c"] if value is None else value + (c["c"] - value) * 0.2
        if i >= len(before[-100:]):
            out.append(value)
    return out


def strong(bars: list, i: int) -> bool:
    """Candle i's volume is strong against the 20 before it. An index without volume (no "fv") passes."""
    vol = lambda c: c.get("fv") or c.get("v") or 0
    past = [vol(c) for c in bars[max(0, i - 20):i] if vol(c)]
    return not past or not vol(bars[i]) or vol(bars[i]) >= VOLUME_X * sum(past) / len(past)


def pin(c) -> bool:
    """A rejection candle: a small body with a wick of half the range or more (hammer, inverted hammer, shooting star, hanging man)."""
    rng = c["h"] - c["l"]
    if rng <= 0 or abs(c["c"] - c["o"]) > 0.35 * rng:
        return False
    return max(c["h"] - max(c["o"], c["c"]), min(c["o"], c["c"]) - c["l"]) >= 0.5 * rng


# ───────────── signals: {t (confirming candle), i, stop, t1, target, leg?} ─────────────
def _gap(today, prev, before, d, k, log):
    """Strategies 1 (d = +1) and 2."""
    if not prev or not today:
        return []
    pdh, pdl, pdo, pdc = max(c["h"] for c in prev), min(c["l"] for c in prev), prev[0]["o"], prev[-1]["c"]
    near, far = (pdl, pdh) if d > 0 else (pdh, pdl)                    # the side gapped past / the far target
    edge, side, far_name = ("low", "above", "high") if d > 0 else ("high", "below", "low")
    if d * (today[0]["o"] - near) >= 0:
        log(today[0], "x", f"No gap past yesterday's {edge} ({near:.1f}): nothing to do today")
        return []
    low, high = ("l", "h") if d > 0 else ("h", "l")
    bars = before + today
    state, stop, out = 0, None, []
    for i, c in enumerate(today):
        if state > 0 and d * (c["c"] - near) < 0:                      # closed back outside: start again
            log(c, "x", f"Closed back outside yesterday's {edge}: start again")
            state, stop = 0, None
        if state == 0:
            if d * (c["c"] - near) > 0:
                log(c, "1", f"Closed back {side} yesterday's {edge} ({near:.1f})")
                state = 1
            continue
        if d * (c[low] - (near + d * TOUCH * k)) <= 0:                 # the retest, which holds (checked above)
            if state == 1:
                log(c, "2", f"Retest of yesterday's {edge} held")
            state = max(state, 2)
            stop = c[low] if stop is None or d * (c[low] - stop) < 0 else stop
        if state == 3:
            if d * (c["c"] - pdc) > 0:
                t1 = pdo if d * (pdo - pdc) > 0 else None
                log(c, "4", f"This candle also closed {side} yesterday's close: signal")
                return [{"t": c["t"], "i": i, "stop": stop, "t1": t1, "target": far}]
            log(c, "x", "The next candle did not hold past yesterday's close")
            state = 2
        if state == 2 and i and d * (today[i - 1]["c"] - pdc) <= 0 < d * (c["c"] - pdc):
            if strong(bars, len(before) + i):
                log(c, "3", f"Closed {side} yesterday's close ({pdc:.1f}) on strong volume")
                state = 3
            else:
                log(c, "x", f"Closed {side} yesterday's close ({pdc:.1f}) but the volume was weak")
    return out


def _swing(today, d, leg):
    """Per candle, the day's swing so far in direction d: (start, end) or None while smaller than `leg`, and whether the candle redrew it."""
    ahead, back = ("h", "l") if d > 0 else ("l", "h")
    start = end = since = None
    for c in today:
        fresh = False
        if start is None or d * (c[back] - start) < 0:
            start, end, since, fresh = c[back], c[back], c["t"], True
        elif d * (c[ahead] - end) > 0:
            end, fresh = c[ahead], True
        yield (start, end, since, fresh) if d * (end - start) >= leg else (None, None, None, True)


def _fib(today, d, k, leg, failed, log):
    """Strategies 3 / 4 (failed False) and 5 / 6 (failed True). d is the swing's direction; a failed bounce trades against it."""
    back = "l" if d > 0 else "h"
    out, touched, rejected, done, turn = [], None, False, None, None
    for i, (c, (start, end, since, fresh)) in enumerate(zip(today, _swing(today, d, leg * k))):
        if fresh:
            touched, rejected, turn = None, False, None
            continue
        size = end - start
        l618, l786 = end - 0.618 * size, end - 0.786 * size
        if (start, end) == done:
            continue
        if touched is None:
            if d * (c[back] - l618) <= 0:
                touched = i
                log(c, "1", f"Price retraced to 0.618 ({l618:.1f}) of the swing {start:.1f} to {end:.1f}")
            else:
                continue
        since_touch = today[touched:i + 1]
        if failed:
            if i > touched and d * (c["c"] - l618) > 0:                # closed back beyond 0.618: the bounce did not fail
                log(c, "x", f"Closed back past 0.618 ({l618:.1f}): the bounce did not fail")
                touched = None
            elif d * (c["c"] - l786) < 0:
                log(c, "2", f"Closed past 0.786 ({l786:.1f}): signal")
                after = since_touch[1:] or since_touch
                stop = max(x["h"] for x in after) if d > 0 else min(x["l"] for x in after)
                out.append({"t": c["t"], "i": i, "stop": stop, "t1": start, "target": end - 1.618 * size,
                            "leg": {"start": start, "end": end, "from": since}})
                done, touched = (start, end), None
            continue
        if d * (c["c"] - l786) < 0 or d * (c["c"] - start) < 0:       # invalid: this swing is spent
            log(c, "x", f"Closed past 0.786 ({l786:.1f}): this swing is spent")
            done, touched = (start, end), None
            continue
        rng = c["h"] - c["l"]
        wick = min(c["o"], c["c"]) - c["l"] if d > 0 else c["h"] - max(c["o"], c["c"])
        if not rejected and d * (c[back] - l618) <= 0 and rng > 0 and wick >= 0.5 * rng:
            log(c, "2", "Long-wick rejection candle at 0.618")
            rejected = True
        if rejected and d * (c["c"] - l618) > 0:
            log(c, "3", f"Closed back past 0.618 ({l618:.1f}): signal")
            stop = min(x["l"] for x in since_touch) if d > 0 else max(x["h"] for x in since_touch)
            out.append({"t": c["t"], "i": i, "stop": stop, "t1": end, "target": start + d * 1.618 * abs(size),
                        "leg": {"start": start, "end": end, "from": since}})
            done, touched, rejected = (start, end), None, False
    return out


def _e9v(today, before, d, band, log):
    """Strategies 7 (d = +1) and 8."""
    low, high = ("l", "h") if d > 0 else ("h", "l")
    ema = ema9(before, today)
    over, past = ("above", "above") if d > 0 else ("below", "below")
    pulled = "high" if d > 0 else "low"
    out, armed, retest, stop = [], False, None, None
    for i, c in enumerate(today):
        vw = band[i][0]
        if i and d * (ema[i - 1] - band[i - 1][0]) <= 0 < d * (ema[i] - vw):
            armed, retest, stop = True, None, None
            log(c, "1", f"9 EMA crossed {over} VWAP")
            continue
        if not armed:
            continue
        if d * (ema[i] - vw) <= 0 or d * (c[low] - vw) <= 0:           # the pullback reached VWAP: wait for a fresh cross
            log(c, "x", "The pullback reached VWAP: wait for a new cross")
            armed, retest = False, None
            continue
        if retest is not None and d * (c["c"] - retest[high]) > 0:
            log(c, "3", f"Closed {past} the pullback candle's {pulled} ({retest[high]:.1f}): signal")
            out.append({"t": c["t"], "i": i, "stop": stop, "t1": None, "target": None})
            armed, retest = False, None
            continue
        if d * (c[low] - ema[i]) <= 0:
            log(c, "2", f"Pullback touched the 9 EMA; now needs a close {past} {c[high]:.1f}")
            retest = c
            stop = c[low] if stop is None or d * (c[low] - stop) < 0 else stop
    return out


def _band(today, d, band, log):
    """Strategies 9 (d = +1) and 10."""
    low, high = ("l", "h") if d > 0 else ("h", "l")
    edge = 1 if d > 0 else 2
    side, pulled = ("upper", "high") if d > 0 else ("lower", "low")
    out, armed, pull = [], False, None
    for i, c in enumerate(today):
        if i < BAND_FROM:
            continue
        vw = band[i][0]
        if not armed:
            if d * (today[i - 1]["c"] - band[i - 1][edge]) <= 0 < d * (c["c"] - band[i][edge]):
                armed, pull = True, None
                log(c, "1", f"Closed outside the {side} VWAP band")
            continue
        if d * (c[low] - vw) <= 0:
            log(c, "x", "The pullback reached VWAP: wait for a new breakout")
            armed, pull = False, None
            continue
        if pull is not None and d * (c["c"] - pull[high]) > 0:
            log(c, "3", f"Closed past the pullback candle's {pulled} ({pull[high]:.1f}): signal")
            out.append({"t": c["t"], "i": i, "stop": pull[low], "t1": None, "target": None})
            armed, pull = False, None
            continue
        if d * (c["c"] - c["o"]) < 0 or d * (c[low] - today[i - 1][low]) < 0:
            log(c, "2", f"Pullback candle; now needs a close past {c[high]:.1f}")
            pull = c
    return out


def _brej(today, d, band, half, log):
    """Strategies 11 (d = -1: back below the upper band) and 12."""
    edge, other = (2, 1) if d > 0 else (1, 2)
    stop_side = "l" if d > 0 else "h"
    out = []
    for i, c in enumerate(today):
        if i < BAND_FROM or not (d * (today[i - 1]["c"] - band[i - 1][edge]) < 0 < d * (c["c"] - band[i][edge])):
            continue
        stop = c[stop_side]
        side = "lower" if d > 0 else "upper"
        if d * (band[i][other] - c["c"]) < d * (c["c"] - stop):        # the other band is nearer than the stop
            log(c, "x", f"Closed back inside the {side} band, but the other band is nearer than the stop: skipped")
            continue
        t1 = band[i][0] if half and d * (band[i][0] - c["c"]) > 0 else None
        log(c, "1", f"Closed back inside the {side} VWAP band: signal")
        out.append({"t": c["t"], "i": i, "stop": stop, "t1": t1, "target": None, "band_target": other})
    return out


def signals(key: str, today: list, before: list, k: float, leg: float, sd: float, weighted: bool, half: bool = False, log=lambda *a: None):
    """(signals oldest first, the session's VWAP and bands). `before`: earlier sessions' candles, the last one being yesterday's."""
    d = DIRS[key]
    band = lines(today, weighted, sd)
    day = lambda c: dt.datetime.fromtimestamp(c["t"], _IST).date()
    prev = [c for c in before if day(c) == day(before[-1])] if before else []
    kind = key[4:-3]
    if kind == "gap":
        found = _gap(today, prev, before, d, k, log)
    elif kind == "fibpb":
        found = _fib(today, d, k, leg, False, log)
    elif kind == "failfib":
        found = _fib(today, -d, k, leg, True, log)
    elif kind == "e9v":
        found = _e9v(today, before, d, band, log)
    elif kind == "band":
        found = _band(today, d, band, log)
    else:
        found = _brej(today, d, band, half, log)
    return found, band


def walk(key: str, sig: dict, today: list, band: list, trail: bool) -> dict:
    """The trade of one signal from the next candle's open: {entry_t, entry, exit_t, exit, why, stop (at the end), t1_t, points}."""
    d, n = DIRS[key], sig["i"] + 1
    kind = key[4:-3]
    entry, stop, t1, target = today[n]["o"], sig["stop"], sig["t1"], sig["target"]
    if t1 is not None and d * (t1 - entry) <= 0:
        t1 = None
    cur, banked, share, half_t = stop, 0.0, 1.0, None
    edge = 1 if d > 0 else 2
    outside = kind == "band" and d * (today[sig["i"]]["c"] - band[sig["i"]][edge]) > 0
    rej, out = None, None
    for j in range(n, len(today)):
        c = today[j]
        if _minute(c) >= EXIT_MIN:
            late = _minute(c) > EXIT_MIN and j > n
            out = (today[j - 1]["c"], today[j - 1], "15:15") if late else (c["o"], c, "15:15")
            break
        best = c["h"] if d > 0 else c["l"]
        goal = band[j - 1][sig["band_target"]] if "band_target" in sig else target
        if t1 is not None and half_t is None and d * (best - t1) >= 0:
            banked, share, half_t = 0.5 * d * (t1 - entry), 0.5, c["t"]
        if goal is not None and d * (best - goal) >= 0 and d * (goal - entry) > 0:
            out = (c["o"] if d * (c["o"] - goal) >= 0 else goal, c, "Target")
            break
        if d * (c["c"] - cur) < 0:
            out = (c["c"], c, "SL (close)" if cur == stop else "Trail stop (close)")
            break
        if kind == "e9v":
            if rej is not None and d * (c["c"] - rej["l" if d > 0 else "h"]) < 0:
                out = (c["c"], c, "Candle exit")
                break
            rej = c if pin(c) else None
        elif kind == "band":
            if d * (c["c"] - band[j][0]) < 0:
                out = (c["c"], c, "VWAP close")
                break
            body, line = abs(c["c"] - c["o"]), band[j][edge]
            beyond = max(0.0, min(body, d * (line - (min(c["o"], c["c"]) if d > 0 else max(c["o"], c["c"])))))
            if outside and d * (c["c"] - line) < 0 and (body == 0 or beyond >= 0.7 * body):
                out = (c["c"], c, "Band exit")
                break
            outside = outside or d * (c["c"] - line) > 0
        if trail and j - n >= 2:                                        # a new higher low (lower high) confirmed by this candle
            side = "l" if d > 0 else "h"
            mid = today[j - 1][side]
            if d * (mid - today[j - 2][side]) < 0 and d * (mid - c[side]) < 0 and d * (mid - cur) > 0:
                cur = mid
    if out is None:
        out = (today[-1]["c"], today[-1], "end of data")
    price, at, why = out
    return {"entry_t": today[n]["t"], "entry": entry, "exit_t": at["t"], "exit": price, "why": why, "stop": cur, "t1": t1, "t1_t": half_t,
            "points": banked + share * d * (price - entry)}


# ───────────── what the backtest chart shows: the strategy's own lines and each rule step ─────────────
def explain(key: str, today: list, before: list, k: float, leg: float, sd: float, weighted: bool) -> dict:
    """{lines: [{title, color, dashed, steps, points: [{t, v}]}], steps: [{t, n ("1".."4" or "x"), text}]} of one session.
    The steps are reported by the same code that finds the signals, so the chart cannot disagree with the trades."""
    steps = []
    _, band = signals(key, today, before, k, leg, sd, weighted, log=lambda c, n, text: steps.append({"t": c["t"], "n": n, "text": text}))
    d, kind = DIRS[key], key[4:-3]
    line = lambda title, color, values, dashed=False, stepped=False: {"title": title, "color": color, "dashed": dashed, "steps": stepped,
                                                                     "points": [{"t": c["t"], "v": round(v, 2)} for c, v in zip(today, values) if v is not None]}
    out = []
    if kind == "e9v":
        out = [line("EMA 9", "#38bdf8", ema9(before, today))]
    elif kind in ("band", "brej"):
        out = [line(name, "#2dd4bf", [None if i < BAND_FROM else b[j] for i, b in enumerate(band)], dashed=True) for j, name in ((1, "Upper band"), (2, "Lower band"))]
    elif kind == "gap" and before and today:
        day = lambda c: dt.datetime.fromtimestamp(c["t"], _IST).date()
        prev = [c for c in before if day(c) == day(before[-1])]
        out = [line(name, color, [v] * len(today), dashed=True) for name, color, v in (("Prev close", "#e879f9", prev[-1]["c"]), ("Prev open", "#94a3b8", prev[0]["o"]))]
    elif kind in ("fibpb", "failfib"):
        w = d if kind == "fibpb" else -d                             # the swing's direction
        swing = list(_swing(today, w, leg * k))
        out = [line(name, color, [None if s[0] is None else s[1] - r * (s[1] - s[0]) for s in swing], stepped=True)
               for name, color, r in (("Fib 0.618", "#38bdf8", 0.618), ("Fib 0.786", "#f472b6", 0.786))]
    return {"lines": out, "steps": steps}


def zones(sig: dict, until: int) -> list:
    """Strategies 3-6, one taken trade: the 0.618-0.786 retracement band and the swing's two ends, from where the swing began to the exit."""
    leg = sig["leg"]
    start, end = leg["start"], leg["end"]
    d = 1 if end > start else -1
    box = lambda a, b, label, dashed: {"kind": "fib", "dir": d, "from": leg["from"], "to": until, "top": round(max(a, b), 2), "bottom": round(min(a, b), 2), "label": label, "dashed": dashed}
    return [box(end - 0.618 * (end - start), end - 0.786 * (end - start), "Fib 0.618-0.786", False), box(start, start, "swing start", True), box(end, end, "swing end", True)]
