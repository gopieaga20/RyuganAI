"""The Dashboard's cards: the Nifty 50 index and its 50 stocks, each with the day's price, change and a line of the day's closes.

The data is Yahoo's "spark" feed (20 symbols a call), not the broker's: fifty candle requests to Angel every minute would use up the rate limit that the
alerts and paper trading need. One fetch is shared by everyone for CACHE_S seconds."""
import asyncio
import time
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException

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
    return _cache["data"]
