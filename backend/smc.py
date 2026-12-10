"""Smart Money Concepts + VWAP: entries from the internal market structure of a symbol's candles, taken only on the VWAP's side.

The structure and order-block logic is ported from "Smart Money Concepts [LuxAlgo]" (c) LuxAlgo, licensed CC BY-NC-SA 4.0
(https://creativecommons.org/licenses/by-nc-sa/4.0/): non-commercial use only, with attribution, and changes shared under the same licence. This file is under that
licence. The script is an indicator; the entry, stop and VWAP rules here are this app's own. Its other drawings (equal highs / lows, fair value gaps, premium /
discount zones, higher-timeframe levels) are not ported.

Structure (as the script): a pivot high / low is a bar not exceeded by the next `size` bars (50: swing, 5: internal). A close crossing the last internal pivot high
is a bullish break: CHoCH when the internal trend was down, BOS otherwise (mirrored for a low). Its order block is the candle with the lowest low (bullish) / highest
high (bearish) from the pivot to the break, very wide candles (2 x ATR) not counting; it is gone once price trades beyond its far side.

Entries (`entry`): "choch" = a CHoCH; "all" = a CHoCH or a BOS; "ob" = a candle that dips into a live order block of the trend and closes back out, in the trade's
colour (once per block). A CE needs the close above the session VWAP, a PE below. Stop: `buffer` beyond the order block (its low for a CE), else beyond the last
internal pivot; no trade when neither is on the right side of the close. The target comes from the backtest settings (2 x the risk by default).
"""
import datetime as dt

SWING, INTERNAL = 50, 5        # bars that confirm a swing / internal pivot (the script's defaults)
DAYS = 5                       # sessions of candles the structure is read from (the same in the backtest and live)
ENTRIES = ("choch", "all", "ob")
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def structure(candles: list) -> tuple:
    """(breaks, blocks): every internal structure break {i, dir, tag, ob (top, bottom) | None, pivot} and every order block {born, dir, top, bottom, gone}
    (gone: the index of the candle that traded through it, else None). Each uses only candles up to its own."""
    o_high, o_low = [], []                           # highs / lows with the very wide candles swapped, as the script's order-block filter
    leg = {SWING: 0, INTERNAL: 0}                    # 0: bearish leg, 1: bullish leg
    piv = {(s, side): None for s in (SWING, INTERNAL) for side in (1, -1)}      # side 1: pivot high, -1: pivot low; {level, i, crossed}
    prev_level = {1: None, -1: None}
    trend, atr, breaks, blocks = 0, 0.0, [], []
    for i, c in enumerate(candles):
        tr = c["h"] - c["l"] if not i else max(c["h"] - c["l"], abs(c["h"] - candles[i - 1]["c"]), abs(c["l"] - candles[i - 1]["c"]))
        atr += (tr - atr) / min(i + 1, 200)
        wide = c["h"] - c["l"] >= 2 * atr
        o_high.append(c["l"] if wide else c["h"])
        o_low.append(c["h"] if wide else c["l"])
        for size in (SWING, INTERNAL):
            if i < size:
                continue
            p, after = candles[i - size], candles[i - size + 1: i + 1]
            now = 0 if p["h"] > max(x["h"] for x in after) else 1 if p["l"] < min(x["l"] for x in after) else leg[size]
            if now != leg[size]:
                side = -1 if now == 1 else 1
                piv[(size, side)] = {"level": p["l"] if side < 0 else p["h"], "i": i - size, "crossed": False}
                leg[size] = now
        for d in (1, -1):
            p, swing = piv[(INTERNAL, d)], piv[(SWING, d)]
            level = p["level"] if p else None
            before = prev_level[d] if prev_level[d] is not None else level
            prev_level[d] = level
            if not p or p["crossed"] or not i or (swing and swing["level"] == level):
                continue
            if not (d * (c["c"] - level) > 0 and d * (candles[i - 1]["c"] - before) <= 0):
                continue
            tag = "CHoCH" if trend == -d else "BOS"
            p["crossed"], trend = True, d
            span, ob = range(p["i"], i), None
            if span:
                j = min(span, key=lambda n: o_low[n]) if d > 0 else max(span, key=lambda n: o_high[n])
                ob = (max(o_high[j], o_low[j]), min(o_high[j], o_low[j]))
                blocks.append({"born": i, "dir": d, "top": ob[0], "bottom": ob[1], "gone": None})
            last = piv[(INTERNAL, -d)]
            breaks.append({"i": i, "dir": d, "tag": tag, "ob": ob, "pivot": last["level"] if last else None})
        for b in blocks:
            if b["gone"] is None and (c["l"] < b["bottom"] if b["dir"] > 0 else c["h"] > b["top"]):
                b["gone"] = i
    return breaks, blocks


def signals(candles: list, vwap: list, entry: str = "choch", buffer: float = 0.0) -> list:
    """The signals of the last session in `candles` (earlier sessions only build the structure), oldest first: {t, dir, close, vwap, rule_stop}.
    `vwap`: that session's running VWAP, one value for each of its candles."""
    if not candles:
        return []
    day = dt.datetime.fromtimestamp(candles[-1]["t"], _IST).date()
    first = next(i for i, c in enumerate(candles) if dt.datetime.fromtimestamp(c["t"], _IST).date() == day)
    breaks, blocks = structure(candles)
    out = []

    def add(i, d, stops):
        c, v = candles[i], vwap[i - first]
        if d * (c["c"] - v) <= 0:                                                 # not on the VWAP's side
            return False
        stop = next((x - d * buffer for x in stops if x is not None and d * (c["c"] - x) > 0), None)
        if stop is None:
            return False
        out.append({"t": c["t"], "dir": d, "close": c["c"], "vwap": v, "rule_stop": stop})
        return True

    if entry != "ob":
        for b in breaks:
            if b["i"] >= first and (entry == "all" or b["tag"] == "CHoCH"):
                add(b["i"], b["dir"], [b["ob"] and b["ob"][1 if b["dir"] > 0 else 0], b["pivot"]])
        return out
    used, trend, k = set(), 0, 0
    for i, c in enumerate(candles):
        while k < len(breaks) and breaks[k]["i"] <= i:
            trend, k = breaks[k]["dir"], k + 1
        for n in range(len(blocks) - 1, -1, -1):                                  # the newest block first
            b, d = blocks[n], blocks[n]["dir"]
            if n in used or d != trend or b["born"] >= i or (b["gone"] is not None and b["gone"] <= i):
                continue
            near, far = (b["top"], b["bottom"]) if d > 0 else (b["bottom"], b["top"])
            touched = c["l"] <= near if d > 0 else c["h"] >= near
            if not (touched and d * (c["c"] - near) > 0 and d * (c["c"] - c["o"]) > 0):
                continue
            used.add(n)                                                           # a block is traded once, whether or not VWAP lets it
            if i >= first and add(i, d, [far]):
                break
    return out
