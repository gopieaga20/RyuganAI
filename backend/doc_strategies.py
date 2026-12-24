"""The twelve 5-minute strategies of the owner's "Intraday options strategy sheet" (strategy keys doc_*). CE rules below; a PE is the mirror image.
A thirteenth, pivot_pe (PE only, not from the sheet): opens above the pivot with a gap up; a candle closes below the pivot and VWAP; entry when the next
candle breaks its low; stop above its high; target S1.

Every stop is structural and is hit only when a candle CLOSES beyond it (a fixed-points stop, chosen on the form, on a touch). Entry is the next candle's open after the confirming candle. One position at a time per
strategy, at most `max_trades` a day. A target is hit on touch. Reaching Target 1 closes the whole trade (condition "run" on: half is booked there, the stop
moves to the entry and the rest runs to Target 2).

1 / 2   gap_ce / gap_pe      opens below (above) yesterday's close; goes past yesterday's low (high) and closes back inside; retests it and holds; crosses yesterday's close on strong volume; the next
                             candle closes past that candle's high (low). T1 yesterday's open (if past the close), T2 yesterday's high (low). Stop: the retest's low.
3 / 4   fibpb_ce / fibpb_pe  the latest swing (see _swing) under the trend-based Fib extension: level r = swing start + r x the swing, so 0.618 lies above 0.5
                             for a rise. A pullback to 0.618 (0.5 may be reached too), a candle closes back beyond 0.618, and the NEXT candle goes on (green, closing
                             higher). A close past a 0.786 retracement cancels. T1 the swing end (1.0), T2 1.618. Stop: the pullback's low.
5 / 6   failfib_pe / failfib_ce  the same swing (5: up, 6: down): 0.618 reached and a candle closes beyond it (the bounce failed). A second Fib is drawn from the swing
                             end to the newest extreme of that move; a bounce to ITS 0.618, a close back past it, and the next candle goes on: trade the other way.
                             A close back past the first 0.618, or past the second swing's 0.786 retracement, cancels. T1 the second swing's extreme, T2 1.618.
                             Stop: its 0.5 level.
                             3 - 6 take one trade a swing: the next swing is drawn only from the candles after the traded one's end (the recent swing).
7 / 8   e9v_ce / e9v_pe      9 EMA crosses the session VWAP; a pullback touches the EMA but not the VWAP; a candle closes past it; the NEXT candle closes past
                             that one without a long wick. Stop: the crossover candle's low.
                             Or, with the EMA already above the VWAP from the open and no cross: the first green candle wholly above the VWAP, stop at its low. Exit: a red (green) candle opening and closing below (above) the 9 EMA.
9 / 10  band_ce / band_pe    close across the VWAP; a pullback; a green (red) candle opening and closing past the pullback candle and the band. T1 yesterday's
                             last higher low (lower high), T2 yesterday's high (low). Exit: a candle that opens and closes past VWAP against the trade.
                             Stop: the pullback.
11 / 12 brej_pe / brej_ce    a close back inside the upper (lower) band, then a red (green) candle closing past its low (high); skipped when the other band is
                             nearer than the stop or the entry is near the day's first candle high (11) / low (12). T1 VWAP, T2 the other band. Stop: a close past the crossing candle's high (low) that is also
                             outside that band.
Each condition can be switched (CONDITIONS; `flip` lists the ids changed from their default). The form's copy is DOC_CONDITIONS in frontend/js/backtest-utils.js.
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
    "doc_pivot_pe": "13. Gap-up pivot fade (PE)",
}
SHEET = {k: v for k, v in NAMES.items() if k != "doc_pivot_pe"}      # the owner's twelve: what setup_doc_strategies.py adds
DIRS = {k: 1 if k in ("doc_gap_ce", "doc_fibpb_ce", "doc_failfib_ce", "doc_e9v_ce", "doc_band_ce", "doc_brej_ce") else -1 for k in NAMES}
EXIT_ON = {"doc_e9v_ce": "a red candle that opens and closes below the 9 EMA", "doc_e9v_pe": "a green candle that opens and closes above the 9 EMA",
           "doc_band_ce": "a close back inside the band or past VWAP", "doc_band_pe": "a close back inside the band or past VWAP",
           "doc_brej_pe": "a touch of the lower VWAP band", "doc_brej_ce": "a touch of the upper VWAP band"}
CLOSE_EXITS = ("SL (close)", "Trail stop (close)", "Candle exit", "EMA exit", "Band exit", "VWAP close")      # decided by a candle's close

# condition ids per kind, on by default unless listed in DEFAULT_OFF
CONDITIONS = {"gap": ("gap", "retest", "volume", "next", "close", "run"), "fibpb": ("wick", "confirm", "open_above", "valid", "close", "run"),
              "failfib": ("fail", "confirm", "open_above", "valid", "close", "stop05", "run"),
              "e9v": ("already", "pull", "novwap", "vwap", "confirm", "open", "sr", "close", "ema_exit", "reject_exit"),
              "band": ("band", "vwap", "colour", "open_above", "skip_touch", "close", "targets", "vwap_exit", "band_exit", "run"),
              "brej": ("confirm", "room", "first", "close", "band_stop", "run"),
              "pivot": ("gap", "vwap", "rr", "close")}
DEFAULT_OFF = {("fibpb", "wick"), ("fibpb", "open_above"), ("failfib", "open_above"), ("band", "skip_touch"), ("band", "band_exit"), ("e9v_ce", "vwap"), ("e9v", "open"), ("e9v", "sr"), ("e9v", "reject_exit"), ("pivot", "close"),
               *((kind, "run") for kind in ("gap", "fibpb", "failfib", "band", "brej"))}


def conditions(key: str, flip: str = "") -> set:
    """The ids that are on for this strategy: its defaults, with those named in `flip` (comma separated) reversed."""
    kind = key[4:-3]
    changed = set(flip.split(",")) if flip else set()
    off = lambda c: (kind, c) in DEFAULT_OFF or (key[4:], c) in DEFAULT_OFF
    return {c for c in CONDITIONS[kind] if off(c) == (c in changed)}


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
def _gap(today, prev, before, d, k, log, on):
    """Strategies 1 (d = +1) and 2."""
    if not prev or not today:
        return []
    pdh, pdl, pdo, pdc = max(c["h"] for c in prev), min(c["l"] for c in prev), prev[0]["o"], prev[-1]["c"]
    near, far = (pdl, pdh) if d > 0 else (pdh, pdl)                    # the side reclaimed / the far target
    edge, side, far_side = ("low", "above", "high") if d > 0 else ("high", "below", "low")
    gapped = d * (today[0]["o"] - pdc) < 0                              # the gap is from yesterday's close
    if "gap" in on and not gapped:
        log(today[0], "x", f"No gap {'down below' if d > 0 else 'up above'} yesterday's close ({pdc:.1f}): nothing to do today")
        return []
    low, high = ("l", "h") if d > 0 else ("h", "l")
    bars = before + today
    state, stop, out, was_out = 0, None, [], d * (today[0]["o"] - near) < 0      # opened past yesterday's low (high) already
    lower = lambda a, b: b if a is None or d * (b - a) < 0 else a
    for i, c in enumerate(today):
        if state > 0 and d * (c["c"] - near) < 0:                      # closed back outside: start again
            log(c, "x", f"Closed back outside yesterday's {edge}: start again")
            state, stop = 0, None
        if state == 0:
            was_out = was_out or d * (c[low] - near) < 0
            if was_out and d * (c["c"] - near) > 0:
                log(c, "1", f"Closed back {side} yesterday's {edge} ({near:.1f})")
                state = 1
                if "retest" not in on:
                    state, stop = 2, c[low]
                else:
                    continue
            else:
                continue
        elif "retest" not in on:
            stop = lower(stop, c[low])
        elif d * (c[low] - (near + d * TOUCH * k)) <= 0:               # the retest, which holds (checked above)
            if state == 1:
                log(c, "2", f"Retest of yesterday's {edge} held")
            state = max(state, 2)
            stop = lower(stop, c[low])
        signal = False
        if state == 3:
            if d * (c["c"] - today[i - 1][high]) > 0:
                log(c, "4", f"Closed past the previous candle's {far_side}: signal")
                signal = True
            else:
                log(c, "x", f"The next candle did not close past the previous candle's {far_side}")
                state = 2
        elif state == 2 and i and d * (today[i - 1]["c"] - pdc) <= 0 < d * (c["c"] - pdc):
            if "volume" not in on or strong(bars, len(before) + i):
                log(c, "3", f"Crossed {side} yesterday's close ({pdc:.1f})" + ("" if "next" in on else ": signal"))
                if "next" in on:
                    state = 3
                else:
                    signal = True
            else:
                log(c, "x", f"Crossed {side} yesterday's close ({pdc:.1f}) but the volume was weak")
        if signal:
            t1 = pdo if d * (pdo - pdc) > 0 else None
            return [{"t": c["t"], "i": i, "stop": stop, "t1": t1, "target": far}]
    return out


SWING_BARS = 14          # the "average candle" a swing is measured in: the mean high-low of this many candles


def _unit(before, today) -> list:
    """Per candle of today, the average candle's size up to it (yesterday's candles fill the start of the day)."""
    ranges = [c["h"] - c["l"] for c in before[-SWING_BARS:]] + [c["h"] - c["l"] for c in today]
    first = len(ranges) - len(today)
    out = []
    for i in range(len(today)):
        part = ranges[max(0, first + i + 1 - SWING_BARS):first + i + 1]
        out.append(sum(part) / len(part))
    return out


def _swing(today, d, least, used=None):
    """Per candle, the swing now in direction d: (start, end, start time, the candle redrew it, the end's index); Nones while smaller than least[end's index].

    Found from the candles' shape, on any price scale (d = +1: low to high; -1: high to low):
    - it starts at the day's low (high), and moves there again on every new low (high);
    - the end is the furthest price since the start;
    - a pullback from the end that reaches the 0.618 level is a turn: when price then goes past the old end, the new swing starts at that pullback's low
      (high), the recent swing. A shallower pause leaves the start where it is.
    A trade takes its swing: the caller puts that swing's end index into `used`, and the next one is drawn only from the candles after it."""
    ahead, back = ("h", "l") if d > 0 else ("l", "h")
    start = end = since = pull = pull_t = None
    end_i = 0

    def take(i, c):
        nonlocal start, end, since, end_i, pull, pull_t
        if start is None or d * (c[back] - start) < 0:
            start, end, since, end_i, pull = c[back], c[back], c["t"], i, None
        elif d * (c[ahead] - end) > 0:
            if pull is not None and d * (pull - (start + 0.618 * (end - start))) <= 0 and d * (end - start) >= least[end_i]:
                start, since = pull, pull_t
            end, end_i, pull = c[ahead], i, None
        else:
            if pull is None or d * (c[back] - pull) < 0:
                pull, pull_t = c[back], c["t"]
            return False
        return True

    for i, c in enumerate(today):
        fresh = take(i, c)
        yield (start, end, since, fresh, end_i) if d * (end - start) > 0 and d * (end - start) >= least[end_i] else (None, None, None, True, None)
        if used:
            first = used.pop() + 1
            start = end = since = pull = None
            for j in range(first, i + 1):
                take(j, today[j])


def _least(before, today, swing) -> list:
    """Per candle, the least size of a swing: `swing` average candles."""
    return [swing * u for u in _unit(before, today)]


def _goes_on(c, check, d, on) -> bool:
    """The candle after the one that closed back past 0.618: in the trade's colour, closing beyond that close ("open_above": opening beyond it too)."""
    return d * (c["c"] - check["c"]) > 0 and d * (c["c"] - c["o"]) > 0 and ("open_above" not in on or d * (c["o"] - check["c"]) > 0)


def _fib(today, d, least, log, on, trace=None):
    """Strategies 3 (d = +1) and 4: a pullback to the swing's 0.618, a candle closing back past it, the next candle going on."""
    back = "l" if d > 0 else "h"
    over = "above" if d > 0 else "below"
    out, touched, rejected, done, check = [], None, False, None, None
    used = []
    for i, (c, (start, end, since, fresh, end_i)) in enumerate(zip(today, _swing(today, d, least, used))):
        if trace is not None:
            trace[i] = (start, end)                                     # for the chart's lines
        if fresh:
            touched, rejected, check = None, False, None
            continue
        size = end - start
        l618, l786 = start + 0.618 * size, end - 0.786 * size          # the trend-based 0.618; the deeper 0.786 retracement
        if (start, end) == done:
            continue
        if touched is None:
            if d * (c[back] - l618) <= 0:
                touched = i
                log(c, "1", f"Price retraced to 0.618 ({l618:.1f}) of the swing {start:.1f} to {end:.1f}")
            else:
                continue
        since_touch = today[touched:i + 1]
        if "valid" in on and (d * (c["c"] - l786) < 0 or d * (c["c"] - start) < 0):       # invalid: this swing is spent
            log(c, "x", f"Closed past the 0.786 retracement ({l786:.1f}): this swing is spent")
            done, touched, check = (start, end), None, None
            continue
        signal = False
        if check is not None:
            signal = _goes_on(c, check, d, on)
            if not signal:
                log(c, "x", "The next candle did not carry on: wait for another close back past 0.618")
            check = None
        if not signal:
            if "wick" not in on:
                rejected = True
            rng = c["h"] - c["l"]
            wick = min(c["o"], c["c"]) - c["l"] if d > 0 else c["h"] - max(c["o"], c["c"])
            if not rejected and d * (c[back] - l618) <= 0 and rng > 0 and wick >= 0.5 * rng:
                log(c, "2", "Long-wick rejection candle at 0.618")
                rejected = True
            crossed = d * (c["c"] - l618) > 0 and (d * (c[back] - l618) <= 0 or (i > 0 and d * (today[i - 1]["c"] - l618) <= 0))
            if rejected and crossed:
                if "confirm" in on:
                    log(c, "3", f"Closed back {over} 0.618 ({l618:.1f}): the next candle must carry on")
                    check = c
                else:
                    log(c, "3", f"Closed back {over} 0.618 ({l618:.1f}): signal")
                    signal = True
        else:
            log(c, "4", f"The next candle closed {over} it too: signal")
        if signal:
            stop = min(x["l"] for x in since_touch) if d > 0 else max(x["h"] for x in since_touch)
            out.append({"t": c["t"], "i": i, "stop": stop, "t1": end, "target": start + d * 1.618 * abs(size),
                        "leg": {"start": start, "end": end, "from": since}})
            done, touched, rejected, check = (start, end), None, False, None
            used.append(end_i)
    return out


def _failfib(today, w, least, log, on, trace=None):
    """Strategies 5 (w = +1, a rise that fails: PE) and 6 (w = -1: CE). `trace`: filled per candle with (swing start, end, second Fib 0.618, 0.5) for the chart."""
    d = -w                                                              # the trade's direction
    back, ahead = ("l", "h") if w > 0 else ("h", "l")
    past, over = ("below", "above") if w > 0 else ("above", "below")
    out, done = [], None
    touched = first = None                                              # first: (start, end, since) of the swing whose 0.618 did not hold
    far = far_i = check = None                                          # the failed move's extreme, its candle, and the close waiting to be confirmed
    hit = False
    used = []
    for i, (c, (start, end, since, fresh, end_i)) in enumerate(zip(today, _swing(today, w, least, used))):
        if trace is not None:
            trace[i] = (start, end, None, None)
        if first is None:
            if fresh:
                touched = None
                continue
            if (start, end) == done:
                continue
            l618 = start + 0.618 * (end - start)
            if touched is None:
                if w * (c[back] - l618) > 0:
                    continue
                touched = i
                log(c, "1", f"Price retraced to 0.618 ({l618:.1f}) of the swing {start:.1f} to {end:.1f}")
            if w * (c["c"] - l618) < 0:
                log(c, "2", f"Closed {past} 0.618 ({l618:.1f}): it did not hold. A second Fib is drawn over this move")
                first, far, far_i, hit, check = (start, end, since, end_i), c[back], i, False, None
            elif "fail" in on and i > touched:
                log(c, "x", f"Closed back past 0.618 ({l618:.1f}): the bounce did not fail")
                touched = None
            continue
        start, end, since, end_i = first
        l618 = start + 0.618 * (end - start)
        size = far - end                                                # the second Fib: from the swing end to the failed move's extreme
        level, half, limit = end + 0.618 * size, end + 0.5 * size, far - 0.786 * size
        if ("fail" in on and w * (c["c"] - l618) > 0) or ("valid" in on and (w * (c["c"] - limit) > 0 or w * (c["c"] - end) > 0)):
            log(c, "x", f"Closed back {over} {l618 if w * (c['c'] - l618) > 0 else limit:.1f}: the setup is off")
            first, touched, check = None, None, None
            continue
        signal = False
        if check is not None:
            signal = _goes_on(c, check, d, on)
            if not signal:
                log(c, "x", "The next candle did not carry on: wait for another close past the second 0.618")
            check = None
        if signal:
            log(c, "4", f"The next candle closed {past} it too: signal")
        elif w * (c[back] - far) < 0:                                   # the move went further: redraw the second Fib
            far, far_i, hit = c[back], i, False
            continue
        else:
            if trace is not None:
                trace[i] = (*trace[i][:2], level, half)
            if w * (c[ahead] - level) >= 0:
                hit = True
            crossed = w * (c["c"] - level) < 0 and (w * (c[ahead] - level) >= 0 or w * (today[i - 1]["c"] - level) >= 0)
            if hit and crossed:
                why = f"A bounce to the second Fib's 0.618 ({level:.1f}) closed back {past} it"
                if "confirm" in on:
                    log(c, "3", f"{why}: the next candle must carry on")
                    check = c
                else:
                    log(c, "3", why + ": signal")
                    signal = True
        if signal:
            since_far = today[far_i + 1:i + 1] or [c]
            stop = half if "stop05" in on else max(x["h"] for x in since_far) if w > 0 else min(x["l"] for x in since_far)
            out.append({"t": c["t"], "i": i, "stop": stop, "t1": far, "target": end + 1.618 * size,
                        "leg": {"start": end, "end": far, "from": since}})
            done, first, touched = (start, end), None, None
            used.append(end_i)
    return out


def first_level(today, d) -> float:
    """What an entry must be past (strategies 7 / 8): a CE the day's first candle's high if it was green, its low if red; a PE its low if green, high if red."""
    c = today[0]
    green = c["c"] >= c["o"]
    return c["h" if (green if d > 0 else not green) else "l"]


def swings(candles, side: str, n: int = 2) -> list:
    """[(index, price)] of the swing highs (side "h") or lows ("l"): not passed by the n candles on each side."""
    d = 1 if side == "h" else -1
    return [(j, candles[j][side]) for j in range(n, len(candles) - n)
            if all(d * (candles[j][side] - candles[j + q][side]) >= 0 for q in range(-n, n + 1))]


def barriers(today, prev, d, i) -> list:
    """Resistance for a CE (d = +1), support for a PE: yesterday's high and R1 (low and S1) and today's swing highs (lows) confirmed by candle i."""
    side = "h" if d > 0 else "l"
    out = [p for _, p in swings(today[:i + 1], side)]
    if prev:
        hi, lo, close = max(c["h"] for c in prev), min(c["l"] for c in prev), prev[-1]["c"]
        pivot = (hi + lo + close) / 3
        out += [hi, 2 * pivot - lo] if d > 0 else [lo, 2 * pivot - hi]
    return out


def yesterday_targets(prev, d):
    """Strategies 9 / 10: (target 1, target 2) = yesterday's last higher low and high for a CE, its last lower high and low for a PE."""
    if not prev:
        return None, None
    turns = [p for _, p in swings(prev, "l" if d > 0 else "h")]
    first = next((turns[j] for j in range(len(turns) - 1, 0, -1) if d * (turns[j] - turns[j - 1]) > 0), None)
    return first, (max(c["h"] for c in prev) if d > 0 else min(c["l"] for c in prev))


def _e9v(today, before, d, band, log, on, prev, near):
    """Strategies 7 (d = +1) and 8."""
    low, high = ("l", "h") if d > 0 else ("h", "l")
    ema = ema9(before, today)
    over, pulled = ("above", "high") if d > 0 else ("below", "low")
    level = first_level(today, d) if today else 0.0
    out, armed, retest, cross, told, check = [], False, None, None, False, None
    wick = lambda c: c["h"] - max(c["o"], c["c"]) if d > 0 else min(c["o"], c["c"]) - c["l"]
    already = "already" in on                                                   # still true: the EMA has been past the VWAP since the open
    for i, c in enumerate(today):
        vw = band[i][0]
        already = already and d * (ema[i] - vw) > 0
        if already and i >= 2 and d * (c["o"] - vw) > 0 and d * (c["c"] - vw) > 0 and d * (c["c"] - c["o"]) > 0:      # i = 2: entry from 09:30
            log(c, "4", f"9 EMA {over} VWAP since the open, and a candle opened and closed {over} it: signal")
            out.append({"t": c["t"], "i": i, "stop": c[low], "t1": None, "target": None, "ema": ema})
            already = False
            continue
        if i and d * (ema[i - 1] - band[i - 1][0]) <= 0 < d * (ema[i] - vw):
            armed, retest, cross, told, check = True, None, c, False, None
            log(c, "1", f"9 EMA crossed {over} VWAP")
            if "pull" in on:
                continue
        if not armed:
            continue
        if d * (ema[i] - vw) <= 0 or ("novwap" in on and c is not cross and d * (c[low] - vw) <= 0):   # wait for a fresh cross
            log(c, "x", "The pullback reached VWAP: wait for a new cross")
            armed, retest, check = False, None, None
            continue
        if check is not None:                                                   # the candle after the check candle decides
            ok = d * (c["c"] - check["h" if d > 0 else "l"]) > 0 and d * (c["c"] - c["o"]) > 0 and wick(c) <= abs(c["c"] - c["o"])
            check = None
            if ok:
                log(c, "4", f"Closed {over} the check candle's {pulled} without a long wick: signal")
                out.append({"t": c["t"], "i": i, "stop": cross[low], "t1": None, "target": None, "ema": ema})
                armed, retest = False, None
                continue
            log(c, "x", f"The next candle did not close {over} the check candle's {pulled}, or had a long wick")
        ready = ("pull" not in on or (retest is not None and d * (c["c"] - retest[high]) > 0)) and ("vwap" not in on or d * (c["c"] - vw) > 0)
        if ready:
            ahead = [x for x in barriers(today, prev, d, i) if 0 <= d * (x - c["c"]) <= near] if "sr" in on else []
            if ahead:
                wall = max(ahead, key=lambda x: d * x)
                log(c, "x", f"{'Resistance' if d > 0 else 'Support'} just ahead ({wall:.1f}): wait")
            elif "open" not in on or d * (c["c"] - level) > 0:
                why = f"Closed {over} the pullback candle's {pulled} ({retest[high]:.1f})" if "pull" in on else "Entry on the cross"
                why += f" and {over} the first candle ({level:.1f})" if "open" in on else ""
                if "confirm" in on:
                    log(c, "3", f"{why}: check candle, the next one must close {over} {c[high]:.1f}")
                    check, retest = c, None
                    continue
                log(c, "3", why + ": signal")
                out.append({"t": c["t"], "i": i, "stop": cross[low], "t1": None, "target": None, "ema": ema})
                armed, retest = False, None
                continue
            elif not told:
                log(c, "x", f"Not yet {over} the day's first candle ({level:.1f}): wait")
                told = True
        if "pull" in on and d * (c[low] - ema[i]) <= 0:
            log(c, "2", f"Pullback touched the 9 EMA; now needs a close {over} {c[high]:.1f}")
            retest = c
    return out


def _band(today, d, band, log, on, prev):
    """Strategies 9 (d = +1) and 10."""
    low, high = ("l", "h") if d > 0 else ("h", "l")
    edge = 1 if d > 0 else 2
    side, pulled, over = ("upper", "high", "above") if d > 0 else ("lower", "low", "below")
    out, armed, pull = [], False, None
    t1, far = yesterday_targets(prev, d) if "targets" in on else (None, None)
    for i, c in enumerate(today):
        vw = band[i][0]
        if not armed:
            if i and d * (today[i - 1]["c"] - band[i - 1][0]) <= 0 < d * (c["c"] - vw):
                armed, pull = True, None
                log(c, "1", f"Closed {over} VWAP")
            continue
        if i < BAND_FROM:                                               # the bands are too narrow to mean anything yet
            continue
        if "skip_touch" in on and d * (c[low] - vw) <= 0:
            log(c, "x", "The pullback reached VWAP: wait for a new breakout")
            armed, pull = False, None
            continue
        if (pull is not None and d * (c["c"] - pull[high]) > 0 and ("band" not in on or d * (c["c"] - band[i][edge]) > 0)
                and ("vwap" not in on or d * (c["c"] - vw) > 0) and ("colour" not in on or d * (c["c"] - c["o"]) > 0)
                and ("open_above" not in on or (d * (c["o"] - pull[high]) > 0 and ("band" not in on or d * (c["o"] - band[i][edge]) > 0)))):
            log(c, "3", f"Closed past the pullback candle's {pulled} ({pull[high]:.1f})" + (f" and {over} the {side} band" if "band" in on else "") + ": signal")
            out.append({"t": c["t"], "i": i, "stop": pull[low], "t1": t1, "target": far})
            armed, pull = False, None
            continue
        if d * (c["c"] - c["o"]) < 0 or d * (c[low] - today[i - 1][low]) < 0:
            log(c, "2", f"Pullback candle; now needs a close past {c[high]:.1f}")
            pull = c
    return out


def _brej(today, d, band, half, log, on, near):
    """Strategies 11 (d = -1: back below the upper band) and 12."""
    edge, other = (2, 1) if d > 0 else (1, 2)
    stop_side, beyond = ("l", "h") if d > 0 else ("h", "l")
    side, colour, past = ("lower", "green", "high") if d > 0 else ("upper", "red", "low")
    out = []
    for i, c in enumerate(today):
        if i < BAND_FROM or not (d * (today[i - 1]["c"] - band[i - 1][edge]) < 0 < d * (c["c"] - band[i][edge])):
            continue
        stop, j = c[stop_side], i
        if "confirm" in on:
            log(c, "1", f"Closed back inside the {side} VWAP band")
            j = i + 1
            if j >= len(today):
                continue
            n = today[j]
            if not (d * (n["c"] - n["o"]) > 0 and d * (n["c"] - c[beyond]) > 0):
                log(n, "x", f"The next candle was not {colour} closing past the crossover candle's {past} ({c[beyond]:.1f})")
                continue
        entry = today[j]
        if "room" in on and d * (band[j][other] - entry["c"]) < d * (entry["c"] - stop):   # the other band is nearer than the stop
            log(entry, "x", "The other band is nearer than the stop: skipped")
            continue
        first = today[0]["h" if d < 0 else "l"]
        if "first" in on and abs(entry["c"] - first) <= near:
            log(entry, "x", f"Near the day's first candle {'high' if d < 0 else 'low'} ({first:.1f}): skipped")
            continue
        t1 = band[j][0] if half and d * (band[j][0] - entry["c"]) > 0 else None
        log(entry, "2" if "confirm" in on else "1", (f"A {colour} candle closed past the crossover candle's {past}" if "confirm" in on else f"Closed back inside the {side} VWAP band") + ": signal")
        out.append({"t": entry["t"], "i": j, "stop": stop, "t1": t1, "target": None, "band_target": other})
    return out


FADE_FROM, FADE_TO = 9 * 60 + 15, 10 * 60 + 55     # the starts of the candles that close from 09:20 to 11:00
FADE_REWARD = 1.5                                  # "rr": S1 must be at least this many times the risk away


def _pivot_fade(today, prev, d, band, log, on):
    """13: the signal carries its own entry price (the break of the signal candle's low), taken in the next candle."""
    if not prev or not today:
        return []
    hi, lo, pdc = max(c["h"] for c in prev), min(c["l"] for c in prev), prev[-1]["c"]
    pivot = (hi + lo + pdc) / 3
    s1 = 2 * pivot - hi
    opened = today[0]["o"]
    if opened <= pivot or ("gap" in on and opened <= pdc):
        log(today[0], "x", f"Did not open above the pivot ({pivot:.1f})" + (" with a gap up" if "gap" in on else "") + ": nothing to do today")
        return []
    for i, c in enumerate(today[:-1]):
        if not FADE_FROM <= _minute(c) <= FADE_TO or c["c"] >= pivot or ("vwap" in on and c["c"] >= band[i][0]):
            continue
        nxt = today[i + 1]
        if nxt["l"] >= c["l"]:
            log(c, "x", "Closed below the pivot, but the next candle did not break its low")
            continue
        entry, stop = min(nxt["o"], c["l"]), c["h"]
        if entry <= s1 or ("rr" in on and entry - s1 < FADE_REWARD * (stop - entry)):
            log(c, "x", f"S1 ({s1:.1f}) is too near for the risk")
            continue
        log(c, "1", f"Closed below the pivot ({pivot:.1f}); the next candle broke its low: PE at {entry:.1f}, stop {stop:.1f}, target S1 {s1:.1f}")
        return [{"t": c["t"], "i": i, "entry": entry, "stop": stop, "t1": None, "target": s1}]
    return []


def signals(key: str, today: list, before: list, k: float, swing: float, sd: float, weighted: bool, half: bool = False, log=lambda *a: None, flip: str = "", near: float = 10.0):
    """(signals oldest first, the session's VWAP and bands). `before`: earlier sessions' candles, the last one being yesterday's."""
    d = DIRS[key]
    on = conditions(key, flip)
    band = lines(today, weighted, sd)
    day = lambda c: dt.datetime.fromtimestamp(c["t"], _IST).date()
    prev = [c for c in before if day(c) == day(before[-1])] if before else []
    kind = key[4:-3]
    if kind == "gap":
        found = _gap(today, prev, before, d, k, log, on)
    elif kind == "fibpb":
        found = _fib(today, d, _least(before, today, swing), log, on)
    elif kind == "failfib":
        found = _failfib(today, -d, _least(before, today, swing), log, on)
    elif kind == "e9v":
        found = _e9v(today, before, d, band, log, on, prev, near * k)
    elif kind == "band":
        found = _band(today, d, band, log, on, prev)
    elif kind == "pivot":
        found = _pivot_fade(today, prev, d, band, log, on)
    else:
        found = _brej(today, d, band, half, log, on, near * k)
    return found, band


def walk(key: str, sig: dict, today: list, band: list, trail: bool, on: set = None) -> dict:
    """The trade of one signal from the next candle's open: {entry_t, entry, exit_t, exit, why, stop (at the end), t1_t, points}."""
    d, n = DIRS[key], sig["i"] + 1
    kind = key[4:-3]
    on = conditions(key) if on is None else on
    entry, stop, t1, target = sig.get("entry", today[n]["o"]), sig["stop"], sig["t1"], sig["target"]
    if t1 is not None and d * (t1 - entry) <= 0:
        t1 = None
    whole = t1 is not None and "run" not in on                        # Target 1 reached = the trade is done, in profit
    if whole:
        target, t1 = t1, None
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
        goal = band[j - 1][sig["band_target"]] if "band_target" in sig and not whole else target
        worst = c["l"] if d > 0 else c["h"]
        if "close" not in on and d * (worst - cur) <= 0:                # the stop on a touch, before any target of the same candle
            out = (c["o"] if d * (c["o"] - cur) <= 0 else cur, c, "SL" if cur == stop else "Trail stop")
            break
        if half_t is not None and d * (worst - entry) <= 0:             # "run": the rest never gives the profit back
            out = (c["o"] if d * (c["o"] - entry) <= 0 else entry, c, "Trail stop")
            break
        if t1 is not None and half_t is None and d * (best - t1) >= 0:
            banked, share, half_t = 0.5 * d * (t1 - entry), 0.5, c["t"]
        if goal is not None and d * (best - goal) >= 0 and d * (goal - entry) > 0:
            out = (c["o"] if d * (c["o"] - goal) >= 0 else goal, c, "Target")
            break
        held = kind == "brej" and "band_stop" in on and d * (c["c"] - band[j][2 if d > 0 else 1]) >= 0      # 11 / 12: still inside the band
        if "close" in on and d * (c["c"] - cur) < 0 and not held:
            out = (c["c"], c, "SL (close)" if cur == stop else "Trail stop (close)")
            break
        if kind == "e9v" and "ema_exit" in on and sig.get("ema"):
            line_now = sig["ema"][j]
            if d * (c["o"] - line_now) < 0 and d * (c["c"] - line_now) < 0 and d * (c["c"] - c["o"]) < 0:
                out = (c["c"], c, "EMA exit")
                break
        if kind == "e9v" and "reject_exit" in on:
            if rej is not None and d * (c["c"] - rej["l" if d > 0 else "h"]) < 0:
                out = (c["c"], c, "Candle exit")
                break
            rej = c if pin(c) else None
        elif kind == "band":
            if "vwap_exit" in on and d * (c["o"] - band[j][0]) < 0 and d * (c["c"] - band[j][0]) < 0 and d * (c["c"] - c["o"]) < 0:
                out = (c["c"], c, "VWAP close")
                break
            body, line = abs(c["c"] - c["o"]), band[j][edge]
            beyond = max(0.0, min(body, d * (line - (min(c["o"], c["c"]) if d > 0 else max(c["o"], c["c"])))))
            if "band_exit" in on and outside and d * (c["c"] - line) < 0 and (body == 0 or beyond >= 0.7 * body):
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
    return {"entry_t": today[n]["t"], "entry": entry, "exit_t": at["t"], "exit": price, "why": why, "stop": cur, "t1": t1, "t1_t": half_t, "target": target,
            "points": banked + share * d * (price - entry)}


# ───────────── what the backtest chart shows: the strategy's own lines and each rule step ─────────────
def explain(key: str, today: list, before: list, k: float, swing: float, sd: float, weighted: bool, flip: str = "", half: bool = True, near: float = 10.0) -> dict:
    """{lines: [{title, color, dashed, steps, points: [{t, v}]}], steps: [{t, n ("1".."4" or "x"), text}]} of one session.
    The steps are reported by the same code that finds the signals, so the chart cannot disagree with the trades."""
    steps = []
    _, band = signals(key, today, before, k, swing, sd, weighted, half, flip=flip, near=near, log=lambda c, n, text: steps.append({"t": c["t"], "n": n, "text": text}))
    d, kind = DIRS[key], key[4:-3]
    line = lambda title, color, values, dashed=False, stepped=False: {"title": title, "color": color, "dashed": dashed, "steps": stepped,
                                                                     "points": [{"t": c["t"], "v": round(v, 2)} for c, v in zip(today, values) if v is not None]}
    out = []
    if kind == "pivot" and before and today:
        day = lambda c: dt.datetime.fromtimestamp(c["t"], _IST).date()
        prev = [c for c in before if day(c) == day(before[-1])]
        hi, lo = max(c["h"] for c in prev), min(c["l"] for c in prev)
        pivot = (hi + lo + prev[-1]["c"]) / 3
        out = [line(name, color, [v] * len(today), dashed=True) for name, color, v in (("Pivot", "#e879f9", pivot), ("S1", "#2dd4bf", 2 * pivot - hi))]
    elif kind == "e9v":
        out = [line("EMA 9", "#38bdf8", ema9(before, today))]
        if today and "open" in conditions(key, flip):
            out.append(line("1st candle", "#94a3b8", [first_level(today, d)] * len(today), dashed=True))
    elif kind in ("band", "brej"):
        out = [line(name, "#2dd4bf", [None if i < BAND_FROM else b[j] for i, b in enumerate(band)], dashed=True) for j, name in ((1, "Upper band"), (2, "Lower band"))]
    elif kind == "gap" and before and today:
        day = lambda c: dt.datetime.fromtimestamp(c["t"], _IST).date()
        prev = [c for c in before if day(c) == day(before[-1])]
        out = [line(name, color, [v] * len(today), dashed=True) for name, color, v in (("Prev close", "#e879f9", prev[-1]["c"]), ("Prev open", "#94a3b8", prev[0]["o"]))]
    elif kind in ("fibpb", "failfib"):
        w = d if kind == "fibpb" else -d                             # the swing's direction
        seen = [None] * len(today)
        (_fib if kind == "fibpb" else _failfib)(today, w, _least(before, today, swing), lambda *a: None, conditions(key, flip), seen)
        out = [line(name, color, [None if x[0] is None else x[0] + r * (x[1] - x[0]) for x in seen], dashed=dashed, stepped=True)
               for name, color, r, dashed in (("Fib 0.618", "#38bdf8", 0.618, False), ("Fib 0.5", "#2dd4bf", 0.5, False), ("0.786 retrace", "#f472b6", 1 - 0.786, True))]
        if kind == "failfib":
            out += [line(name, color, [x[j] for x in seen], stepped=True) for j, name, color in ((2, "2nd Fib 0.618", "#facc15"), (3, "2nd Fib 0.5", "#fb923c"))]
    return {"lines": out, "steps": steps}


def zones(sig: dict, until: int) -> list:
    """Strategies 3-6, one taken trade: the trend-based 0.5-0.618 band and the swing's two ends, from where the swing began to the exit."""
    leg = sig["leg"]
    start, end = leg["start"], leg["end"]
    d = 1 if end > start else -1
    box = lambda a, b, label, dashed: {"kind": "fib", "dir": d, "from": leg["from"], "to": until, "top": round(max(a, b), 2), "bottom": round(min(a, b), 2), "label": label, "dashed": dashed}
    return [box(start + 0.5 * (end - start), start + 0.618 * (end - start), "Fib 0.5-0.618", False), box(start, start, "swing start", True), box(end, end, "swing end", True)]
