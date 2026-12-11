"""EMA 9/21: a crossover, a retest of the 9 EMA, then a break of the retest candle on the next candle. A CE below; a PE is the mirror image.

1. Cross: a candle of today closes with the 9 EMA above the 21 EMA after it was not, and that candle is green.
2. Retest: a later candle dips to the 9 EMA (low at or under it) while staying above the 21 EMA, is green and closes above the 9 EMA. A touch of the 21 EMA,
   or the 9 EMA closing back under it, ends the setup.
3. Entry: the very next candle trades above the retest candle's high. Bought at that high (at the open when it opens above it). When it does not, the setup
   waits for another retest candle.
Stop: `buffer` below that retest candle's low.
The exit (target) is picked in the backtest: the next crossover, fixed points, or a rejection at support / resistance (cpr_backtest.simulate).
"""
import datetime as dt

FAST, SLOW = 9, 21
DAYS = 5                       # sessions of candles the EMAs are computed over (the same in the backtest and live)
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _day(c) -> dt.date:
    return dt.datetime.fromtimestamp(c["t"], _IST).date()


def ema(values: list, n: int) -> list:
    out, k = [], 2 / (n + 1)
    for v in values:
        out.append(v if not out else out[-1] + k * (v - out[-1]))
    return out


def _lines(candles: list) -> tuple:
    closes = [c["c"] for c in candles]
    return ema(closes, FAST), ema(closes, SLOW)


def crosses(candles: list) -> dict:
    """{candle time: +1 (9 EMA crossed above the 21) | -1 (below)} of the last session in `candles`."""
    if not candles:
        return {}
    fast, slow = _lines(candles)
    day, out = _day(candles[-1]), {}
    for i in range(1, len(candles)):
        if _day(candles[i]) != day:
            continue
        for d in (1, -1):
            if d * (fast[i] - slow[i]) > 0 and d * (fast[i - 1] - slow[i - 1]) <= 0:
                out[candles[i]["t"]] = d
    return out


def signals(candles: list, buffer: float = 0.0) -> list:
    """The entries of the last session in `candles` (earlier sessions only warm up the EMAs), oldest first: {t (the candle before the entry candle), dir,
    close and fill (the entry price), rule_stop, breakout_t (the crossover candle)}; t is the retest candle."""
    if not candles:
        return []
    fast, slow = _lines(candles)
    found = crosses(candles)
    out, setup = [], None
    first = next(i for i, c in enumerate(candles) if _day(c) == _day(candles[-1]))
    for i in range(first, len(candles)):
        c = candles[i]
        if c["t"] in found:                                     # a new crossover replaces whatever was waiting
            d = found[c["t"]]
            setup = {"dir": d, "t": c["t"], "retest": None} if d * (c["c"] - c["o"]) > 0 else None       # green for a CE, red for a PE
            continue
        if not setup:
            continue
        d, retest = setup["dir"], setup["retest"]
        if retest is not None:                                  # this is the candle after the retest: its break is the entry
            level, stop = (retest["h"], retest["l"] - buffer) if d > 0 else (retest["l"], retest["h"] + buffer)
            if d * ((c["h"] if d > 0 else c["l"]) - level) > 0:
                fill = c["o"] if d * (c["o"] - level) > 0 else level
                if d * (fill - stop) > 0:
                    out.append({"t": retest["t"], "dir": d, "close": fill, "fill": fill, "rule_stop": stop, "breakout_t": setup["t"]})
                setup = None
                continue
            setup["retest"] = None
        near = c["l"] if d > 0 else c["h"]                      # the side toward the EMAs
        if d * (near - slow[i]) <= 0 or d * (fast[i] - slow[i]) <= 0:      # the 21 EMA was touched
            setup = None
        elif d * (near - fast[i]) <= 0 and d * (c["c"] - c["o"]) > 0 and d * (c["c"] - fast[i]) > 0:       # retest: the 9 EMA, then closed back
            setup["retest"] = c
    return out
