"""Order block + fair value gap + liquidity: a reversal after stops are taken. This app's own rules (a CE below; a PE is the mirror image).

1. Liquidity: the previous session's high / low and the swing highs / lows (not exceeded by SWING candles each side) that price has not yet traded through.
2. Sweep: a candle of today trades below such a low and closes back above it. With `gap_open`, a day that opens below the previous session's low also counts:
   the first candle to close back above that low is the sweep, and its low is the day's low until then.
3. Displacement: within `wait` candles a green candle leaves a fair value gap (the low of the candle after it is `gap` or more above the high of the candle
   before it). With `mss`, that third candle must also close above the last swing high made before the sweep (a market structure shift).
4. Order block: the last red candle before the displacement candle.
5. Entry: within `wait` candles of the gap, a green candle that dips into the gap or the order block (`entry`: fvg | ob | either) and closes above that zone's
   bottom. The trade is taken at the next candle's open.
A close below the sweep's low ends the setup. Stop: `buffer` below the sweep's low. Target: the nearest untouched liquidity above that is at least the risk away,
else `rr` times the risk. With `vwap_side` a CE also needs the close above the session VWAP.
"""
import datetime as dt

SWING = 3                      # candles each side that make a swing high / low
DAYS = 3                       # sessions of candles the liquidity is read from (the same in the backtest and live)
ENTRIES = ("fvg", "ob", "either")
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _day(c) -> dt.date:
    return dt.datetime.fromtimestamp(c["t"], _IST).date()


def _mirror(c) -> dict:
    """A candle upside down, so one set of rules serves the PE."""
    return {**c, "o": -c["o"], "h": -c["l"], "l": -c["h"], "c": -c["c"]}


def _long(bars: list, first: int, entry: str, gap: float, wait: int, mss: bool, gap_open: bool = False, zones: list = None) -> list:
    """Bullish setups of bars[first:] as {i, extreme, pool (untouched highs then)}. `zones` collects what a chart draws: each sweep, order block and gap."""
    lows, highs = [], []                                 # untouched liquidity
    last_high = None                                     # the latest confirmed swing high
    prev_hi = prev_lo = None
    setup, out = None, []
    gapped = day_low = None                              # gap_open: the previous low today opened under, not yet closed back above
    for i, c in enumerate(bars):
        if i and _day(c) != _day(bars[i - 1]):           # a new session: yesterday's ends are liquidity
            day = [x for x in bars[:i] if _day(x) == _day(bars[i - 1])]
            prev_hi, prev_lo = max(x["h"] for x in day), min(x["l"] for x in day)
            if not any(x > prev_hi for x in highs):
                highs.append(prev_hi)
            lows.append(prev_lo)
            setup = None
            gapped, day_low = (prev_lo, c["l"]) if gap_open and c["o"] < prev_lo else (None, None)
        if setup:                                        # its boxes reach the candle that ends it (or the entry)
            for z in setup.get("boxes", ()):
                z["to"] = c["t"]
        back = None                                      # a gap open taken back by this candle: the day's low so far
        if gapped is not None:
            day_low = min(day_low, c["l"])
            if c["c"] > gapped:
                back, gapped = day_low, None
        swept = [x for x in lows if c["l"] < x]
        reclaimed = [x for x in swept if c["c"] > x]
        lows = [x for x in lows if x not in swept]
        highs = [x for x in highs if c["h"] <= x]

        if setup and c["c"] < setup["extreme"]:
            setup = None                                 # the sweep's low did not hold
        if setup:
            setup["extreme"] = min(setup["extreme"], c["l"])
        if (reclaimed or back is not None) and i >= first:
            setup = {"at": i, "extreme": c["l"] if back is None else back, "break": last_high if last_high is not None else c["h"], "fvg": None}
            if zones is not None:
                zones.append({"kind": "sweep", "t": c["t"]})
        elif setup and setup["fvg"] is None:
            if i - setup["at"] > wait:
                setup = None
            elif i - 2 >= setup["at"]:
                a, b = bars[i - 2], bars[i - 1]
                if c["l"] - a["h"] >= gap and c["l"] > a["h"] and b["c"] > b["o"] and (not mss or c["c"] > setup["break"]):
                    ob = next((x for x in reversed(bars[max(first, setup["at"] - SWING): i - 1]) if x["c"] < x["o"]), None)
                    setup.update(fvg=(c["l"], a["h"]), ob=(ob["h"], ob["l"]) if ob else None, armed=i)
                    if zones is not None:
                        setup["boxes"] = [{"kind": "fvg", "from": a["t"], "to": c["t"], "top": c["l"], "bottom": a["h"]}]
                        if ob:
                            setup["boxes"].append({"kind": "ob", "from": ob["t"], "to": c["t"], "top": ob["h"], "bottom": ob["l"]})
                        zones.extend(setup["boxes"])
        elif setup:
            if i - setup["armed"] > wait:
                setup = None
            else:
                zones = [z for key, z in (("fvg", setup["fvg"]), ("ob", setup["ob"])) if z and entry in (key, "either")]
                if c["c"] > c["o"] and any(c["l"] <= top and c["c"] > bottom for top, bottom in zones):
                    out.append({"i": i, "extreme": setup["extreme"], "pool": list(highs)})
                    setup = None

        j = i - SWING                                    # the swing confirmed by this candle
        if j >= SWING:
            around = bars[j - SWING: j] + bars[j + 1: i + 1]
            p = bars[j]
            if p["h"] > max(x["h"] for x in around):
                last_high = p["h"]
                if all(x["h"] <= p["h"] for x in bars[j + 1: i + 1]):
                    highs.append(p["h"])
            if p["l"] < min(x["l"] for x in around):
                lows.append(p["l"])
    return out


def signals(candles: list, vwap: list, entry: str = "either", gap: float = 0.0, buffer: float = 0.0, wait: int = 12, mss: bool = True,
            vwap_side: bool = False, rr: float = 2.0, gap_open: bool = False, zones: list = None) -> list:
    """The signals of the last session in `candles` (earlier sessions only give the liquidity), oldest first: {t, dir, close, vwap, rule_stop, rule_target}.
    `vwap`: that session's running VWAP, one value for each of its candles. `zones` (a list to fill): every setup's sweep {kind, dir, t} and its fair value
    gap and order block {kind, dir, from, to, top, bottom} in real prices, also of the setups that gave no signal."""
    if not candles:
        return []
    day = _day(candles[-1])
    first = next(i for i, c in enumerate(candles) if _day(c) == day)
    out = []
    for d in (1, -1):
        bars = candles if d > 0 else [_mirror(c) for c in candles]
        found = None if zones is None else []
        for s in _long(bars, first, entry, gap, wait, mss, gap_open, found):
            c, v = candles[s["i"]], vwap[s["i"] - first]
            if vwap_side and d * (c["c"] - v) <= 0:
                continue
            stop = d * s["extreme"] - d * buffer
            risk = d * (c["c"] - stop)
            if risk <= 0:
                continue
            ahead = [d * x for x in s["pool"] if x - d * c["c"] >= risk]          # pool is in the mirrored prices for a PE
            target = (min(ahead) if d > 0 else max(ahead)) if ahead else c["c"] + d * rr * risk
            out.append({"t": c["t"], "dir": d, "close": c["c"], "vwap": v, "rule_stop": stop, "rule_target": target})
        for z in found or ():
            if z["kind"] != "sweep" and d < 0:                                # back from the mirrored prices
                z["top"], z["bottom"] = -z["bottom"], -z["top"]
            zones.append({**z, "dir": d})
    return sorted(out, key=lambda x: x["t"])
