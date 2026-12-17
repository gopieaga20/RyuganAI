"""The 9:20 movers, the Dashboard's stock cards and Sensex in the pre-market levels."""
import asyncio
import datetime as dt
import gzip  # noqa: F401  (candle_source reads a gzip list; set_instruments takes the rows)

import autotrader
import candle_source
import daily_jobs
import movers
import premarket
import stock_cards


def row(symbol, pct, buy=0, sell=0):
    return {"symbol": symbol, "price": 100.0, "change_pct": pct, "buy": buy, "sell": sell}


def test_movers_are_the_biggest_rises_and_falls():
    got = movers.pick([row("A", 1), row("B", 5), row("C", -4), row("D", 0), row("E", -1), row("F", 3)], top=2)
    assert [r["symbol"] for r in got["gainers"]] == ["B", "F"] and [r["symbol"] for r in got["losers"]] == ["C", "E"]
    assert movers.pick([row("A", 2)])["losers"] == []                        # a rise is never listed as a loser


def test_the_message_shows_the_buyers_share_only_when_there_are_orders():
    text = movers.message({"date": "2026-12-16", "time": "09:20", "scanned": 2, "gainers": [row("B", 5, 300, 100)], "losers": [row("C", -4)]})
    assert "B 100.00 (+5.00%), buyers 75%" in text and "C 100.00 (-4.00%)\n" in text
    assert "movers" in daily_jobs.JOBS and daily_jobs.JOBS["movers"][1] == (9, 20)


def test_only_shares_with_a_future_are_scanned():
    fut = lambda name: {"segment": "NSE_FO", "instrument_type": "FUT", "underlying_symbol": name}
    eq = lambda name: {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": name, "instrument_key": f"NSE_EQ|{name}"}
    candle_source.set_instruments([eq("RELIANCE"), eq("NOFO"), fut("RELIANCE"), fut("NIFTY")])
    try:
        assert candle_source.fo_stocks() == ["RELIANCE"]
    finally:
        candle_source._keys.clear()


def bars(day, start, step, n=30):
    t0 = int(dt.datetime.combine(day, dt.time(9, 15), autotrader.IST).timestamp())
    return [{"t": t0 + i * 300, "o": start + i * step, "h": start + i * step + 1, "l": start + i * step - 1, "c": start + i * step + step / 2, "v": 100}
            for i in range(n)]


LEVELS = {"h": 102.0, "l": 96.0, "c": 99.0, **premarket.pivots(102.0, 96.0, 99.0)}


def test_a_rising_day_is_bullish_with_the_stop_below_and_target_above():
    day = dt.date(2026, 12, 16)
    card = stock_cards.analyse(bars(day - dt.timedelta(days=1), 99, 0.0) + bars(day, 99.5, 0.1), LEVELS)
    price = card["candles"][-1][3]
    assert card["bias"] == "BULLISH" and card["agree"] == 5 and card["date"] == "2026-12-16" and len(card["candles"]) == 30
    assert card["stop"] < price < card["target"] and card["rr"] > 0 and card["zone"][0] <= card["zone"][1]


def test_a_falling_day_is_bearish_with_the_stop_above():
    day = dt.date(2026, 12, 16)
    card = stock_cards.analyse(bars(day - dt.timedelta(days=1), 99, 0.0) + bars(day, 98.5, -0.1), LEVELS)
    price = card["candles"][-1][3]
    assert card["bias"] == "BEARISH" and card["agree"] == 5 and card["target"] < price < card["stop"]
    assert stock_cards.analyse([], LEVELS) is None and stock_cards.analyse(bars(day, 99, 0.1), None) is None


def test_sensex_has_levels_in_the_premarket_report():
    text = premarket.build_report({"date": dt.date(2026, 12, 16), "levels": {"Sensex": {"date": "15 Dec", "h": 85200.0, "l": 84800.0, "c": 85000.0}}})
    assert "Sensex close 85,000.00" in text and "S2 84,600 · S1 84,800 · P 85,000 · R1 85,200 · R2 85,400" in text


def test_the_index_has_a_card_without_the_upstox_token(monkeypatch):
    asked = []

    async def one(symbol, price_sym):
        asked.append(price_sym)
        return {"bias": "BULLISH"}

    monkeypatch.setattr(stock_cards, "_one", one)
    monkeypatch.setattr(candle_source, "token", lambda: "")
    monkeypatch.setattr(stock_cards, "_cache", {"at": 0.0, "data": {}})
    asyncio.run(stock_cards.build())
    assert asked == ["^NSEI"] and list(stock_cards._cache["data"]) == ["NIFTY 50"]


def test_a_long_closing_summary_is_cut_between_lines():
    import signal_followup
    lines = [f"line {i} " + "x" * 90 for i in range(100)]
    parts = signal_followup.split("\n".join(lines))
    assert len(parts) > 1 and all(len(p) <= 3800 for p in parts) and "\n".join(parts).split("\n") == lines
    assert signal_followup.split("short") == ["short"]


def test_each_card_shows_as_soon_as_it_is_built(monkeypatch):
    async def run():
        gate = asyncio.Event()

        async def one(symbol, price_sym):
            if symbol == "TCS":
                await gate.wait()
            return None if symbol == "INFY" else {"bias": "BULLISH"}

        monkeypatch.setattr(stock_cards, "_one", one)
        monkeypatch.setattr(candle_source, "token", lambda: "x")
        monkeypatch.setattr(stock_cards, "_cache", {"at": 0.0, "data": {"INFY": {"bias": "old"}}})
        task = asyncio.create_task(stock_cards.build())
        for _ in range(5):
            await asyncio.sleep(0)
        early = dict(stock_cards._cache["data"])
        gate.set()
        await task
        return early, stock_cards._cache["data"]

    early, done = asyncio.run(run())
    assert "RELIANCE" in early and "TCS" not in early and "TCS" in done
    assert done["INFY"] == {"bias": "old"}                          # one that failed keeps what it had


def test_a_strategys_trades_a_day_does_not_limit_live_trading(monkeypatch):
    import cpr_backtest
    import strategy_live
    seen = {}

    def simulate(candles, und, lot, spread, start, end, cfg):
        seen["max_trades"] = cfg.max_trades
        return {"trades": []}

    monkeypatch.setattr(cpr_backtest, "simulate", simulate)
    cfg = cpr_backtest.Settings(max_trades=1)
    strategy_live.todays_trades([{"t": 0, "o": 1, "h": 1, "l": 1, "c": 1}], 1, cfg, dt.datetime(2026, 12, 17, 11, 0, tzinfo=autotrader.IST))
    assert seen["max_trades"] == strategy_live.NO_LIMIT and cfg.max_trades == 1            # the saved strategy keeps its number
