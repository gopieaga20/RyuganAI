"""The Dashboard's cards: the Nifty 50 index and its 50 stocks, each with the day's price, change and a line of the day's closes.

The day's line comes from Yahoo's "spark" feed (20 symbols a call): fifty candle requests to Angel every minute would use up the rate limit that the alerts
and paper trading need. It is shared by everyone for CACHE_S seconds. Yahoo can lag, so the prices on top are live: one quote call for all 51 to Upstox
(with UPSTOX_ANALYTICS_TOKEN), else to Angel; Yahoo's stay only when neither answers."""
import asyncio
import time
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException

import autotrader
import candle_source

router = APIRouter(prefix="/api/market")

# NSE symbol -> company name. The index changes its members twice a year: edit this list then.
STOCKS = {
    "ADANIENT": "Adani Enterprises", "ADANIPORTS": "Adani Ports", "APOLLOHOSP": "Apollo Hospitals", "ASIANPAINT": "Asian Paints",
    "AXISBANK": "Axis Bank", "BAJAJ-AUTO": "Bajaj Auto", "BAJFINANCE": "Bajaj Finance", "BAJAJFINSV": "Bajaj Finserv",
    "BEL": "Bharat Electronics", "BHARTIARTL": "Bharti Airtel", "CIPLA": "Cipla", "COALINDIA": "Coal India",
    "DRREDDY": "Dr. Reddy's", "EICHERMOT": "Eicher Motors", "ETERNAL": "Eternal", "GRASIM": "Grasim",
    "HCLTECH": "HCL Technologies", "HDFCBANK": "HDFC Bank", "HDFCLIFE": "HDFC Life", "HINDALCO": "Hindalco",
    "HINDUNILVR": "Hindustan Unilever", "ICICIBANK": "ICICI Bank", "ITC": "ITC", "INFY": "Infosys",
    "INDIGO": "InterGlobe Aviation", "JSWSTEEL": "JSW Steel", "JIOFIN": "Jio Financial", "KOTAKBANK": "Kotak Mahindra Bank",
    "LT": "Larsen & Toubro", "M&M": "Mahindra & Mahindra", "MARUTI": "Maruti Suzuki", "MAXHEALTH": "Max Healthcare",
    "NTPC": "NTPC", "NESTLEIND": "Nestle India", "ONGC": "ONGC", "POWERGRID": "Power Grid",
    "RELIANCE": "Reliance Industries", "SBILIFE": "SBI Life", "SHRIRAMFIN": "Shriram Finance", "SBIN": "State Bank of India",
    "SUNPHARMA": "Sun Pharma", "TCS": "TCS", "TATACONSUM": "Tata Consumer", "TMPV": "Tata Motors PV",
    "TATASTEEL": "Tata Steel", "TECHM": "Tech Mahindra", "TITAN": "Titan", "TRENT": "Trent",
    "ULTRACEMCO": "UltraTech Cement", "WIPRO": "Wipro",
}
INDEX = {"NIFTY 50": "^NSEI"}
CACHE_S = 60
_CHUNK = 20
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept": "application/json"}
_cache: dict = {"at": 0.0, "data": None}
_lock = asyncio.Lock()
QUOTES = "https://api.upstox.com/v2/market-quote/quotes"
LIVE_S = {"Upstox": 3, "Angel One": 15}          # Angel's market-data allowance is small and the paper trades' exits need it
INDEX_KEY = {"NIFTY 50": "NSE_INDEX|Nifty 50"}
_live: dict = {"at": 0.0, "source": None, "quotes": {}}


def card(symbol: str, name: str, result: dict):
    """One card from a spark result, or None when it carries no price. Pure."""
    meta = (result or {}).get("meta") or {}
    quotes = ((result or {}).get("indicators") or {}).get("quote") or [{}]
    line = [round(float(c), 2) for c in quotes[0].get("close") or [] if c is not None]
    price = meta.get("regularMarketPrice") or (line[-1] if line else None)
    prev = meta.get("previousClose") or meta.get("chartPreviousClose")
    if not price or not prev:
        return None
    change = price - prev
    return {"symbol": symbol, "name": name, "price": round(price, 2), "prev_close": round(prev, 2), "change": round(change, 2),
            "change_pct": round(change / prev * 100, 2), "high": meta.get("regularMarketDayHigh"), "low": meta.get("regularMarketDayLow"),
            "volume": meta.get("regularMarketVolume"), "line": line}


def apply_live(card: dict, quote: dict) -> dict:
    """The card with the live price; quote {price, prev_close?, high?, low?, volume?}. Pure."""
    price, prev = quote["price"], quote.get("prev_close") or card["prev_close"]
    out = {**card, "price": round(price, 2), "prev_close": round(prev, 2), "change": round(price - prev, 2), "change_pct": round((price - prev) / prev * 100, 2)}
    out.update({k: quote[k] for k in ("high", "low", "volume") if quote.get(k)})
    return out


def _upstox_quotes() -> dict:
    """{symbol: quote} of the index and the stocks, one call."""
    keys = {v: k for k, v in INDEX_KEY.items()}
    for s in STOCKS:
        key = candle_source.instrument_key(f"{s}.NS")
        if key:
            keys[key] = s
    r = candle_source._http.get(QUOTES, params={"instrument_key": ",".join(keys)},
                                headers={"Authorization": f"Bearer {candle_source.token()}", "Accept": "application/json"})
    body = r.json() if r.content else {}
    if r.status_code != 200 or body.get("status") != "success":
        raise RuntimeError(f"Upstox quotes returned HTTP {r.status_code}")
    out = {}
    for row in (body.get("data") or {}).values():
        symbol, price, change, day = keys.get(row.get("instrument_token")), row.get("last_price"), row.get("net_change"), row.get("ohlc") or {}
        if symbol and price:
            out[symbol] = {"price": price, "prev_close": None if change is None else price - change, "high": day.get("high"), "low": day.get("low"),
                           "volume": row.get("volume")}
    return out


def _angel_quotes() -> dict:
    import angel_broker
    asked = {**{y: n for n, y in INDEX.items()}, **{f"{s}.NS": s for s in STOCKS}}
    return {asked[k]: {"price": v} for k, v in angel_broker.get_ltps(list(asked)).items()}


async def live_quotes() -> tuple:
    """(source, {symbol: quote}) from the broker data, shared for LIVE_S seconds; (None, {}) when neither can be had."""
    now = time.time()
    if now - _live["at"] < LIVE_S.get(_live["source"], 5):
        return _live["source"], _live["quotes"]
    source, quotes = None, {}
    for name, fetch in (("Upstox", _upstox_quotes if candle_source.token() else None), ("Angel One", _angel_quotes)):
        if not fetch:
            continue
        try:
            quotes = await asyncio.to_thread(fetch)
        except Exception as e:
            print(f"[WARN] live prices from {name}: {e}")
        if quotes:
            source = name
            break
    _live.update(at=now, source=source, quotes=quotes)
    return source, quotes


async def fetch_spark(yahoo_symbols: list) -> dict:
    """{yahoo symbol: spark result}. A failed chunk is left out."""
    out: dict = {}

    async def one(client, part):
        url = (f"https://query1.finance.yahoo.com/v7/finance/spark?symbols={','.join(quote(s, safe='') for s in part)}"
               f"&range=1d&interval=5m&includePrePost=false")
        try:
            r = await client.get(url, headers=_HEADERS)
            for row in (r.json().get("spark") or {}).get("result") or [] if r.status_code == 200 else []:
                if row.get("response"):
                    out[row["symbol"]] = row["response"][0]
        except (httpx.HTTPError, ValueError):
            pass

    async with httpx.AsyncClient(timeout=15.0) as client:
        await asyncio.gather(*(one(client, yahoo_symbols[i:i + _CHUNK]) for i in range(0, len(yahoo_symbols), _CHUNK)))
    return out


@router.get("/nifty50")
async def nifty50():
    async with _lock:
        now = time.time()
        if _cache["data"] is None or now - _cache["at"] >= CACHE_S:
            got = await fetch_spark(list(INDEX.values()) + [f"{s}.NS" for s in STOCKS])
            index = [c for n, y in INDEX.items() if (c := card(n, "Nifty 50 index", got.get(y)))]
            stocks = [c for s, n in STOCKS.items() if (c := card(s, n, got.get(f"{s}.NS")))]
            if stocks:
                _cache.update(at=now, data={"index": index[0] if index else None, "stocks": stocks, "at": int(now)})
            elif _cache["data"] is None:
                raise HTTPException(status_code=502, detail="Prices are not available right now. Try again in a minute.")
        source, quotes = await live_quotes()
    data = _cache["data"]
    put = lambda c: apply_live(c, quotes[c["symbol"]]) if c and c["symbol"] in quotes else c
    return {"index": put(data["index"]), "stocks": [put(c) for c in data["stocks"]], "at": int(time.time()) if source else data["at"],
            "live": source, "open": autotrader.market_open(autotrader.now_ist())}
