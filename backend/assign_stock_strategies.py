"""Give every approved strategy to every stock of the scan list. Run from the project folder, then restart the app.

    python backend/assign_stock_strategies.py                    only shows what would change
    python backend/assign_stock_strategies.py --apply            does it: Telegram signals on, Paper left as it is
    python backend/assign_stock_strategies.py --paper --apply    the same, and auto paper-trades those stocks

The Nifty, the Sensex and the other indices keep what they have. Lots and max trades a day of each stock are kept. Virtual money and messages only:
nothing here places a broker order. The reverse: remove_stock_strategies.py.
"""
import argparse
import asyncio
import json
import os

import main  # noqa: F401  (loads backend/.env and the app's hooks)
import asyncpg

import auth
import autotrader
import strategy_live as sl


def plan(running: list, saved: dict, universe: list, paper: bool = False):
    """(the per-symbol choices to store, [(stock, how many strategies it gets, Paper on)] for the stocks that change)."""
    approved = [e["name"] for e in running if e["approved"]]
    out, changed, seen = dict(saved), [], set()
    for symbol in [*universe, *saved]:
        und = sl.und_of(symbol)
        if und == sl.UNDERLYING or und in sl.INDEX_NAMES or und in seen or not approved:
            continue
        seen.add(und)
        now = sl.symbol_cfg(symbol, running, saved)
        new = {**{k: now[k] for k in ("lots", "max_trades", "fund_check")}, "strategies": approved, "paper": paper or now["paper"], "alert": True}
        out[und] = new
        if (now["strategies"], now["paper"], now["alert"]) != (approved, new["paper"], True):
            changed.append((und, len(approved), new["paper"]))
    return out, changed


async def run(apply: bool, paper: bool) -> None:
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=2)
    try:
        now = await sl.load(pool)
        approved = [e["name"] for e in now["strategies"] if e["approved"]]
        if not approved:
            print("No approved strategy. Approve one on the Backtest page (or run setup_doc_strategies.py --alerts) first.")
            return
        print(f"Approved strategies ({len(approved)}): {', '.join(approved)}")
        universe = list((await autotrader.load_settings(pool)).get("universe") or [])
        saved, changed = plan(now["strategies"], now["symbols"], universe, paper)
        for und, n, on in changed:
            print(f"{und}: {n} strategies, paper {'on' if on else 'off'}")
        if not changed:
            print("Every stock already has them. Nothing to do.")
        elif not apply:
            print(f"{len(changed)} stocks would change. Run again with --apply to do it.")
        else:
            await auth.set_setting(pool, sl.SYMBOLS_KEY, json.dumps(saved))
            if paper:
                await autotrader.save_settings(pool, {"enabled": True})
            print(f"Done: {len(changed)} stocks changed. Positions open at once, over all symbols: {now['max_open']}.")
    finally:
        await pool.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="make the change (without it, only list)")
    ap.add_argument("--paper", action="store_true", help="also auto paper-trade the stocks")
    args = ap.parse_args()
    asyncio.run(run(args.apply, args.paper))
