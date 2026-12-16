"""Where recent candles come from: Angel One for the indices (and anything that is not a stock), Upstox for stocks.

Upstox is used when UPSTOX_ANALYTICS_TOKEN is set in backend/.env: a read-only token for market data, valid about a year (it cannot place orders). Without it
everything comes from Angel, as before. When Upstox fails a stock falls back to Angel, only FALLBACK_PER_MIN calls a minute, so an outage cannot use up the
allowance the index signals need. One answer is always from one source.

Check a token:  python backend/candle_source.py RELIANCE
"""
import datetime as dt
import gzip
import json
import os
import sys
import threading
import time
from collections import deque
from typing import Optional
from urllib.parse import quote

import httpx

from brokers.upstox import INSTRUMENTS_URL

API = "https://api.upstox.com/v3/historical-candle"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
INTERVALS = {"1m": ("minutes", 1), "3m": ("minutes", 3), "5m": ("minutes", 5), "15m": ("minutes", 15), "30m": ("minutes", 30), "1h": ("hours", 1), "1d": ("days", 1)}
FALLBACK_PER_MIN = 30
MIN_GAP_S = 0.15                       # between two calls: Upstox allows 50 a second, 500 a minute, 2,000 per 30 minutes
BAD_TOKEN_S = 600                      # after a refused token, Upstox is not tried again for this long

_http = httpx.Client(timeout=TIMEOUT)
_keys: dict = {}                       # "RELIANCE" -> "NSE_EQ|INE002A01018"
_keys_at = 0.0
_fo: set = set()                       # names that have a future on NSE (shares and indices)
_keys_lock = threading.Lock()
_past: dict = {}                       # (instrument key, unit, step, from, to) -> candles of the days before today (they do not change)
_pace_lock = threading.Lock()
_next_call_at = 0.0
_bad_until = 0.0
_fallbacks: deque = deque()
_problem: Optional[str] = None         # what to tell the user once (main.py sends it to Telegram)


def token() -> str:
    return os.getenv("UPSTOX_ANALYTICS_TOKEN", "").strip()


def is_stock(price_sym: str) -> bool:
    return price_sym.upper().endswith(".NS")


def problem() -> Optional[str]:
    return _problem


def _pace() -> None:
    global _next_call_at
    with _pace_lock:
        now = time.monotonic()
        turn = max(now, _next_call_at)
        _next_call_at = turn + MIN_GAP_S
    if turn > now:
        time.sleep(turn - now)


def set_instruments(rows: list) -> None:
    """NSE shares from Upstox's instrument list."""
    global _keys, _keys_at, _fo
    _fo = {str(r.get("underlying_symbol") or "").upper() for r in rows if r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"}
    _keys = {str(r.get("trading_symbol") or "").upper(): r["instrument_key"] for r in rows
             if r.get("segment") == "NSE_EQ" and r.get("instrument_type") in ("EQ", "BE") and r.get("instrument_key")}
    _keys_at = time.time()


def instrument_key(price_sym: str) -> Optional[str]:
    with _keys_lock:
        if not _keys or time.time() - _keys_at > 12 * 3600:
            r = _http.get(INSTRUMENTS_URL, timeout=httpx.Timeout(90.0, connect=10.0), follow_redirects=True)
            r.raise_for_status()
            set_instruments(json.loads(gzip.decompress(r.content)))
    return _keys.get(price_sym.upper()[:-3])


def fo_stocks() -> list:
    """Every share that has futures and options on NSE."""
    instrument_key("RELIANCE.NS")                      # loads the list when it is not loaded or is old
    return sorted(s for s in _fo if s in _keys)


class TokenRefused(RuntimeError):
    pass


def _call(path: str) -> list:
    _pace()
    r = _http.get(f"{API}/{path}", headers={"Authorization": f"Bearer {token()}", "Accept": "application/json"})
    if r.status_code in (401, 403):
        raise TokenRefused("Upstox refused the Analytics Token (expired or wrong)")
    body = r.json() if r.content else {}
    if r.status_code != 200 or body.get("status") != "success":
        raise RuntimeError(f"Upstox returned HTTP {r.status_code}")
    return parse((body.get("data") or {}).get("candles") or [])


def parse(rows: list) -> list:
    """[timestamp, open, high, low, close, volume, open interest] -> the app's candles."""
    out = []
    for row in rows:
        try:
            out.append({"t": int(dt.datetime.fromisoformat(str(row[0])).timestamp()), "o": float(row[1]), "h": float(row[2]), "l": float(row[3]),
                        "c": float(row[4]), "v": int(row[5])})
        except (ValueError, TypeError, IndexError):
            continue
    return out


def upstox_candles(price_sym: str, interval: str, days: int, today: Optional[dt.date] = None) -> list:
    """The earlier days (fetched once a day) and today's candles, oldest first. Raises when either part cannot be had; [] for a symbol Upstox does not list."""
    key = instrument_key(price_sym)
    if not key:
        return []
    unit, step = INTERVALS[interval]
    today = today or dt.datetime.now(IST).date()
    path = quote(key, safe="")
    start, end = today - dt.timedelta(days=days), today - dt.timedelta(days=1)
    cache_key = (key, unit, step, start, end)
    past = _past.get(cache_key)
    if past is None:
        past, to = [], end
        span = 28 if unit == "minutes" and step <= 15 else 3600 if unit == "days" else 85        # the most one request may cover
        while to >= start:
            frm = max(start, to - dt.timedelta(days=span - 1))
            past += _call(f"{path}/{unit}/{step}/{to.isoformat()}/{frm.isoformat()}")
            to = frm - dt.timedelta(days=1)
        for old in [k for k in _past if k[4] != end]:
            _past.pop(old, None)
        _past[cache_key] = past
    current = _call(f"intraday/{path}/{unit}/{step}")
    by_t = {c["t"]: c for c in past + current}
    return [by_t[t] for t in sorted(by_t)]


def _fallback_allowed() -> bool:
    now = time.monotonic()
    while _fallbacks and now - _fallbacks[0] > 60:
        _fallbacks.popleft()
    if len(_fallbacks) >= FALLBACK_PER_MIN:
        return False
    _fallbacks.append(now)
    return True


def fetcher(angel):
    """fetch(price_sym, interval, days) for candle_cache: Upstox for stocks, `angel` for the rest and as the stocks' fallback."""
    def fetch(price_sym: str, interval: str, days: int):
        global _bad_until, _problem
        if not (token() and is_stock(price_sym) and interval in INTERVALS):
            return angel(price_sym, interval, days)
        if time.monotonic() >= _bad_until:
            try:
                candles = upstox_candles(price_sym, interval, days)
                if candles:
                    _problem = None
                    return candles
            except TokenRefused as e:
                _bad_until, _problem = time.monotonic() + BAD_TOKEN_S, str(e)
                print(f"[WARN] {e}: stocks fall back to Angel")
            except Exception as e:
                _problem = f"Upstox candles are failing ({type(e).__name__})"
                print(f"[WARN] Upstox candles of {price_sym}: {e}")
        return angel(price_sym, interval, days) if _fallback_allowed() else None
    return fetch


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    if not token():
        sys.exit("UPSTOX_ANALYTICS_TOKEN is not set in backend/.env")
    name = (sys.argv[1] if len(sys.argv) > 1 else "RELIANCE").upper()
    got = upstox_candles(f"{name}.NS", "5m", 5)
    if not got:
        sys.exit(f"Upstox has no candles for {name}")
    last = got[-1]
    print(f"OK: {len(got)} candles of {name}; last {dt.datetime.fromtimestamp(last['t'], IST):%d %b %H:%M} close {last['c']}")
