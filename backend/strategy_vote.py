"""Server-side port of the dashboard's strategy vote (frontend/js/strategies.js, smc-structure.js, indicators.js).

The auto paper-trader runs on the server so it keeps working with the browser closed, which means the same rules
must exist in Python. tests/test_strategy_parity.py runs both implementations on the same candles and fails if they
ever disagree, so the two cannot drift apart silently.

Candles are dicts {ts (ms), o, h, l, c, v}, oldest first.
"""
import math
from typing import Optional

IST_MS = 5.5 * 3600 * 1000

# The six-part setup (Dec 2026). The older strategies (EMA stack, structure, FVG, volume, SMC, news) no longer vote; their functions stay below for backtests.
STRATEGIES = {  # id -> weight
    "emavwap": 1, "rsi": 1, "sr": 1, "pohlc": 1, "trendline": 1, "pattern": 1, "pcr": 1,
}
NAMES = {"emavwap": "EMA 9 + VWAP", "rsi": "RSI momentum", "sr": "Support / resistance", "pohlc": "Previous day OHLC", "trendline": "Trend line", "pattern": "Chart pattern",
         "pcr": "Put-call ratio (PCR)"}
PCR_BULL, PCR_BEAR = 0.7, 0.5          # open-interest PCR (owner's levels, Dec 2026): 0.7 or more bullish, under 0.5 bearish, between neutral


def pcr_vote(pcr: float) -> dict:
    if pcr >= PCR_BULL:
        return {"vote": 1, "reason": f"PCR {pcr:.2f}: bullish ({PCR_BULL} or more)"}
    if pcr < PCR_BEAR:
        return {"vote": -1, "reason": f"PCR {pcr:.2f}: bearish (under {PCR_BEAR})"}
    return {"vote": 0, "reason": f"PCR {pcr:.2f}: balanced"}


def chain_pcr(rows: list):
    """Open-interest PCR of option-chain rows [{strike, ce: {oi}, pe: {oi}}] (same as option-chain.js computeChainStats), or None."""
    ce = sum((r.get("ce") or {}).get("oi") or 0 for r in rows)
    pe = sum((r.get("pe") or {}).get("oi") or 0 for r in rows)
    return pe / ce if rows and ce > 0 else None
CORE_IDS = ("emavwap", "rsi")
CHECKLIST_MIN = 2
CALL_RULES = ("checklist", "all", "score")
MIN_ADX = 20
CALL_SCORE = 3


def _round(x: float) -> int:
    """JavaScript's Math.round (halves round up), not Python's banker's rounding."""
    return int(math.floor(x + 0.5))


# ───────────── indicators (same maths as indicators.js) ─────────────
def ema(values, period):
    k = 2 / (period + 1)
    out, e = [], None
    for i, v in enumerate(values):
        e = v if i == 0 else v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(closes, period=14):
    out = []
    for i in range(len(closes)):
        if i < period:
            out.append(50.0)
            continue
        gain = loss = 0.0
        for j in range(i - period + 1, i + 1):
            d = closes[j] - closes[j - 1]
            if d > 0:
                gain += d
            else:
                loss -= d
        rs = (gain / period) / ((loss / period) or 0.0001)
        out.append(100 - 100 / (1 + rs))
    return out


def atr(candles, period=14):
    out = [0.0]
    for i in range(1, len(candles)):
        c, p = candles[i], candles[i - 1]
        tr = max(c["h"] - c["l"], abs(c["h"] - p["c"]), abs(c["l"] - p["c"]))
        if i < period:
            out.append(tr)
        elif i == period:
            out.append((sum(out) + tr) / period)
        else:
            out.append((out[i - 1] * (period - 1) + tr) / period)
    return out


def adx(candles, period=14):
    n = len(candles)
    out = [0.0] * n
    tr14 = p14 = m14 = 0.0
    dx = []
    for i in range(1, n):
        c, p = candles[i], candles[i - 1]
        tr = max(c["h"] - c["l"], abs(c["h"] - p["c"]), abs(c["l"] - p["c"]))
        up, dn = c["h"] - p["h"], p["l"] - c["l"]
        pdm = up if (up > dn and up > 0) else 0.0
        mdm = dn if (dn > up and dn > 0) else 0.0
        if i <= period:
            tr14 += tr; p14 += pdm; m14 += mdm
        else:
            tr14 = tr14 - tr14 / period + tr
            p14 = p14 - p14 / period + pdm
            m14 = m14 - m14 / period + mdm
        if i >= period:
            pdi = 100 * p14 / (tr14 or 1)
            mdi = 100 * m14 / (tr14 or 1)
            dx.append(100 * abs(pdi - mdi) / ((pdi + mdi) or 1))
            if len(dx) == period:
                out[i] = sum(dx) / period
            elif len(dx) > period:
                out[i] = (out[i - 1] * (period - 1) + dx[-1]) / period
    return out


def ist_day(ts_ms: float) -> str:
    import datetime as _dt
    return (_dt.datetime(1970, 1, 1) + _dt.timedelta(milliseconds=ts_ms + IST_MS)).strftime("%Y-%m-%d")


def vwap_ist(candles):
    """Per-IST-day VWAP; equal weights when the feed has no volume (Yahoo index data)."""
    out, tpv, vol, last = [], 0.0, 0.0, ""
    for c in candles:
        d = ist_day(c["ts"])
        if d != last:
            tpv, vol, last = 0.0, 0.0, d
        w = c.get("v") or 1
        tpv += (c["h"] + c["l"] + c["c"]) / 3 * w
        vol += w
        out.append(tpv / vol)
    return out


# ───────────── market structure (same as smc-structure.js) ─────────────
def build_structure(candles, k=3):
    n = len(candles)
    events = [None] * n
    trend = [0] * n
    fvgs = []
    last_h = last_l = None
    t = 0
    for i in range(n):
        j = i - k
        if j >= k:
            is_h = is_l = True
            for q in range(j - k, j + k + 1):
                if q == j:
                    continue
                if candles[q]["h"] >= candles[j]["h"]:
                    is_h = False
                if candles[q]["l"] <= candles[j]["l"]:
                    is_l = False
            if is_h:
                last_h = {"price": candles[j]["h"], "broken": False}
            if is_l:
                last_l = {"price": candles[j]["l"], "broken": False}
        c = candles[i]["c"]
        if last_h and not last_h["broken"] and c > last_h["price"]:
            events[i] = {"type": "BOS" if t == 1 else "CHoCH", "dir": "LONG"}
            last_h["broken"] = True
            t = 1
        elif last_l and not last_l["broken"] and c < last_l["price"]:
            events[i] = {"type": "BOS" if t == -1 else "CHoCH", "dir": "SHORT"}
            last_l["broken"] = True
            t = -1
        trend[i] = t
        if i >= 2:
            if candles[i - 2]["h"] < candles[i]["l"]:
                fvgs.append({"dir": "LONG", "top": candles[i]["l"], "bottom": candles[i - 2]["h"], "i": i, "used": False})
            elif candles[i - 2]["l"] > candles[i]["h"]:
                fvgs.append({"dir": "SHORT", "top": candles[i - 2]["l"], "bottom": candles[i]["h"], "i": i, "used": False})
    return {"events": events, "trend": trend, "fvgs": fvgs}


def fvg_retest(S, candles, i, direction, max_age=12):
    for q in range(len(S["fvgs"]) - 1, -1, -1):
        z = S["fvgs"][q]
        if z["i"] >= i:
            continue
        if i - z["i"] > max_age:
            break
        if z["dir"] != direction or z["used"] or i - z["i"] < 2:
            continue
        dead = False
        for m in range(z["i"] + 1, i):
            if (candles[m]["c"] < z["bottom"]) if direction == "LONG" else (candles[m]["c"] > z["top"]):
                dead = True
                break
        if dead:
            continue
        c = candles[i]
        if direction == "LONG" and c["l"] <= z["top"] and c["c"] > z["top"] and c["c"] > c["o"]:
            return z
        if direction == "SHORT" and c["h"] >= z["bottom"] and c["c"] < z["bottom"] and c["c"] < c["o"]:
            return z
    return None


# ───────────── smart money concepts: port of 'Smart Money Concepts [LuxAlgo]' (CC BY-NC-SA 4.0), same rules as frontend/js/smc.js ─────────────
def pivots(candles, i, k=3):
    out = []
    for j in range(k, i - k + 1):
        is_h = is_l = True
        for q in range(j - k, j + k + 1):
            if q == j:
                continue
            if candles[q]["h"] >= candles[j]["h"]:
                is_h = False
            if candles[q]["l"] <= candles[j]["l"]:
                is_l = False
        if is_h:
            out.append({"idx": j, "price": candles[j]["h"], "type": "H"})
        if is_l:
            out.append({"idx": j, "price": candles[j]["l"], "type": "L"})
    return out


NAN = float("nan")
SWING_SIZE, INTERNAL_SIZE, EQUAL_SIZE, EQUAL_THRESHOLD, ATR_LENGTH, MAX_BLOCKS = 50, 5, 3, 0.1, 200, 100
BULL, BEAR = 1, -1


def _isnan(x):
    return x != x


def _atr_series(candles, length):
    n = len(candles)
    out = [NAN] * n
    total, rma = 0.0, NAN
    for i in range(n):
        c = candles[i]
        if i == 0:
            tr = c["h"] - c["l"]
        else:
            pc = candles[i - 1]["c"]
            tr = max(c["h"] - c["l"], abs(c["h"] - pc), abs(c["l"] - pc))
        if i < length:
            total += tr
            if i == length - 1:
                rma = total / length
                out[i] = rma
        else:
            rma = (rma * (length - 1) + tr) / length
            out[i] = rma
    return out


def _new_pivot():
    return {"level": NAN, "last": NAN, "crossed": False, "idx": -1, "prev": NAN}


def build_smc(candles):
    """Port of 'Smart Money Concepts [LuxAlgo]' (c) LuxAlgo, CC BY-NC-SA 4.0: same rules as frontend/js/smc.js (see the notes there).
    Returns the events, order blocks, gaps, equal highs/lows, trailing range, both trends and this app's SMC vote per bar; `last` is the
    full reading at the final bar."""
    n = len(candles)
    atr = _atr_series(candles, ATR_LENGTH)
    parsed_h, parsed_l = [0.0] * n, [0.0] * n
    events, obs, fvgs, eqs = [], [], [], []
    trail_top, trail_bottom = [NAN] * n, [NAN] * n
    swing_bias, internal_bias, votes = [0] * n, [0] * n, [0] * n
    swing_high, swing_low, internal_high, internal_low = _new_pivot(), _new_pivot(), _new_pivot(), _new_pivot()
    equal_high, equal_low = _new_pivot(), _new_pivot()
    legs = {"swing": {"leg": 0, "prev": 0}, "internal": {"leg": 0, "prev": 0}, "equal": {"leg": 0, "prev": 0}}
    trailing = {"top": NAN, "bottom": NAN}
    trend = {"swing": 0, "internal": 0}
    live = {"internal": [], "swing": []}
    live_fvg = []
    cum_delta = 0.0
    last = None

    def structure(i, size, st, equal_hl, internal):
        if i >= size:
            hi, lo = -float("inf"), float("inf")
            for q in range(i - size + 1, i + 1):
                if candles[q]["h"] > hi:
                    hi = candles[q]["h"]
                if candles[q]["l"] < lo:
                    lo = candles[q]["l"]
            if candles[i - size]["h"] > hi:
                st["leg"] = 0
            elif candles[i - size]["l"] < lo:
                st["leg"] = 1
        change = (st["leg"] - st["prev"]) if i >= 1 else 0
        st["prev"] = st["leg"]
        if change == 0:
            return
        p = candles[i - size]
        if change == 1:
            pv = equal_low if equal_hl else internal_low if internal else swing_low
            if equal_hl and abs(pv["level"] - p["l"]) < EQUAL_THRESHOLD * atr[i]:
                eqs.append({"type": "EQL", "i": i, "level": p["l"], "a": pv["idx"], "b": i - size})
            pv["last"], pv["level"], pv["crossed"], pv["idx"] = pv["level"], p["l"], False, i - size
            if not equal_hl and not internal:
                trailing["bottom"] = pv["level"]
        else:
            pv = equal_high if equal_hl else internal_high if internal else swing_high
            if equal_hl and abs(pv["level"] - p["h"]) < EQUAL_THRESHOLD * atr[i]:
                eqs.append({"type": "EQH", "i": i, "level": p["h"], "a": pv["idx"], "b": i - size})
            pv["last"], pv["level"], pv["crossed"], pv["idx"] = pv["level"], p["h"], False, i - size
            if not equal_hl and not internal:
                trailing["top"] = pv["level"]

    def store_block(i, pv, internal, bias):
        arr = parsed_h if bias == BEAR else parsed_l
        best = pv["idx"]
        for q in range(pv["idx"], i):
            if (arr[q] > arr[best]) if bias == BEAR else (arr[q] < arr[best]):
                best = q
        ob = {"bias": bias, "top": parsed_h[best], "bottom": parsed_l[best], "idx": best, "formedAt": i, "internal": internal, "mitigatedAt": None}
        obs.append(ob)
        lst = live["internal"] if internal else live["swing"]
        if len(lst) >= MAX_BLOCKS:
            lst.pop()
        lst.insert(0, ob)

    def display(i, internal):
        c = candles[i]
        prev_close = candles[i - 1]["c"] if i >= 1 else NAN
        hi = internal_high if internal else swing_high
        lo = internal_low if internal else swing_low
        key = "internal" if internal else "swing"
        up = (not _isnan(hi["level"])) and (not _isnan(hi["prev"])) and c["c"] > hi["level"] and prev_close <= hi["prev"]
        if up and not hi["crossed"] and ((internal_high["level"] != swing_high["level"]) if internal else True):
            typ = "CHoCH" if trend[key] == BEAR else "BOS"
            hi["crossed"] = True
            trend[key] = BULL
            events.append({"i": i, "type": typ, "dir": "LONG", "level": hi["level"], "pivotIdx": hi["idx"], "internal": internal})
            store_block(i, hi, internal, BULL)
        down = (not _isnan(lo["level"])) and (not _isnan(lo["prev"])) and c["c"] < lo["level"] and prev_close >= lo["prev"]
        if down and not lo["crossed"] and ((internal_low["level"] != swing_low["level"]) if internal else True):
            typ = "CHoCH" if trend[key] == BULL else "BOS"
            lo["crossed"] = True
            trend[key] = BEAR
            events.append({"i": i, "type": typ, "dir": "SHORT", "level": lo["level"], "pivotIdx": lo["idx"], "internal": internal})
            store_block(i, lo, internal, BEAR)

    def mitigate(i, lst):
        c = candles[i]
        for k in range(len(lst) - 1, -1, -1):
            ob = lst[k]
            if (ob["bias"] == BEAR and c["h"] > ob["top"]) or (ob["bias"] == BULL and c["l"] < ob["bottom"]):
                ob["mitigatedAt"] = i
                del lst[k]

    def read(i, full):
        c = candles[i]
        bias = trend["internal"]

        def zero(reason):
            return {"vote": 0, "reason": reason, "bias": bias, "swing": trend["swing"], "ob": None, "eq": None, "zone": 0}
        if not bias:
            return zero("Structure undecided: no SMC setup")
        word = "Bullish" if bias > 0 else "Bearish"
        if trend["swing"] == -bias:
            return zero(f"{word} internal structure but the swing structure points the other way")
        hit = None
        for ob in sorted(live["internal"] + live["swing"], key=lambda o: -o["formedAt"]):
            if ob["bias"] != bias or ob["formedAt"] >= i:
                continue
            tapped = (c["l"] <= ob["top"] and c["c"] > c["o"]) if bias > 0 else (c["h"] >= ob["bottom"] and c["c"] < c["o"])
            if tapped:
                hit = ob
                break
        eq = (trailing["top"] + trailing["bottom"]) / 2
        zone = 0 if _isnan(eq) else (1 if c["c"] < eq else -1 if c["c"] > eq else 0)
        base = {"bias": bias, "swing": trend["swing"], "ob": hit, "eq": None if _isnan(eq) else eq, "zone": zone}
        if not hit:
            return {**base, "vote": 0, "reason": f"{word} structure but price is not tapping an order block" if full else ""}
        if zone != bias:
            half = "middle" if zone == 0 else "discount" if zone > 0 else "premium"
            return {**base, "vote": 0, "reason": f"{word} setup at an order block, but price is in the {half} half: wait for {'discount' if bias > 0 else 'premium'}" if full else ""}
        return {**base, "vote": bias, "reason": f"{word} structure, {'internal' if hit['internal'] else 'swing'} order block {hit['bottom']:.2f}-{hit['top']:.2f} tapped in the {'discount' if bias > 0 else 'premium'} half" if full else ""}

    for i in range(n):
        c = candles[i]
        hv = (c["h"] - c["l"]) >= 2 * atr[i]
        parsed_h[i] = c["l"] if hv else c["h"]
        parsed_l[i] = c["h"] if hv else c["l"]
        trailing["top"] = NAN if _isnan(trailing["top"]) else max(c["h"], trailing["top"])
        trailing["bottom"] = NAN if _isnan(trailing["bottom"]) else min(c["l"], trailing["bottom"])

        for k in range(len(live_fvg) - 1, -1, -1):
            g = live_fvg[k]
            if (g["dir"] == "LONG" and c["l"] < g["bottom"]) or (g["dir"] == "SHORT" and c["h"] > g["top"]):
                g["filledAt"] = i
                del live_fvg[k]

        structure(i, SWING_SIZE, legs["swing"], False, False)
        structure(i, INTERNAL_SIZE, legs["internal"], False, True)
        structure(i, EQUAL_SIZE, legs["equal"], True, False)
        display(i, True)
        display(i, False)
        mitigate(i, live["internal"])
        mitigate(i, live["swing"])
        for p in (internal_high, internal_low, swing_high, swing_low):
            p["prev"] = p["level"]

        if i >= 1:
            last_close, last_open = candles[i - 1]["c"], candles[i - 1]["o"]
            delta = (last_close - last_open) / (last_open * 100)
            cum_delta += abs(delta)
            if i >= 2:
                thr = cum_delta / i * 2
                h2, l2 = candles[i - 2]["h"], candles[i - 2]["l"]
                if c["l"] > h2 and last_close > h2 and delta > thr:
                    g = {"dir": "LONG", "top": c["l"], "bottom": h2, "i": i, "filledAt": None}
                    fvgs.append(g)
                    live_fvg.append(g)
                if c["h"] < l2 and last_close < l2 and -delta > thr:
                    g = {"dir": "SHORT", "top": c["h"], "bottom": l2, "i": i, "filledAt": None}
                    fvgs.append(g)
                    live_fvg.append(g)

        trail_top[i], trail_bottom[i] = trailing["top"], trailing["bottom"]
        swing_bias[i], internal_bias[i] = trend["swing"], trend["internal"]
        is_last = i == n - 1
        r = read(i, is_last)
        votes[i] = r["vote"]
        if is_last:
            last = r
    return {"events": events, "obs": obs, "fvgs": fvgs, "eqs": eqs, "trail_top": trail_top, "trail_bottom": trail_bottom,
            "swing_bias": swing_bias, "internal_bias": internal_bias, "votes": votes,
            "last": last or {"vote": 0, "reason": "No data", "bias": 0, "swing": 0, "ob": None, "eq": None, "zone": 0}}


def smc_signal(candles):
    """The SMC reading at the last candle: {vote, reason, bias, swing, ob, eq, zone}."""
    if len(candles) < 2:
        return {"vote": 0, "reason": "No data", "bias": 0, "swing": 0, "ob": None, "eq": None, "zone": 0}
    return build_smc(candles)["last"]


# ───────────── support and resistance (same rules as frontend/js/sr.js) ─────────────
def session_levels(candles, i):
    day = ist_day(candles[i]["ts"])
    start = i
    while start > 0 and ist_day(candles[start - 1]["ts"]) == day:
        start -= 1
    if start == 0:
        return None
    prev_day = ist_day(candles[start - 1]["ts"])
    hi, lo, q = float("-inf"), float("inf"), start - 1
    while q >= 0 and ist_day(candles[q]["ts"]) == prev_day:
        hi = max(hi, candles[q]["h"])
        lo = min(lo, candles[q]["l"])
        q -= 1
    return {"pdh": hi, "pdl": lo, "pdc": candles[start - 1]["c"], "start": start}


def avg_range(candles, i, n=14):
    s, k = 0.0, 0
    for q in range(max(0, i - n), i):
        s += candles[q]["h"] - candles[q]["l"]
        k += 1
    return s / k if k else 0


def sr_signal(candles, i, k=3):
    none = {"vote": 0, "kind": None, "reason": "No previous session to take levels from"}
    L = session_levels(candles, i)
    if not L:
        return none
    c = candles[i]
    rng = c["h"] - c["l"]
    atr_v = avg_range(candles, i)
    buf = 0.1 * atr_v
    out = {"vote": 0, "kind": None, "reason": "Inside the previous day's range, no level event"}
    if not (rng > 0) or not (atr_v > 0):
        return out

    def strong(direction):
        if direction > 0:
            return c["c"] > c["o"] and (c["c"] - c["l"]) / rng >= 0.6
        return c["c"] < c["o"] and (c["h"] - c["c"]) / rng >= 0.6

    brk = 0
    if c["c"] > L["pdh"] + buf and strong(1):
        for q in range(max(0, i - 3), i):
            if candles[q]["c"] <= L["pdh"]:
                brk = 1
                break
    elif c["c"] < L["pdl"] - buf and strong(-1):
        for q in range(max(0, i - 3), i):
            if candles[q]["c"] >= L["pdl"]:
                brk = -1
                break

    rtst = 0
    if not brk:
        frm = max(L["start"], i - 24)
        up_broke = down_broke = False
        for q in range(frm, i):
            if candles[q]["c"] > L["pdh"] + buf:
                up_broke = True
            if candles[q]["c"] < L["pdl"] - buf:
                down_broke = True
        if up_broke and not down_broke and c["l"] <= L["pdh"] + 0.15 * atr_v and c["c"] > L["pdh"] and c["c"] > c["o"]:
            rtst = 1
        elif down_broke and not up_broke and c["h"] >= L["pdl"] - 0.15 * atr_v and c["c"] < L["pdl"] and c["c"] < c["o"]:
            rtst = -1

    rev = 0
    pv = pivots(candles, i, k)
    res, sup = [L["pdh"]], [L["pdl"]]
    nh = nl = 0
    for q in range(len(pv) - 1, -1, -1):
        if not (nh < 2 or nl < 2):
            break
        if pv[q]["type"] == "H" and nh < 2:
            res.append(pv[q]["price"])
            nh += 1
        if pv[q]["type"] == "L" and nl < 2:
            sup.append(pv[q]["price"])
            nl += 1
    upper_wick = (c["h"] - max(c["o"], c["c"])) / rng
    lower_wick = (min(c["o"], c["c"]) - c["l"]) / rng
    for lv in res:
        if c["h"] > lv and c["c"] < lv and c["c"] < c["o"] and upper_wick >= 0.4:
            rev = -1
            break
    if not rev:
        for lv in sup:
            if c["l"] < lv and c["c"] > lv and c["c"] > c["o"] and lower_wick >= 0.4:
                rev = 1
                break

    signs = [x for x in (brk, rtst, rev) if x]
    if not signs:
        return out
    if any(x != signs[0] for x in signs):
        return {"vote": 0, "kind": None, "reason": "Level signals conflict on this bar, no call"}
    vote = signs[0]
    kind = "breakout" if brk else "retest" if rtst else "rejection"
    word = {"breakout": "Fresh breakout above the previous day high" if vote > 0 else "Fresh breakdown below the previous day low",
            "retest": "Break-and-retest: the previous day " + ("high held as support" if vote > 0 else "low held as resistance"),
            "rejection": "Rejection at " + ("support" if vote > 0 else "resistance") + ": a wick took the level and price closed back"}[kind]
    return {"vote": vote, "kind": kind, "reason": word}


# ───────────── the vote (same rules as strategies.js evaluate) ─────────────
# ───────────── the six-part setup (same as setup.js) ─────────────
LOOKBACK = 75


def ema_vwap_signal(candles, i):
    closes = [x["c"] for x in candles]
    e9 = ema(closes, 9)
    vw = vwap_ist(candles)[i]
    c = candles[i]["c"]
    if not i > 0 or vw != vw:
        return {"vote": 0, "reason": "Not enough data for EMA 9 / VWAP"}
    rising, falling = e9[i] > e9[i - 1], e9[i] < e9[i - 1]
    if c > vw and c > e9[i] and rising:
        return {"vote": 1, "reason": f"Price {c:.2f} above VWAP {vw:.2f} and a rising EMA 9 {e9[i]:.2f}"}
    if c < vw and c < e9[i] and falling:
        return {"vote": -1, "reason": f"Price {c:.2f} below VWAP {vw:.2f} and a falling EMA 9 {e9[i]:.2f}"}
    return {"vote": 0, "reason": f"Price {c:.2f}, VWAP {vw:.2f}, EMA 9 {e9[i]:.2f}: not lined up"}


def pohlc_signal(candles, i):
    L = session_levels(candles, i)
    if not L:
        return {"vote": 0, "reason": "No previous session in the data", "levels": None}
    P = (L["pdh"] + L["pdl"] + L["pdc"]) / 3
    c = candles[i]["c"]
    levels = {"pdh": L["pdh"], "pdl": L["pdl"], "pdc": L["pdc"], "pivot": P, "r1": 2 * P - L["pdl"], "s1": 2 * P - L["pdh"]}
    if c > P and c > L["pdc"]:
        return {"vote": 1, "levels": levels, "reason": f"Above the previous day's pivot {P:.2f} and close {L['pdc']:.2f}"}
    if c < P and c < L["pdc"]:
        return {"vote": -1, "levels": levels, "reason": f"Below the previous day's pivot {P:.2f} and close {L['pdc']:.2f}"}
    return {"vote": 0, "levels": levels, "reason": f"Between the previous day's pivot {P:.2f} and close {L['pdc']:.2f}"}


def last_swings(candles, i, k=3):
    pv = [p for p in pivots(candles, i, k) if p["idx"] >= i - LOOKBACK]
    lows = [p for p in pv if p["type"] == "L"][-2:]
    highs = [p for p in pv if p["type"] == "H"][-2:]
    return (lows if len(lows) == 2 else None), (highs if len(highs) == 2 else None)


def _line_at(a, b, x):
    return a["price"] + (b["price"] - a["price"]) / (b["idx"] - a["idx"]) * (x - a["idx"])


def _fresh_cross(candles, i, value_at, d):
    v = value_at(i)
    if (not candles[i]["c"] > v) if d > 0 else (not candles[i]["c"] < v):
        return False
    for q in range(max(0, i - 3), i):
        if (candles[q]["c"] <= value_at(q)) if d > 0 else (candles[q]["c"] >= value_at(q)):
            return True
    return False


def trendline_signal(candles, i, k=3):
    lows, highs = last_swings(candles, i, k)
    c = candles[i]["c"]
    sup = (lambda x, a=lows[0], b=lows[1]: _line_at(a, b, x)) if lows and lows[1]["price"] > lows[0]["price"] else None
    res = (lambda x, a=highs[0], b=highs[1]: _line_at(a, b, x)) if highs and highs[1]["price"] < highs[0]["price"] else None
    hh = bool(highs and highs[1]["price"] > highs[0]["price"])
    ll = bool(lows and lows[1]["price"] < lows[0]["price"])
    votes, why = [], ""
    if res and _fresh_cross(candles, i, res, 1):
        votes.append(1)
        why = f"Broke above the falling trend line ({res(i):.2f})"
    if sup and _fresh_cross(candles, i, sup, -1):
        votes.append(-1)
        why = f"Broke below the rising trend line ({sup(i):.2f})"
    if not votes:
        if sup and hh and c > sup(i) and not (res and c < res(i)):
            votes.append(1)
            why = f"Riding the rising trend line {sup(i):.2f} with higher highs"
        if res and ll and c < res(i) and not (sup and c > sup(i)):
            votes.append(-1)
            why = f"Under the falling trend line {res(i):.2f} with lower lows"
    out = {"support": sup(i) if sup else None, "resistance": res(i) if res else None}
    if not votes:
        return {"vote": 0, "reason": "No clear trend line" if (lows or highs) else "Not enough swing points for a trend line", **out}
    if any(v != votes[0] for v in votes):
        return {"vote": 0, "reason": "Trend lines conflict", **out}
    return {"vote": votes[0], "reason": why, **out}


def pattern_signal(candles, i, k=3):
    none = {"vote": 0, "kind": None, "reason": "No pattern completed on this candle"}
    if i < 20:
        return none
    c, p = candles[i], candles[i - 1]
    atr_v = avg_range(candles, i)
    rng = c["h"] - c["l"]
    if not atr_v > 0:
        return none
    found = []
    lows, highs = last_swings(candles, i, k)

    def flat(level):
        return lambda x: level

    if lows and abs(lows[1]["price"] - lows[0]["price"]) <= 0.5 * atr_v and lows[1]["idx"] - lows[0]["idx"] >= 5:
        neck = max(candles[q]["h"] for q in range(lows[0]["idx"], lows[1]["idx"] + 1))
        if _fresh_cross(candles, i, flat(neck), 1):
            found.append((1, "double bottom", f"Double bottom near {lows[1]['price']:.2f}: closed above the neckline {neck:.2f}"))
    if highs and abs(highs[1]["price"] - highs[0]["price"]) <= 0.5 * atr_v and highs[1]["idx"] - highs[0]["idx"] >= 5:
        neck = min(candles[q]["l"] for q in range(highs[0]["idx"], highs[1]["idx"] + 1))
        if _fresh_cross(candles, i, flat(neck), -1):
            found.append((-1, "double top", f"Double top near {highs[1]['price']:.2f}: closed below the neckline {neck:.2f}"))
    if highs and lows and abs(highs[1]["price"] - highs[0]["price"]) <= 0.3 * atr_v and lows[1]["price"] > lows[0]["price"]:
        top = max(highs[0]["price"], highs[1]["price"]) + 0.1 * atr_v
        if _fresh_cross(candles, i, flat(top), 1):
            found.append((1, "ascending triangle", f"Ascending triangle: broke the flat top {top:.2f}"))
    if highs and lows and abs(lows[1]["price"] - lows[0]["price"]) <= 0.3 * atr_v and highs[1]["price"] < highs[0]["price"]:
        bot = min(lows[0]["price"], lows[1]["price"]) - 0.1 * atr_v
        if _fresh_cross(candles, i, flat(bot), -1):
            found.append((-1, "descending triangle", f"Descending triangle: broke the flat bottom {bot:.2f}"))
    for ln in range(3, 9):
        s_, e = i - ln, i - ln - 1
        if e - 6 < 0:
            break
        ch = max(candles[q]["h"] for q in range(s_, i))
        cl = min(candles[q]["l"] for q in range(s_, i))
        pole_lo = min(candles[q]["l"] for q in range(e - 5, e + 1))
        pole_hi = max(candles[q]["h"] for q in range(e - 5, e + 1))
        up_pole, dn_pole = candles[e]["c"] - pole_lo, pole_hi - candles[e]["c"]
        if up_pole >= 2.5 * atr_v and ch - cl <= 0.5 * up_pole and cl >= candles[e]["c"] - 0.5 * up_pole and c["c"] > ch and p["c"] <= ch:
            found.append((1, "bull flag", f"Bull flag: a {up_pole:.2f} pole, then a close above the flag {ch:.2f}"))
            break
        if dn_pole >= 2.5 * atr_v and ch - cl <= 0.5 * dn_pole and ch <= candles[e]["c"] + 0.5 * dn_pole and c["c"] < cl and p["c"] >= cl:
            found.append((-1, "bear flag", f"Bear flag: a {dn_pole:.2f} pole, then a close below the flag {cl:.2f}"))
            break
    if rng > 0:
        L = session_levels(candles, i)
        sup, res = [], []
        if L:
            P = (L["pdh"] + L["pdl"] + L["pdc"]) / 3
            sup += [L["pdl"], 2 * P - L["pdh"]]
            res += [L["pdh"], 2 * P - L["pdl"]]
        if lows:
            sup += [lows[0]["price"], lows[1]["price"]]
        if highs:
            res += [highs[0]["price"], highs[1]["price"]]
        body = abs(c["c"] - c["o"])
        up = c["h"] - max(c["o"], c["c"])
        dn = min(c["o"], c["c"]) - c["l"]
        bull_eng = p["c"] < p["o"] and c["c"] > c["o"] and c["c"] >= p["o"] and c["o"] <= p["c"]
        bear_eng = p["c"] > p["o"] and c["c"] < c["o"] and c["c"] <= p["o"] and c["o"] >= p["c"]
        hammer = dn >= 2 * body and up <= body and c["c"] >= c["l"] + 2 * rng / 3
        star = up >= 2 * body and dn <= body and c["c"] <= c["l"] + rng / 3
        near_sup = next((x for x in sup if abs(c["l"] - x) <= 0.3 * atr_v), None)
        near_res = next((x for x in res if abs(c["h"] - x) <= 0.3 * atr_v), None)
        if (bull_eng or hammer) and near_sup is not None:
            found.append((1, "bullish engulfing at support" if bull_eng else "hammer at support", f"{'Bullish engulfing' if bull_eng else 'Hammer'} at support {near_sup:.2f}"))
        if (bear_eng or star) and near_res is not None:
            found.append((-1, "bearish engulfing at resistance" if bear_eng else "shooting star at resistance", f"{'Bearish engulfing' if bear_eng else 'Shooting star'} at resistance {near_res:.2f}"))
    if not found:
        return none
    if any(f[0] != found[0][0] for f in found):
        return {"vote": 0, "kind": None, "reason": "Patterns conflict: " + ", ".join(f[1] for f in found)}
    return {"vote": found[0][0], "kind": " + ".join(f[1] for f in found), "reason": "; ".join(f[2] for f in found)}


def checklist(votes):
    core = [v for v in votes if v["id"] in CORE_IDS]
    oth = [v for v in votes if v["id"] not in CORE_IDS]
    if core:
        if all(v["vote"] == 1 for v in core):
            d = 1
        elif all(v["vote"] == -1 for v in core):
            d = -1
        else:
            return {"dir": 0, "agree": 0, "why": " and ".join(NAMES[v["id"]] for v in core) + " do not point the same way"}
    else:
        s_ = sum(v["vote"] for v in oth)
        d = 1 if s_ > 0 else -1 if s_ < 0 else 0
        if not d:
            return {"dir": 0, "agree": 0, "why": "The parts do not lean either way"}
    need = min(CHECKLIST_MIN, len(oth))
    agree = sum(1 for v in oth if v["vote"] == d)
    against = [v for v in oth if v["vote"] == -d]
    if against:
        return {"dir": 0, "agree": 0, "why": ", ".join(NAMES[v["id"]] for v in against) + (" points" if len(against) == 1 else " point") + " the other way"}
    if agree < need:
        return {"dir": 0, "agree": 0, "why": f"Only {agree} of {len(oth)} confirming parts agree (need {need})"}
    return {"dir": d, "agree": len(core) + agree, "why": ""}


def evaluate(candles, intraday: bool = True, news_label: Optional[str] = None, swing_k: int = 3, disable=None, rule: str = "checklist", pcr: Optional[float] = None) -> dict:
    """The six-part setup, same as strategies.js. `disable`: ids switched off in Profile. `rule`: "checklist" (default), "all" or "score".
    `news_label` is accepted for compatibility and ignored: news no longer votes."""
    n = len(candles)
    if n < 60:
        return {"ok": False, "reason": f"Need at least 60 candles (have {n})", "votes": [], "call": "WAIT",
                "confidence": 0, "score": 0, "maxScore": 0}
    i = n - 1
    c = candles[i]
    price = c["c"]
    closes = [x["c"] for x in candles]
    rsi_v = rsi(closes, 14)[i]
    atr_v = atr(candles, 14)[i] or (c["h"] - c["l"]) or 1
    adx_v = adx(candles, 14)[i]
    votes = []
    off = set(disable or ())

    def add(id_, vote, reason):
        if id_ in off:
            return
        votes.append({"id": id_, "name": NAMES[id_], "weight": STRATEGIES[id_], "vote": vote, "reason": reason})

    if intraday:                                   # left out on daily+ candles (VWAP is intraday)
        e = ema_vwap_signal(candles, i)
        add("emavwap", e["vote"], e["reason"])

    if rsi_v >= 75:
        add("rsi", 0, f"RSI {rsi_v:.0f} is overbought, not chasing")
    elif rsi_v > 55:
        add("rsi", 1, f"RSI {rsi_v:.0f} shows bullish momentum")
    elif rsi_v <= 25:
        add("rsi", 0, f"RSI {rsi_v:.0f} is oversold, not chasing")
    elif rsi_v < 45:
        add("rsi", -1, f"RSI {rsi_v:.0f} shows bearish momentum")
    else:
        add("rsi", 0, f"RSI {rsi_v:.0f} is neutral")

    if intraday:                                   # left out on daily+ candles: previous-session levels are an intraday measure
        srr = sr_signal(candles, i, swing_k)
        add("sr", srr["vote"], srr["reason"])
        po = pohlc_signal(candles, i)
        add("pohlc", po["vote"], po["reason"])
    tl = trendline_signal(candles, i, swing_k)
    add("trendline", tl["vote"], tl["reason"])
    pt = pattern_signal(candles, i, swing_k)
    add("pattern", pt["vote"], pt["reason"])
    if pcr is not None and pcr == pcr and pcr > 0 and pcr != float("inf"):      # live option-chain PCR; left out when there is none
        pp = pcr_vote(pcr)
        add("pcr", pp["vote"], pp["reason"])

    score = sum(v["vote"] * v["weight"] for v in votes)
    max_score = sum(v["weight"] for v in votes)
    call, why, agreeing = "WAIT", "", 0
    if max_score <= 0:
        why = "No strategy is switched on"
    elif adx_v < MIN_ADX:
        why = f"ADX {adx_v:.0f} is below {MIN_ADX}: range-bound, no call"
    elif rule == "checklist":
        r = checklist(votes)
        if r["dir"]:
            call, agreeing = ("BUY CE" if r["dir"] > 0 else "BUY PE"), r["agree"]
        else:
            why = r["why"]
    elif rule == "all":
        voters = [v["vote"] for v in votes]
        if all(x == 1 for x in voters):
            call = "BUY CE"
        elif all(x == -1 for x in voters):
            call = "BUY PE"
        else:
            why = f"Not every switched-on part agrees ({sum(1 for x in voters if x == 1)} up, {sum(1 for x in voters if x == -1)} down, {sum(1 for x in voters if x == 0)} neutral)"
        agreeing = len(votes)
    elif score >= CALL_SCORE:
        call, agreeing = "BUY CE", sum(1 for v in votes if v["vote"] == 1)
    elif score <= -CALL_SCORE:
        call, agreeing = "BUY PE", sum(1 for v in votes if v["vote"] == -1)
    else:
        why = f"Votes are mixed (score {score:+d} of ±{max_score})"
    if max_score <= 0:
        confidence = 0
    elif call == "WAIT":
        confidence = _round(30 + 20 * abs(score) / max_score)
    else:
        confidence = min(95, _round(50 + 45 * agreeing / len(votes)))
    d = 1 if call == "BUY CE" else -1 if call == "BUY PE" else (1 if score >= 0 else -1)
    levels = {"entry": price, "sl": price - d * 1.5 * atr_v, "t1": price + d * 2 * atr_v, "t2": price + d * 3.5 * atr_v, "atr": atr_v}
    return {"ok": True, "call": call, "confidence": confidence, "score": score, "maxScore": max_score, "adx": adx_v,
            "rsi": rsi_v, "price": price, "atr": atr_v, "votes": votes, "levels": levels, "reason": why, "ts": c["ts"]}


def combine(primary: dict, confirm: Optional[dict]) -> dict:
    """Primary timeframe decides; the faster timeframe must not disagree."""
    if not primary or not primary.get("ok"):
        return {**(primary or {}), "call": "WAIT", "confidence": 0, "note": (primary or {}).get("reason") or "No data"}
    out = {**primary, "note": primary.get("reason") or ""}
    if not confirm or not confirm.get("ok") or primary["call"] == "WAIT":
        return out
    pc, cc = primary["call"], confirm["call"]
    if (pc == "BUY CE" and cc == "BUY PE") or (pc == "BUY PE" and cc == "BUY CE"):
        return {**out, "call": "WAIT", "confidence": 40,
                "note": f"{pc} on the slower chart is contradicted by {cc} on the faster chart"}
    if cc == pc:
        return {**out, "confidence": min(97, primary["confidence"] + 5), "note": "Both timeframes agree"}
    return out
