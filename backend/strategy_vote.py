"""The strategy slot. No strategy is installed: every evaluation says WAIT, so the auto-trader and the alerts make no calls.

A new strategy goes here (and, identically, in frontend/js/strategies.js, which the dashboard uses): list it in STRATEGIES (id -> vote weight)
and make evaluate() return call "BUY CE" / "BUY PE" with confidence, votes and levels. The indicator helpers below are also used by the screener.

Candles are dicts {ts (ms), o, h, l, c, v}, oldest first.
"""
from typing import Optional

IST_MS = 5.5 * 3600 * 1000

STRATEGIES: dict = {}                  # id -> weight
NAMES: dict = {}
CALL_RULES = ("checklist", "all", "score")
CALL_SCORE = 3
NO_STRATEGY = "No strategy installed"


def evaluate(candles, **_ignored) -> dict:
    """Always WAIT until a strategy is installed. Accepts and ignores the options the auto-trader passes (intraday, disable, rule, pcr ...)."""
    last = candles[-1] if candles else None
    return {"ok": bool(last), "reason": NO_STRATEGY, "votes": [], "call": "WAIT", "confidence": 0, "score": 0, "maxScore": 0,
            "price": last["c"] if last else None, "ts": last["ts"] if last else None}


def combine(primary: dict, confirm: Optional[dict]) -> dict:
    """Primary timeframe decides; the faster timeframe must not disagree."""
    if not primary or not primary.get("ok"):
        return {**(primary or {}), "call": "WAIT", "confidence": 0, "note": (primary or {}).get("reason") or "No data"}
    out = {**primary, "note": primary.get("reason") or ""}
    if not confirm or not confirm.get("ok") or primary["call"] == "WAIT":
        return out
    pc, cc = primary["call"], confirm["call"]
    if (pc == "BUY CE" and cc == "BUY PE") or (pc == "BUY PE" and cc == "BUY CE"):
        return {**out, "call": "WAIT", "confidence": 40, "note": f"{pc} on the slower chart is contradicted by {cc} on the faster chart"}
    if cc == pc:
        return {**out, "confidence": min(97, primary["confidence"] + 5), "note": "Both timeframes agree"}
    return out


def chain_pcr(rows: list):
    """Open-interest PCR of option-chain rows [{strike, ce: {oi}, pe: {oi}}] (same as option-chain.js computeChainStats), or None."""
    ce = sum((r.get("ce") or {}).get("oi") or 0 for r in rows)
    pe = sum((r.get("pe") or {}).get("oi") or 0 for r in rows)
    return pe / ce if rows and ce > 0 else None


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
