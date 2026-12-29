"""S8, Chandelier Exit trend flip (key r_ce). Our own code for the well-known Chandelier Exit.

Bands   long band = highest close of the last `ce_atr` candles - ce_mult x ATR; short band = lowest close + ce_mult x ATR (or the high / low instead of the
        close). They run on across days, like a chart does.
Trend   turns up when a candle closes above the previous candle's short band, down when one closes below the previous long band.
Signal  the candle on which the trend turns (CE up, PE down), if the filters agree. In at the next candle's open.
Stop    ce_stop: "atr" (ce_sl x ATR from the entry), "line" (the band on the trade's side, only ever moving with the trade) or "both" (the ATR stop until the
        band is closer). On a touch. A fixed-points stop replaces it.
Targets 1 to 3, in multiples of the risk actually taken (R); ce_book says how much is sold where.
Exit    stop, targets, the trend turning the other way (even when a filter refuses the new trade), 15:15.
W / M   ce_wm: after the signal, wait until a W (CE) or M (PE) is finished: a candle closes beyond its middle peak (dip). One that broke at most ce_wm_recent
        candles before the signal counts, and the entry is then at once. Given up when the trend turns or the day ends.
Confirm ce_conf: the entry candle must close beyond the entry point with at least ce_conf_pct % of its body beyond it. The entry point (ce_conf_at): "line", the
        line the signal broke (the band, or the middle of the W / M; the signal candle itself can do it), or "close", the signal candle's close (a later
        candle must do it). The first such candle within ce_conf_wait candles is taken; given up when the trend turns.
Near    ce_near: no entry on a signal candle that closes less than ce_near_atr ATR beyond the band the price has to leave (PE: the long band, green; CE: the short
        band, red). The entry then waits, at most ce_near_wait candles, for a red (CE: green) candle that closes beyond the band: by that same distance
        (ce_near_by "clear") or by anything ("close"). Given up when the trend turns.
Wide    ce_wide: no entry when the last ce_atr closes span more than this many ATR (the two bands nearly touch there, so the trend flips to and fro).
Filters ADX at least ce_adx_min; price on the right side of a higher timeframe's EMA, of its last finished candle; the close smoothed (Kalman or LLAMA)."""
import datetime as dt

import doc_strategies as ds

KEY = "r_ce"
OPEN = 9 * 60 + 15
FLIP = "Trend flip"
BOOK = {"half": ((1, 0.5), (2, 0.5)), "thirds": ((1, 1 / 3), (2, 1 / 3), (3, 1 / 3)), "tp1": ((1, 1.0),), "tp2": ((2, 1.0),), "tp3": ((3, 1.0),), "none": ()}


def rma(values: list, n: int) -> list:
    """Wilder's average: None until n values are there, then started from their simple average."""
    out, cur, seed = [], None, []
    for v in values:
        if v is None:
            out.append(None)
            continue
        if cur is None:
            seed.append(v)
            cur = sum(seed) / n if len(seed) == n else None
        else:
            cur += (v - cur) / n
        out.append(cur)
    return out


def ema(values: list, n: int) -> list:
    out, cur, seed = [], None, []
    for v in values:
        if cur is None:
            seed.append(v)
            cur = sum(seed) / n if len(seed) == n else None
        else:
            cur += (v - cur) * 2 / (n + 1)
        out.append(cur)
    return out


def atr(cs: list, n: int) -> list:
    return rma([c["h"] - c["l"] if not i else max(c["h"], cs[i - 1]["c"]) - min(c["l"], cs[i - 1]["c"]) for i, c in enumerate(cs)], n)


def adx(cs: list, n: int) -> list:
    plus, minus = [None], [None]
    for a, b in zip(cs, cs[1:]):
        up, down = b["h"] - a["h"], a["l"] - b["l"]
        plus.append(up if up > down and up > 0 else 0.0)
        minus.append(down if down > up and down > 0 else 0.0)
    dx = []
    for t, p, m in zip(rma([None] + [max(b["h"], a["c"]) - min(b["l"], a["c"]) for a, b in zip(cs, cs[1:])], n), rma(plus, n), rma(minus, n)):
        dx.append(None if t is None else 100 * abs(p - m) / (p + m) if t and p + m else 0.0)
    return rma(dx, n)


def smooth(closes: list, kind: str, n: int) -> list:
    """The close as the bands see it: as it is, or through a Kalman filter or a LLAMA (moving average led by the slope); None while a filter warms up."""
    if kind == "kalman":
        out, est, err = [], closes[0] if closes else None, 1.0
        for x in closes:
            guess = err + 1 / n
            gain = guess / (guess + 1)
            est += gain * (x - est)
            err = (1 - gain) * guess
            out.append(est)
        return out
    if kind == "llama":
        return [None if i < n else sum(closes[i - n + 1: i + 1]) / n + (x - closes[i - n]) / n * (n / 2) for i, x in enumerate(closes)]
    return closes


def _bucket(t: int, minutes: int) -> tuple:
    at = dt.datetime.fromtimestamp(t, ds._IST)
    return at.date(), (at.hour * 60 + at.minute - OPEN) // minutes


def htf_ema(cs: list, history: list, minutes: int, n: int) -> list:
    """For each candle: the EMA of the higher timeframe's closes up to its last FINISHED candle, None without n of them. history: older candles of any timeframe."""
    first = cs[0]["t"] if cs else 0
    keys, closes, where = [], [], []
    for c in [x for x in history if x["t"] < first] + cs:
        k = _bucket(c["t"], minutes)
        if keys and keys[-1] == k:
            closes[-1] = c["c"]
        else:
            keys.append(k)
            closes.append(c["c"])
        where.append(len(keys) - 1)
    line = ema(closes, n)
    return [line[k - 1] if k else None for k in where[len(where) - len(cs):]]


def history_days(cfg, tf: int) -> int:
    """Calendar days of candles needed BEFORE the first day tested, so the lines have settled."""
    per_day = -(-375 // tf)
    need = 6 * max(cfg.ce_atr, cfg.ce_adx_len if cfg.ce_adx else 0, cfg.ce_filter_len if cfg.ce_filter != "none" else 0) / per_day
    if cfg.ce_htf:
        need = max(need, 1.3 * cfg.ce_htf_len / -(-375 // min(cfg.ce_htf_tf, 375)))
    return min(400, int(need * 1.5) + 7)                                  # weekends and holidays


SIDE, APART, SPAN = 2, 4, 40            # W / M: candles each side of a low, least and most candles between the two lows


def breaks(cs: list, atrs: list, cfg) -> list:
    """Per candle {side: middle peak (dip)} of each W (side 1) / M (-1) whose middle this candle is the first to close beyond. The two lows (highs) are at most ce_wm_tol ATR
    apart in price and the peak at least ce_wm_height ATR above them. A low counts only once SIDE candles after it have closed."""
    out = [{} for _ in cs]
    for d in (1, -1):
        low, high = ([c["l"] for c in cs], [c["h"] for c in cs]) if d > 0 else ([-c["h"] for c in cs], [-c["l"] for c in cs])
        close, lows, waiting = [d * c["c"] for c in cs], [], []        # waiting: (second low, peak, lowest price)
        for i in range(2 * SIDE, len(cs)):
            m, a = i - SIDE, atrs[i]
            if a is None:
                continue
            if low[m] == min(low[m - SIDE: i + 1]) and (not lows or m - lows[-1] >= SIDE):
                for f in reversed(lows[-4:]):
                    if m - f > SPAN:
                        break
                    if m - f < APART:
                        continue
                    peak, floor = max(high[f + 1: m]), min(low[f], low[m])
                    if abs(low[m] - low[f]) <= cfg.ce_wm_tol * a and peak - max(low[m], low[f]) >= cfg.ce_wm_height * a and min(low[f: m + 1]) >= floor and max(close[m: i]) <= peak:
                        waiting.append((m, peak, floor))
                        break
                lows.append(m)
            keep = []
            for w in waiting:
                if i - w[0] > cfg.ce_wm_wait:
                    continue
                if close[i] > w[1]:
                    out[i][d] = d * max(w[1], d * out[i].get(d, d * w[1]))        # two at once: the farther one
                elif close[i] >= w[2]:
                    keep.append(w)
            waiting = keep
    return out


def states(cs: list, cfg) -> list:
    """Per candle {long, short, dir, turn, ok, atr}: the two bands, the trend, whether it turned on this candle and whether the filters let that be a trade.
    A candle's "he" (cpr_backtest.settle) is the higher timeframe's EMA; without it the EMA is worked out from these candles alone."""
    n, a = cfg.ce_atr, atr(cs, cfg.ce_atr)
    src = smooth([c["c"] for c in cs], cfg.ce_filter, cfg.ce_filter_len)
    highs, lows = (src, src) if cfg.ce_close else ([c["h"] for c in cs], [c["l"] for c in cs])
    strength = adx(cs, cfg.ce_adx_len) if cfg.ce_adx else None
    trend = None
    if cfg.ce_htf and cs:
        trend = [c["he"] for c in cs] if "he" in cs[0] else htf_ema(cs, [], cfg.ce_htf_tf, cfg.ce_htf_len)
    broke = breaks(cs, a, cfg) if cfg.ce_wm else None
    out, side = [], 0
    for i, c in enumerate(cs):
        window = highs[max(0, i - n + 1): i + 1], lows[max(0, i - n + 1): i + 1]
        ready = i >= n - 1 and a[i] is not None and None not in window[0]
        up, down = (max(window[0]) - cfg.ce_mult * a[i], min(window[1]) + cfg.ce_mult * a[i]) if ready else (None, None)
        before, was = out[-1] if out else None, side
        if before and before["short"] is not None:
            side = 1 if c["c"] > before["short"] else -1 if c["c"] < before["long"] else side
        ok = strength is None or (strength[i] is not None and strength[i] >= cfg.ce_adx_min)
        if trend is not None:
            ok = ok and trend[i] is not None and side * (c["c"] - trend[i]) > 0
        if cfg.ce_wide and a[i]:
            closes = [x["c"] for x in cs[max(0, i - n + 1): i + 1]]
            ok = ok and max(closes) - min(closes) <= cfg.ce_wide * a[i]
        turn = bool(was) and side != was
        out.append({"long": up, "short": down, "dir": side, "turn": turn, "ok": ok, "atr": a[i], "level": before["short" if side > 0 else "long"] if turn else None})
        if broke:                                                          # a W / M broke here, or (for a turn on this candle) a few candles ago
            if side in broke[i] and not turn:
                out[-1]["level"] = broke[i][side]
            out[-1].update(broke=side in broke[i], lately=any(side in x for x in broke[max(0, i - cfg.ce_wm_recent): i + 1]))
    return out


def plan(entry: float, risk: float, d: int, cfg, scale: float = 1.0) -> list:
    """[(price, share)] nearest first; [] = no target."""
    if cfg.target_mode == "points":
        return [(entry + d * cfg.target_pts * scale, 1.0)]
    r = {1: cfg.ce_tp1, 2: cfg.ce_tp2, 3: cfg.ce_tp3}
    return [(entry + d * r[k] * risk, share) for k, share in BOOK[cfg.ce_book]]


def levels(entry: float, move: float, targets: list, cfg) -> list:
    """What the charts draw: [{name, price, book}]. book: False = only a guide, the trade does not exit there. move: 1R, signed in the trade's direction."""
    if cfg.target_mode == "points":
        return [{"name": "TP1", "price": round(targets[0][0], 2), "book": True}]
    used = {k for k, _ in BOOK[cfg.ce_book]}
    return [{"name": f"TP{k}", "price": round(entry + r * move, 2), "book": k in used} for k, r in ((1, cfg.ce_tp1), (2, cfg.ce_tp2), (3, cfg.ce_tp3))]


def walk(today: list, st: list, n: int, d: int, stop: float, targets: list, follow: bool, cfg) -> dict:
    """One trade from the open of candle n. st: the states of today's candles."""
    entry, first, cur = today[n]["o"], stop, stop
    left, banked, parts, out = 1.0, 0.0, [], None
    for j in range(n, len(today)):
        c = today[j]
        if ds._minute(c) >= ds.EXIT_MIN:
            late = ds._minute(c) > ds.EXIT_MIN and j > n
            out = (today[j - 1]["c"], today[j - 1], "15:15") if late else (c["o"], c, "15:15")
            break
        if d * ((c["l"] if d > 0 else c["h"]) - cur) <= 0:                 # the stop first, when one candle touches both
            why = "SL" if cur == first else "Stop at entry" if cur == entry else "Trail stop"
            out = (c["o"] if d * (c["o"] - cur) <= 0 else cur, c, why)
            break
        while len(parts) < len(targets) and d * ((c["h"] if d > 0 else c["l"]) - targets[len(parts)][0]) >= 0:
            price, share = targets[len(parts)]
            price = c["o"] if d * (c["o"] - price) >= 0 else price         # opened past it
            parts.append({"t": c["t"], "price": round(price, 2), "share": share})
            banked, left = banked + share * d * (price - entry), left - share
        if targets and len(parts) == len(targets):
            last = parts.pop()                                             # the last part is the trade's exit
            banked, left = banked - last["share"] * d * (last["price"] - entry), last["share"]
            out = (last["price"], c, "Target")
            break
        if cfg.ce_flip and st[j]["dir"] == -d:
            out = (c["c"], c, FLIP)
            break
        if parts and cfg.ce_be and d * (entry - cur) > 0:
            cur = entry
        band = st[j]["long" if d > 0 else "short"]
        if follow and band is not None and d * (band - cur) > 0 and d * (c["c"] - band) > 0:
            cur = band                                                     # from the next candle on
    price, at, why = out or (today[-1]["c"], today[-1], "end of data")
    return {"entry": entry, "entry_t": today[n]["t"], "exit": price, "exit_t": at["t"], "why": why, "stop": cur, "parts": parts, "points": banked + left * d * (price - entry)}


def closed_beyond(c: dict, level: float, d: int, pct: float) -> bool:
    """The candle closes beyond the level in direction d with at least pct % of its body (open to close) on that side."""
    past = d * (c["c"] - level)
    if past <= 0:
        return False
    body = abs(c["c"] - c["o"])
    return d * (c["o"] - level) >= 0 or past >= pct / 100 * body


def clear_of_band(c: dict, s: dict, d: int, first: bool, cfg) -> bool:
    """ce_near: may this candle be the entry candle? first: it is the signal candle itself."""
    band = s["short" if d > 0 else "long"]
    past = d * (c["c"] - band)
    if first or cfg.ce_near_by == "clear":
        enough = past > 0 and past >= cfg.ce_near_atr * s["atr"]
    else:
        enough = past > 0
    return enough and (first or d * (c["c"] - c["o"]) > 0)


def day_trades(cfg, today: list, st: list, scale: float) -> list:
    """The day's trades, one at a time, at most max_trades: [{d, sig (candle), stop, targets, **walk}]."""
    first_min, last_min = (int(t[:2]) * 60 + int(t[3:]) for t in (cfg.first_entry, cfg.last_signal))
    out, free_from, armed = [], 0, False                                   # armed: a turn is waiting for its W / M
    entry_point = None                                                     # ce_conf / ce_near: (price, signal candle) waiting for its entry candle
    patience = min([cfg.ce_conf_wait] * cfg.ce_conf + [cfg.ce_near_wait] * cfg.ce_near, default=0)
    for i, s in enumerate(st):
        n, d = i + 1, s["dir"]
        go = s["turn"]
        if cfg.ce_wm:
            armed = armed or s["turn"]
            go = armed and (s["lately"] if s["turn"] else s["broke"])
        if len(out) >= cfg.max_trades or n >= len(today):
            break
        if s["turn"] or (entry_point and i - entry_point[1] > patience):
            entry_point = None
        if not (go or entry_point) or today[i]["t"] < free_from or ds._minute(today[i]) > last_min or not first_min <= ds._minute(today[n]) < ds.EXIT_MIN:
            continue
        if go:
            armed = False                                                  # one try a turn, whatever the filters say
            if not s["ok"]:
                continue
        if cfg.ce_conf or cfg.ce_near:
            if go:
                entry_point = (s["level"] if cfg.ce_conf_at == "line" else today[i]["c"], i)
            first = i == entry_point[1]
            if cfg.ce_conf and ((cfg.ce_conf_at == "close" and first) or not closed_beyond(today[i], entry_point[0], d, cfg.ce_conf_pct)):
                continue
            if cfg.ce_near and not clear_of_band(today[i], s, d, first, cfg):
                continue
            entry_point = None
        entry, band = today[n]["o"], s["long" if d > 0 else "short"]
        fixed = cfg.stop_mode == "points"
        stop = entry - d * (cfg.stop_pts * scale if fixed else cfg.ce_sl * s["atr"])
        if not fixed and (cfg.ce_stop == "line" or cfg.ce_stop == "both" and d * (band - stop) > 0 and d * (entry - band) > 0):
            stop = band
        if d * (entry - stop) <= 0:                                        # already past it
            continue
        targets = plan(entry, d * (entry - stop), d, cfg, scale)
        w = walk(today, st, n, d, stop, targets, not fixed and cfg.ce_stop != "atr", cfg)
        out.append({"d": d, "sig": today[i], "first_stop": stop, "targets": targets, **w})
        free_from = w["exit_t"]
    return out


def booking(targets: list) -> str:
    """The parts in words, for the alert; "" for one target or none."""
    if len(targets) < 2:
        return ""
    name = {2: "half", 3: "a third"}[len(targets)]
    return "Book " + ", ".join(f"{name} at {p:,.2f}" for p, _ in targets)


def drawing(cs: list, cfg, day=None) -> list:
    """The two bands as chart lines, over one day's candles (or all)."""
    st = states(cs, cfg)
    show = [i for i, c in enumerate(cs) if st[i]["long"] is not None and (day is None or dt.datetime.fromtimestamp(c["t"], ds._IST).date() == day)]
    return [{"title": title, "color": color, "dashed": False, "points": [{"t": cs[i]["t"], "v": round(st[i][key], 2)} for i in show]}
            for title, color, key in (("CE long band", "#26a69a", "long"), ("CE short band", "#ef5350", "short"))]


def points(cs: list, cfg) -> list:
    """[{t, fast (the long band), slow (the short band)}] for the Chart page, in the shape of its other pair of lines."""
    return [{"t": c["t"], "fast": round(s["long"], 2), "slow": round(s["short"], 2)} for c, s in zip(cs, states(cs, cfg)) if s["long"] is not None]
