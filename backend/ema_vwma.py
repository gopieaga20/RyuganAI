"""EMA 9 + VWMA 20 (both on hlc3): a crossover, a retest of the 9 EMA, then a break of the retest candle. A CE below; a PE is the mirror image.

The rules as the user's chart examples read them:
1. Cross: a candle of today closes with the 9 EMA above the VWMA after it was not. The crossover candle must be green; when it is red, the candle just before
   it counts if that one was green and closed above the VWMA.
2. Retest: a later green candle dips to the 9 EMA (low at or under it) and closes above the crossover candle's open. A later one replaces it.
3. Entry: price goes above the retest candle's high, on any later candle. Bought at that high (at the open when it opens above it).
A close at or under the VWMA ends the setup: wait for the next crossover (a wick through it does not).
Stop: `buffer` below the crossover candle's low.
Exit: the close of a candle under the VWMA, else 15:15 (cpr_backtest.simulate).

The VWMA needs volume. Stocks and option contracts have their own ("v"). An index has none, so the current future's volume is attached as "fv"
(cpr_backtest.index_volume); candles without volume are left out of both lines.
"""
import datetime as dt

EMA_LEN, VWMA_LEN = 9, 20
DAYS = 5                       # sessions of candles the lines are computed over
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _day(c) -> dt.date:
    return dt.datetime.fromtimestamp(c["t"], _IST).date()


def volume(c) -> float:
    return (c["fv"] if "fv" in c else c.get("v")) or 0


def lines(candles: list) -> tuple:
    """(the candles that have volume, their 9 EMA, their 20 VWMA)."""
    bars = [c for c in candles if volume(c) > 0]
    src = [(c["h"] + c["l"] + c["c"]) / 3 for c in bars]
    ema, vwma, k = [], [], 2 / (EMA_LEN + 1)
    for i, x in enumerate(src):
        ema.append(x if not ema else ema[-1] + k * (x - ema[-1]))
        span = range(max(0, i - VWMA_LEN + 1), i + 1)
        vwma.append(sum(src[j] * volume(bars[j]) for j in span) / sum(volume(bars[j]) for j in span))
    return bars, ema, vwma


def signals(candles: list, buffer: float = 10.0) -> list:
    """The entries of the last session in `candles` (earlier sessions only warm up the lines), oldest first: {t (the candle before the entry candle), dir,
    close and fill (the entry price), rule_stop, breakout_t (the crossover candle), retest_t}."""
    bars, ema, vw = lines(candles)
    if not bars or _day(bars[-1]) != _day(candles[-1]):
        return []
    first = next(i for i, c in enumerate(bars) if _day(c) == _day(bars[-1]))
    out = []
    for d in (1, -1):
        setup = None
        for i in range(first + 1, len(bars)):
            c = bars[i]
            if d * (ema[i] - vw[i]) > 0 and d * (ema[i - 1] - vw[i - 1]) <= 0:
                x = c
                if d * (c["c"] - c["o"]) <= 0:                                  # wrong colour: the candle that broke through just before
                    x = bars[i - 1]
                    if not (d * (x["c"] - x["o"]) > 0 and d * (x["c"] - vw[i - 1]) > 0):
                        x = None
                setup = {"cross": x, "retest": None} if x else None
                continue
            if not setup:
                continue
            cross, retest = setup["cross"], setup["retest"]
            if retest is not None:
                level = retest["h"] if d > 0 else retest["l"]
                if d * ((c["h"] if d > 0 else c["l"]) - level) > 0:
                    fill = c["o"] if d * (c["o"] - level) > 0 else level
                    stop = cross["l"] - buffer if d > 0 else cross["h"] + buffer
                    if d * (fill - stop) > 0:
                        out.append({"t": bars[i - 1]["t"], "dir": d, "close": fill, "fill": fill, "rule_stop": stop, "breakout_t": cross["t"], "retest_t": retest["t"]})
                    setup = None
                    continue
            if d * (c["c"] - vw[i]) <= 0:                                       # closed through the VWMA
                setup = None
            elif d * ((c["l"] if d > 0 else c["h"]) - ema[i]) <= 0 and d * (c["c"] - c["o"]) > 0 and d * (c["c"] - cross["o"]) > 0:
                setup["retest"] = c
    return sorted(out, key=lambda s: s["t"])
