"""Switch the twelve strategy-sheet strategies on (doc_strategies.py) in this server's database. Run from the project folder, then restart the app.

    python backend/setup_doc_strategies.py --paper              auto paper-trading on the Nifty and the Sensex, no stock signals (those two signal only if they already did)
    python backend/setup_doc_strategies.py --paper --alerts     the same, plus Telegram signals for every symbol of the scan list (the watchlist)
    python backend/setup_doc_strategies.py --remove             take the twelve out again

Other saved strategies, lots and limits stay as they are. Virtual money and messages only: nothing here places a broker order.
"""
import argparse
import asyncio
import json
import os

import main  # noqa: F401  (loads backend/.env and the app's hooks)
import asyncpg

import auth
import autotrader
import doc_strategies
import notify
import strategy_live as sl

PAPER_SYMBOLS = (sl.NIFTY_SYMBOL, "SENSEX")


def settings_of(key: str) -> dict:
    return {"strategy": key, "stop_mode": "rule", "target_mode": "rule", "trail_mode": "none", "room_min": 0, "max_trades": 3, "first_entry": "09:30", "last_signal": "14:30",
            "tf": 5, "unit": "pts", "lots": 1, "doc_sd": 2.0, "doc_swing": 3, "doc_trail": False, "doc_half": True, "doc_flip": "", "doc_max_stop": 0, "doc_near": 10}


def plan(running: list, saved: dict, universe: list, paper: bool, alerts: bool, remove: bool):
    """(the strategies to run, the per-symbol choices) from what is stored now."""
    mine = list(doc_strategies.SHEET.values())
    others = [e for e in running if e["name"] not in mine]
    added = [] if remove else [{"name": name, "cfg": settings_of(key), "approved": alerts} for key, name in doc_strategies.SHEET.items()]
    out = dict(saved)
    for und, it in saved.items():                                             # choices made by hand on the page
        if isinstance(it, dict) and "strategies" in it:
            names = [n for n in it["strategies"] if n not in mine]
            out[und] = {**it, "strategies": names + (mine if alerts and not remove else [])}
    if remove:
        return others, out
    if paper:
        for symbol in PAPER_SYMBOLS:
            und = sl.und_of(symbol)
            now = sl.symbol_cfg(symbol, running, saved)
            keep = [n for n in now["strategies"] if n not in mine]
            choice = {k: now[k] for k in ("lots", "max_trades", "fund_check")}
            out[und] = {**choice, "strategies": keep + mine, "paper": True, "alert": alerts or (bool(keep) and now["alert"])}
    return others + added, out


async def run(args) -> None:
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=2)
    try:
        now = await sl.load(pool)
        auto = await autotrader.load_settings(pool)
        universe = list(auto.get("universe") or [])
        if args.paper and "SENSEX" not in universe:
            universe.append("SENSEX")
            await autotrader.save_settings(pool, {"universe": universe})
        running, saved = plan(now["strategies"], now["symbols"], universe, args.paper, args.alerts, args.remove)
        for e in running:
            if e["name"] in doc_strategies.SHEET.values():
                sl.to_settings(e["cfg"])                                      # refuses a setting the engine would not take
        await sl._store(pool, running, now["max_open"])
        await auth.set_setting(pool, sl.SYMBOLS_KEY, json.dumps(saved))
        if args.paper:
            await autotrader.save_settings(pool, {"enabled": True})
        print(f"Strategies running: {len(running)}; positions open at once: {now['max_open']}; scan list: {len(universe)} symbols.")
        for symbol in PAPER_SYMBOLS:
            c = sl.symbol_cfg(symbol, (await sl.load(pool))["strategies"], saved)
            print(f"{symbol}: {len(c['strategies'])} strategies, paper {'on' if c['paper'] else 'off'}, lots {c['lots'] or 1}, max trades a day {c['max_trades'] or 'no limit'}")
        tg = await notify.load_settings(pool)
        on = notify.configured() and tg["enabled"] and tg.get("approved")
        print(f"Telegram strategy signals on this server: {'ON' if on else 'OFF'}" + ("" if on or not args.alerts else " (switch Telegram and its strategy signals on in the app)"))
    finally:
        await pool.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", action="store_true", help="auto paper-trade the Nifty and the Sensex")
    ap.add_argument("--alerts", action="store_true", help="Telegram signals for the whole scan list")
    ap.add_argument("--remove", action="store_true", help="take the twelve strategies out")
    asyncio.run(run(ap.parse_args()))
