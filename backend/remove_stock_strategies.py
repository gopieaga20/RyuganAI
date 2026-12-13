"""Take the strategies off the stocks of the paper trade. Run from the project folder, then restart the app.

    python backend/remove_stock_strategies.py            only shows what would change
    python backend/remove_stock_strategies.py --apply    does it

Every stock of the scan list (and any chosen by hand) is left with no strategy, Paper off and Alert off. The Nifty, the Sensex and the other indices keep
theirs. The saved strategies stay, trade history stays, and a position already open is still managed to its exit.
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


def plan(running: list, saved: dict, universe: list):
    """(the per-symbol choices to store, [(stock, how many strategies it had, was Paper on)] for the stocks that change)."""
    out, changed = dict(saved), []
    for symbol in [*universe, *saved]:
        und = sl.und_of(symbol)
        if und == sl.UNDERLYING or und in sl.INDEX_NAMES or any(und == c[0] for c in changed):
            continue
        now = sl.symbol_cfg(symbol, running, out)
        if not now["strategies"] and not now["paper"]:
            continue
        out[und] = {**{k: now[k] for k in ("lots", "max_trades", "fund_check")}, "strategies": [], "paper": False, "alert": False}
        changed.append((und, len(now["strategies"]), now["paper"]))
    return out, changed


async def run(apply: bool) -> None:
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=2)
    try:
        now = await sl.load(pool)
        universe = list((await autotrader.load_settings(pool)).get("universe") or [])
        saved, changed = plan(now["strategies"], now["symbols"], universe)
        for und, n, paper in changed:
            print(f"{und}: {n} strategies, paper {'on' if paper else 'off'} -> none")
        if not changed:
            print("No stock has a strategy assigned. Nothing to do.")
        elif not apply:
            print(f"{len(changed)} stocks would change. Run again with --apply to do it.")
        else:
            await auth.set_setting(pool, sl.SYMBOLS_KEY, json.dumps(saved))
            print(f"Done: {len(changed)} stocks have no strategy now.")
    finally:
        await pool.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="make the change (without it, only list)")
    asyncio.run(run(ap.parse_args().apply))
